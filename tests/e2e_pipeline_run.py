"""
五阶段流水线端到端测试 — 创建项目 → WebSocket run_pipeline → 验证落盘
用法: python tests/e2e_pipeline_run.py [--timeout 3600]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

import httpx
import websockets

ROOT = Path(__file__).resolve().parent.parent
BASE = "http://127.0.0.1:8080"
WS_URI = "ws://127.0.0.1:8080/ws"

# 小型但完整的 E2E 需求，控制各阶段 LLM 输出体量
E2E_INPUT = """开发一个「任务队列管理器」命令行工具（Python 3.10+）：

功能需求：
1. 支持 add / list / done / remove 四个子命令
2. 任务字段：id（自增）、title、priority（高/中/低）、status（pending/done）
3. 数据持久化到 JSON 文件 tasks.json
4. 输入校验：title 非空、priority 枚举、id 必须存在

非功能需求：
- 遵循 OWASP 安全编码：路径校验、异常处理、无硬编码密钥
- 提供单元测试覆盖核心逻辑
- 模块划分：cli.py / models.py / storage.py / main.py
"""

STAGES = ["requirements", "design", "coding", "testing", "integration"]

REQUIRED_PATHS = [
    "docs/requirements.md",
    "docs/design.md",
    "docs/integration.md",
    ".meta/pipeline.json",
]


def create_project(name: str) -> dict:
    with httpx.Client(base_url=BASE, timeout=60) as c:
        r = c.post("/api/projects", json={"name": name})
        r.raise_for_status()
        return r.json()


def verify_artifacts(slug: str) -> dict:
    project_dir = ROOT / "projects" / slug
    report: dict = {"slug": slug, "exists": project_dir.exists(), "files": {}, "missing": []}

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

    # pipeline.json 阶段状态
    pipe_path = project_dir / ".meta" / "pipeline.json"
    if pipe_path.exists():
        try:
            pipe = json.loads(pipe_path.read_text(encoding="utf-8"))
            report["pipeline"] = pipe
        except Exception as e:
            report["pipeline_error"] = str(e)

    return report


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
        print(f"[e2e] pipeline started slug={slug}")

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
                    print(f"[e2e] stage_start: {agent}")
                elif ev_type == "stage_end" and agent:
                    dur = int((time.time() - stage_start.get(agent, time.time())) * 1000)
                    result["stages"][agent] = {
                        "status": ev.get("status", "unknown"),
                        "duration_ms": ev.get("data", {}).get("duration_ms", dur),
                    }
                    print(f"[e2e] stage_end: {agent} status={ev.get('status')} dur={dur}ms")

            elif typ == "agent_result":
                agent = data.get("agent", "")
                if agent and agent not in result["stages"]:
                    result["stages"][agent] = {
                        "status": data.get("status"),
                        "duration_ms": data.get("duration_ms", 0),
                    }

            elif typ == "pipeline_started":
                print(f"[e2e] pipeline_started: {data.get('project')}")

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
                print(f"[e2e] pipeline_complete in {result['total_ms']}ms")
                return result

            elif typ == "pipeline_error":
                result["status"] = "error"
                result["error"] = data.get("error", "unknown")
                print(f"[e2e] pipeline_error: {result['error']}")
                return result

            elif typ == "heartbeat":
                pass
            else:
                if typ not in ("state", "chat_typing", "chat_reply"):
                    print(f"[e2e] msg: {typ}")

    result["status"] = "timeout"
    result["error"] = f"超时 {timeout}s"
    result["total_ms"] = int((time.time() - t0) * 1000)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeout", type=int, default=3600, help="总超时秒数")
    parser.add_argument("--slug", type=str, default="", help="复用已有 slug（跳过创建）")
    args = parser.parse_args()

    ts = int(time.time())
    if args.slug:
        slug = args.slug
        project_name = slug
        print(f"[e2e] reuse slug={slug}")
    else:
        name = f"e2e-pipeline-{ts}"
        info = create_project(name)
        slug = info["slug"]
        project_name = info.get("name", name)
        print(f"[e2e] created project slug={slug} path={info.get('path', '')}")

    log_path = ROOT / "tests" / f".e2e_pipeline_{slug}.json"
    run_result = asyncio.run(run_pipeline_ws(slug, project_name, args.timeout))
    artifact_report = verify_artifacts(slug)

    summary = {
        "run": run_result,
        "artifacts": artifact_report,
        "ended_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    log_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[e2e] log -> {log_path}")

    # 打印摘要
    print("\n=== E2E Summary ===")
    print(f"slug: {slug}")
    print(f"status: {run_result['status']}")
    for stage in STAGES:
        s = run_result.get("stages", {}).get(stage, {})
        print(f"  {stage}: {s.get('status', '—')} ({s.get('duration_ms', 0)}ms)")
    print(f"missing artifacts: {artifact_report.get('missing', [])}")
    for k, v in artifact_report.get("files", {}).items():
        if isinstance(v, list):
            print(f"  {k}: {len(v)} files")
        else:
            print(f"  {k}: ok")

    ok = (
        run_result["status"] == "done"
        and all(run_result.get("stages", {}).get(s, {}).get("status") == "done" for s in STAGES)
        and not artifact_report.get("missing")
    )
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
