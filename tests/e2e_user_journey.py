"""
端到端用户旅程测试 — 开发平台 → 生成系统
创建项目 → WebSocket 五阶段流水线 → 落盘验证 → 启动/操作/停止生成系统

用法: python tests/e2e_user_journey.py [--timeout 3600]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import websockets

ROOT = Path(__file__).resolve().parent.parent
BASE = "http://127.0.0.1:8080"
WS_URI = "ws://127.0.0.1:8080/ws"

E2E_INPUT = """开发一个「简易任务看板」Web 系统（暗色主题风格）：

功能需求：
1. 任务增删查：标题、优先级（高/中/低）、状态（待办/完成）
2. 数据持久化到 JSON 文件
3. 提供浏览器可操作界面（FastAPI + 静态 HTML 或平台 Web 包装器均可）
4. REST API：GET/POST/DELETE 任务

非功能需求：
- 暗色主题，界面简洁专业
- 遵循 OWASP 安全编码：路径校验、异常处理
- 提供单元测试
- 模块：models.py / storage.py / main.py 或 app.py
"""

STAGES = ["requirements", "design", "coding", "testing", "integration"]
REQUIRED_PATHS = [
    "docs/requirements.md",
    "docs/design.md",
    "docs/integration.md",
    ".meta/pipeline.json",
]


def log(msg: str) -> None:
    print(f"[journey] {msg}", flush=True)


def create_project(name: str) -> dict:
    with httpx.Client(base_url=BASE, timeout=60) as c:
        r = c.post("/api/projects", json={"name": name})
        r.raise_for_status()
        return r.json()


def get_pipeline(slug: str) -> dict:
    with httpx.Client(base_url=BASE, timeout=30) as c:
        r = c.get(f"/api/projects/{slug}")
        r.raise_for_status()
        return r.json().get("pipeline", {})


def verify_artifacts(slug: str) -> dict:
    project_dir = ROOT / "projects" / slug
    report: dict[str, Any] = {"slug": slug, "exists": project_dir.exists(), "files": {}, "missing": []}

    if not project_dir.exists():
        report["missing"].append(f"projects/{slug}/")
        return report

    def collect(rel: str) -> list[str]:
        p = project_dir / rel
        if p.is_file():
            return [rel]
        if p.is_dir():
            return [str(f.relative_to(project_dir)).replace("\\", "/")
                    for f in p.rglob("*") if f.is_file()]
        return []

    for req in REQUIRED_PATHS:
        found = collect(req)
        if found:
            report["files"][req] = found if len(found) > 1 else found[0]
        else:
            report["missing"].append(req)

    for sub in ["docs/requirements", "docs/diagrams", "docs/modules", "src", "tests", "artifacts"]:
        items = collect(sub)
        if items:
            report["files"][sub] = items

    pipe_path = project_dir / ".meta" / "pipeline.json"
    if pipe_path.exists():
        try:
            report["pipeline"] = json.loads(pipe_path.read_text(encoding="utf-8"))
        except Exception as e:
            report["pipeline_error"] = str(e)

    return report


def check_path_a(slug: str, run_result: dict, artifacts: dict) -> dict[str, Any]:
    """用户路径 A：开发平台检查清单"""
    pipe = artifacts.get("pipeline", {})
    stages = pipe.get("stages", {})
    deploy_done = stages.get("deploy", {}).get("status") == "done"

    checks = {
        "project_created": slug and (ROOT / "projects" / slug).exists(),
        "pipeline_complete": run_result.get("status") == "done",
        "all_stages_done": all(
            run_result.get("stages", {}).get(s, {}).get("status") == "done"
            for s in STAGES
        ),
        "docs_requirements": "docs/requirements.md" not in artifacts.get("missing", []),
        "docs_design": "docs/design.md" not in artifacts.get("missing", []),
        "docs_integration": "docs/integration.md" not in artifacts.get("missing", []),
        "src_exists": bool(artifacts.get("files", {}).get("src")),
        "tests_exists": bool(artifacts.get("files", {}).get("tests")),
        "deploy_stage_done": deploy_done,
        "launch_allowed_before_deploy": not deploy_done,  # 逻辑：未完成 deploy 不应允许启动
    }
    return checks


def check_launch_button_logic(slug: str) -> dict[str, Any]:
    """验证 deploy 完成后才允许 POST /run"""
    pipe = get_pipeline(slug)
    deploy_done = pipe.get("stages", {}).get("deploy", {}).get("status") == "done"
    with httpx.Client(base_url=BASE, timeout=30) as c:
        r = c.post(f"/api/projects/{slug}/run")
        if deploy_done:
            return {"deploy_done": True, "run_status": r.status_code, "run_ok": r.status_code == 200, "body": r.json() if r.status_code == 200 else r.text[:300]}
        return {"deploy_done": False, "run_status": r.status_code, "run_blocked": r.status_code == 400}


def run_generated_system_ops(slug: str, run_body: dict) -> dict[str, Any]:
    """用户路径 B：启动 → 操作 → 停止"""
    result: dict[str, Any] = {"ops": [], "errors": []}
    url = run_body.get("url", "")
    if not url:
        result["errors"].append("无启动 URL")
        return result

    result["url"] = url
    result["entry"] = run_body.get("entry")

    with httpx.Client(timeout=30, follow_redirects=True) as c:
        # 1. 访问首页
        try:
            r = c.get(url)
            result["ops"].append({"action": "GET /", "status": r.status_code, "len": len(r.text)})
        except Exception as e:
            result["errors"].append(f"GET /: {e}")
            return result

        # 2. 尝试常见 API 端点
        api_tries = [
            ("GET", f"{url.rstrip('/')}/api/health"),
            ("GET", f"{url.rstrip('/')}/api/tasks"),
            ("POST", f"{url.rstrip('/')}/api/tasks", {"title": "E2E测试任务", "priority": "high"}),
            ("GET", f"{url.rstrip('/')}/api/tasks"),
        ]
        for item in api_tries:
            method = item[0]
            ep = item[1]
            body = item[2] if len(item) > 2 else None
            try:
                if method == "GET":
                    r = c.get(ep)
                else:
                    r = c.post(ep, json=body)
                result["ops"].append({
                    "action": f"{method} {ep.replace(url, '')}",
                    "status": r.status_code,
                    "preview": (r.text or "")[:200],
                })
            except Exception as e:
                result["ops"].append({"action": ep, "error": str(e)})

        # 3. 停止
        try:
            r_stop = httpx.post(f"{BASE}/api/projects/{slug}/stop", timeout=15)
            result["stop"] = {"status": r_stop.status_code, "body": r_stop.json()}
        except Exception as e:
            result["errors"].append(f"stop: {e}")

        # 4. 确认已停止
        try:
            r_status = httpx.get(f"{BASE}/api/projects/{slug}/run-status", timeout=10)
            result["run_status_after_stop"] = r_status.json()
        except Exception as e:
            result["errors"].append(f"run-status: {e}")

    return result


async def run_pipeline_ws(slug: str, project_name: str, timeout: float) -> dict:
    result = {
        "slug": slug,
        "project_name": project_name,
        "stages": {},
        "status": "running",
        "error": None,
        "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    stage_start: dict[str, float] = {}
    t0 = time.time()

    async with websockets.connect(WS_URI, max_size=8 * 1024 * 1024, ping_interval=30, ping_timeout=120) as ws:
        msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=30))
        if msg.get("type") != "connected":
            result["status"] = "error"
            result["error"] = f"unexpected connect: {msg}"
            return result

        await ws.send(json.dumps({
            "command": "run_pipeline",
            "project": project_name,
            "project_slug": slug,
            "input": E2E_INPUT,
        }))
        log(f"pipeline started slug={slug}")

        while time.time() - t0 < timeout:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=min(120, timeout - (time.time() - t0)))
            except asyncio.TimeoutError:
                continue

            data = json.loads(raw)
            typ = data.get("type", "")

            if typ == "orchestrator_event":
                ev = data.get("event", data)
                ev_type = ev.get("type", "")
                agent = ev.get("agent", "")
                if ev_type == "stage_start" and agent:
                    stage_start[agent] = time.time()
                    log(f"stage_start: {agent}")
                elif ev_type == "stage_end" and agent:
                    dur = int((time.time() - stage_start.get(agent, time.time())) * 1000)
                    result["stages"][agent] = {
                        "status": ev.get("status", "unknown"),
                        "duration_ms": ev.get("data", {}).get("duration_ms", dur),
                    }
                    log(f"stage_end: {agent} status={ev.get('status')} dur={dur}ms")

            elif typ == "agent_result":
                agent = data.get("agent", "")
                if agent and agent not in result["stages"]:
                    result["stages"][agent] = {
                        "status": data.get("status"),
                        "duration_ms": data.get("duration_ms", 0),
                    }

            elif typ == "pipeline_started":
                log(f"pipeline_started: {data.get('project')}")

            elif typ == "pipeline_complete":
                result["status"] = "done"
                result["results"] = data.get("results", [])
                for item in result["results"]:
                    agent = item.get("agent", "")
                    if agent:
                        result["stages"][agent] = {
                            "status": item.get("status"),
                            "duration_ms": item.get("duration_ms", 0),
                        }
                result["total_ms"] = int((time.time() - t0) * 1000)
                log(f"pipeline_complete in {result['total_ms']}ms")
                return result

            elif typ == "pipeline_error":
                result["status"] = "error"
                result["error"] = data.get("error", "unknown")
                log(f"pipeline_error: {result['error']}")
                return result

    result["status"] = "timeout"
    result["error"] = f"超时 {timeout}s"
    result["total_ms"] = int((time.time() - t0) * 1000)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeout", type=int, default=3600)
    parser.add_argument("--slug", type=str, default="", help="复用已有 slug")
    parser.add_argument("--skip-pipeline", action="store_true", help="跳过流水线，仅测路径 B")
    args = parser.parse_args()

    ts = int(time.time())
    if args.slug:
        slug = args.slug
        project_name = slug
        log(f"reuse slug={slug}")
    else:
        name = f"e2e-user-journey-{ts}"
        info = create_project(name)
        slug = info["slug"]
        project_name = info.get("name", name)
        log(f"created slug={slug}")

    log_path = ROOT / "tests" / f".e2e_journey_{slug}.json"
    summary: dict[str, Any] = {"slug": slug, "input": E2E_INPUT[:200] + "..."}

    if args.skip_pipeline:
        run_result = {"status": "skipped", "stages": {}}
        pipe = get_pipeline(slug)
        for k, v in pipe.get("stages", {}).items():
            agent = "integration" if k == "deploy" else k
            run_result["stages"][agent] = {"status": v.get("status", "unknown")}
    else:
        run_result = asyncio.run(run_pipeline_ws(slug, project_name, args.timeout))

    artifacts = verify_artifacts(slug)
    path_a = check_path_a(slug, run_result, artifacts)
    launch_check = check_launch_button_logic(slug)

    path_b: dict[str, Any] = {}
    if launch_check.get("run_ok") and launch_check.get("body"):
        path_b = run_generated_system_ops(slug, launch_check["body"])
    elif launch_check.get("deploy_done"):
        path_b = {"errors": [f"启动失败: {launch_check}"]}

    summary.update({
        "run": run_result,
        "artifacts": artifacts,
        "path_a": path_a,
        "launch_check": launch_check,
        "path_b": path_b,
        "ended_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    })
    log_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"log -> {log_path}")

    print("\n=== User Journey Summary ===")
    print(f"slug: {slug}")
    print(f"pipeline: {run_result['status']}")
    for stage in STAGES:
        s = run_result.get("stages", {}).get(stage, {})
        print(f"  {stage}: {s.get('status', '—')} ({s.get('duration_ms', 0)}ms)")
    print("Path A:", {k: ("PASS" if v else "FAIL") for k, v in path_a.items()})
    print("Launch:", launch_check)
    if path_b:
        print("Path B ops:", len(path_b.get("ops", [])), "errors:", path_b.get("errors"))

    ok = (
        (run_result["status"] in ("done", "skipped"))
        and path_a.get("deploy_stage_done")
        and launch_check.get("run_ok")
        and not path_b.get("errors")
        and len(path_b.get("ops", [])) >= 2
    )
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
