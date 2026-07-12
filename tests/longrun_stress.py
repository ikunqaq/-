"""
长时间运行压力测试 — 循环探测 API / WebSocket / pytest 回归。
用法: python tests/longrun_stress.py [--duration 3600] [--interval 120]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
import time
import traceback
from pathlib import Path

import httpx
import websockets

ROOT = Path(__file__).resolve().parent.parent
BASE = "http://127.0.0.1:8080"
WS_URI = "ws://127.0.0.1:8080/ws"


def run_pytest() -> tuple[bool, str]:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/", "-q", "--tb=line"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    ok = proc.returncode == 0
    tail = (proc.stdout or "") + (proc.stderr or "")
    return ok, tail[-800:]


async def probe_websocket(slug: str = "test-custom") -> tuple[bool, str]:
    try:
        async with websockets.connect(WS_URI, max_size=4 * 1024 * 1024) as ws:
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=15))
            if msg.get("type") != "connected":
                return False, f"unexpected connect: {msg.get('type')}"
            await ws.send(json.dumps({"command": "get_state", "project_slug": slug}))
            state = json.loads(await asyncio.wait_for(ws.recv(), timeout=15))
            if state.get("type") != "state":
                return False, f"unexpected state: {state.get('type')}"
            size = len(json.dumps(state, ensure_ascii=False).encode("utf-8"))
            if size > 900_000:
                return False, f"state too large: {size} bytes"
            await ws.send(json.dumps({"command": "ping"}))
            pong = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
            if pong.get("type") != "pong":
                return False, f"unexpected pong: {pong.get('type')}"
            # empty input guard
            await ws.send(json.dumps({
                "command": "run_agent", "agent": "requirements",
                "input": "", "project_slug": slug,
            }))
            err = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
            if err.get("status") != "error":
                return False, "empty input should error"
            return True, f"ok state={size}B history={len(state.get('history', []))}"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def probe_rest() -> tuple[bool, str]:
    try:
        with httpx.Client(base_url=BASE, timeout=30) as c:
            h = c.get("/api/health").json()
            assert h.get("status") == "ok"
            m = c.get("/api/system/metrics").json()
            assert "cpu" in m and "memory" in m
            r = c.post("/api/projects", json={"name": f"stress-{int(time.time())}"})
            assert r.status_code == 200
            slug = r.json()["slug"]
            cr = c.get(f"/api/projects/{slug}/constraints")
            assert cr.status_code == 200
            lr = c.get(f"/api/projects/{slug}/last-run")
            assert lr.status_code == 200
            return True, f"slug={slug} mem={m['memory'].get('percent')}%"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=int, default=3600, help="seconds")
    parser.add_argument("--interval", type=int, default=120, help="seconds between rounds")
    args = parser.parse_args()

    start = time.time()
    round_no = 0
    failures: list[str] = []
    log_path = ROOT / "tests" / ".longrun_log.jsonl"

    print(f"[longrun] start duration={args.duration}s interval={args.interval}s")
    while time.time() - start < args.duration:
        round_no += 1
        elapsed = int(time.time() - start)
        record = {"round": round_no, "elapsed_s": elapsed, "checks": {}}

        ok, detail = probe_rest()
        record["checks"]["rest"] = {"ok": ok, "detail": detail}
        if not ok:
            failures.append(f"R{round_no} rest: {detail}")

        ok, detail = asyncio.run(probe_websocket())
        record["checks"]["ws"] = {"ok": ok, "detail": detail}
        if not ok:
            failures.append(f"R{round_no} ws: {detail}")

        ok, detail = run_pytest()
        record["checks"]["pytest"] = {"ok": ok, "detail": detail}
        if not ok:
            failures.append(f"R{round_no} pytest: {detail}")

        with log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

        status = "PASS" if all(c["ok"] for c in record["checks"].values()) else "FAIL"
        print(f"[longrun] round={round_no} elapsed={elapsed}s {status} rest={record['checks']['rest']['ok']} ws={record['checks']['ws']['ok']} pytest={record['checks']['pytest']['ok']}")

        if time.time() - start >= args.duration:
            break
        time.sleep(args.interval)

    total = int(time.time() - start)
    summary = {
        "rounds": round_no,
        "duration_s": total,
        "failures": failures,
        "ended_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    with (ROOT / "tests" / ".longrun_summary.json").open("w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(f"[longrun] done rounds={round_no} duration={total}s failures={len(failures)}")
    if failures:
        for f in failures[:20]:
            print("  FAIL:", f)
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("[longrun] interrupted")
