"""
生成项目运行器 — 检测入口、子进程启动/停止、端口沙箱
仅在项目 root_path 内执行，slug 隔离
"""
import logging
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

log = logging.getLogger("project_runner")

RUN_PORT_MIN = int(os.environ.get("NEZHA_RUN_PORT_MIN", "9100"))
RUN_PORT_MAX = int(os.environ.get("NEZHA_RUN_PORT_MAX", "9199"))
DEFAULT_HOST = os.environ.get("NEZHA_RUN_HOST", "127.0.0.1")

ENTRY_CANDIDATES = [
    "src/_nezha_web_ui.py",
    "src/app.py",
    "src/main.py",
    "main.py",
    "app.py",
    "src/run.py",
    "run.py",
]

FASTAPI_MARKERS = ("FastAPI(", "from fastapi", "import fastapi")
UVICORN_APP_PATTERNS = (
    re.compile(r"^app\s*=\s*FastAPI\s*\(", re.MULTILINE),
    re.compile(r"^application\s*=\s*FastAPI\s*\(", re.MULTILINE),
)


def _is_port_free(host: str, port: int) -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((host, port))
        return True
    except OSError:
        return False


def _allocate_port(slug: str, host: str = DEFAULT_HOST) -> int:
    base = RUN_PORT_MIN + (hash(slug) % max(1, RUN_PORT_MAX - RUN_PORT_MIN + 1))
    for port in range(base, RUN_PORT_MAX + 1):
        if _is_port_free(host, port):
            return port
    for port in range(RUN_PORT_MIN, base):
        if _is_port_free(host, port):
            return port
    raise RuntimeError(f"无可用端口 ({RUN_PORT_MIN}-{RUN_PORT_MAX})")


def _read_head(path: Path, lines: int = 8) -> str:
    try:
        with path.open(encoding="utf-8", errors="ignore") as f:
            return "".join(f.readline() for _ in range(lines))
    except OSError:
        return ""


def _detect_filename_from_header(content: str) -> Optional[str]:
    for line in content.splitlines()[:8]:
        m = re.search(r"\(([\w.-]+\.py)\)", line)
        if m:
            return m.group(1)
        m = re.search(
            r"(?:file(?:name)?|path)\s*[:：]\s*[`\"']?([^\s`\"']+)[`\"']?",
            line,
            re.IGNORECASE,
        )
        if m:
            return Path(m.group(1).strip()).name
    return None


def repair_source_filenames(project_dir: Path) -> List[str]:
    """从文件头注释推断真实文件名，修复 module_N.py 落盘问题"""
    src_dir = project_dir / "src"
    if not src_dir.is_dir():
        return []

    repaired: List[str] = []
    for py_file in sorted(src_dir.glob("*.py")):
        head = _read_head(py_file)
        target_name = _detect_filename_from_header(head)
        if not target_name or not target_name.endswith(".py"):
            continue
        target = src_dir / target_name
        if target.resolve() == py_file.resolve():
            continue
        if target.exists() and target.read_text(encoding="utf-8") != py_file.read_text(encoding="utf-8"):
            stem = Path(target_name).stem
            suffix = Path(target_name).suffix
            n = 2
            while (src_dir / f"{stem}_{n}{suffix}").exists():
                n += 1
            target = src_dir / f"{stem}_{n}{suffix}"
        content = py_file.read_text(encoding="utf-8")
        target.write_text(content, encoding="utf-8")
        if py_file.name.startswith("module_") and py_file.resolve() != target.resolve():
            try:
                py_file.unlink()
            except OSError:
                pass
        repaired.append(str(target.relative_to(project_dir)).replace("\\", "/"))
    return repaired


def detect_entry_point(project_dir: Path) -> Dict[str, Any]:
    """检测可运行入口，返回 {type, path, module, ...}"""
    src_dir = project_dir / "src"
    wrapper = src_dir / "_nezha_web_ui.py"

    for rel in ENTRY_CANDIDATES:
        p = project_dir / rel.replace("/", os.sep)
        if not p.is_file():
            continue
        if p.name == "run.py":
            continue  # 平台 run.py 最后兜底
        entry = _analyze_entry(project_dir, p)
        if entry.get("type") != "none":
            return entry

    if src_dir.is_dir():
        for py_file in sorted(src_dir.glob("*.py")):
            if py_file.name.startswith("_nezha"):
                continue
            text = py_file.read_text(encoding="utf-8", errors="ignore")
            if "def main(" in text and "主入口" in _read_head(py_file):
                return {"type": "web_wrapper", "path": str(py_file.relative_to(project_dir)).replace("\\", "/")}
        for py_file in sorted(src_dir.glob("*.py")):
            if py_file.name.startswith("_nezha"):
                continue
            text = py_file.read_text(encoding="utf-8", errors="ignore")
            if any(m in text for m in FASTAPI_MARKERS):
                return _analyze_entry(project_dir, py_file)

    if wrapper.is_file():
        return {"type": "web_wrapper", "path": "src/_nezha_web_ui.py"}

    run_py = project_dir / "run.py"
    if run_py.is_file():
        text = run_py.read_text(encoding="utf-8", errors="ignore")
        if "uvicorn" in text or "FastAPI" in text:
            return _analyze_entry(project_dir, run_py)

    # CLI main.py 存在但无 Web UI → 使用平台包装器
    for name in ("src/main.py", "src/app.py"):
        p = project_dir / name.replace("/", os.sep)
        if p.is_file():
            text = p.read_text(encoding="utf-8", errors="ignore")
            if "def main(" in text and not any(m in text for m in FASTAPI_MARKERS):
                if wrapper.is_file():
                    return {"type": "web_wrapper", "path": "src/_nezha_web_ui.py"}
                return {"type": "web_wrapper", "path": str(p.relative_to(project_dir)).replace("\\", "/")}

    if run_py.is_file():
        return _analyze_entry(project_dir, run_py)

    return {"type": "none", "path": "", "reason": "未找到 main.py/app.py/run.py 入口"}


def _analyze_entry(project_dir: Path, path: Path) -> Dict[str, Any]:
    rel = str(path.relative_to(project_dir)).replace("\\", "/")
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return {"type": "none", "path": rel, "reason": "无法读取入口文件"}

    is_fastapi = any(m in text for m in FASTAPI_MARKERS) or any(
        p.search(text) for p in UVICORN_APP_PATTERNS
    )
    if is_fastapi:
        if rel.startswith("src/"):
            module = rel.replace("/", ".").replace(".py", "")
        else:
            module = Path(rel).stem
        app_var = "app" if re.search(r"\bapp\s*=\s*FastAPI", text) else "application"
        return {
            "type": "uvicorn",
            "path": rel,
            "module": module,
            "app": app_var,
        }

    if path.name == "run.py" or "uvicorn" in text:
        return {"type": "script", "path": rel, "command": [sys.executable, rel]}

    if "def main(" in text:
        return {"type": "web_wrapper", "path": rel, "reason": "CLI 应用，使用平台 Web 包装器"}

    return {"type": "script", "path": rel, "command": [sys.executable, rel]}


class ProjectRunner:
    """管理各 slug 的生成系统子进程（单例）"""

    def __init__(self):
        self._runs: Dict[str, Dict[str, Any]] = {}

    def status(self, slug: str) -> Dict[str, Any]:
        info = self._runs.get(slug)
        if not info:
            return {"running": False, "slug": slug}
        proc: subprocess.Popen = info["process"]
        code = proc.poll()
        if code is not None:
            self._runs.pop(slug, None)
            return {
                "running": False,
                "slug": slug,
                "exit_code": code,
                "url": info.get("url", ""),
            }
        return {
            "running": True,
            "slug": slug,
            "pid": proc.pid,
            "port": info.get("port"),
            "url": info.get("url", ""),
            "entry": info.get("entry"),
            "started_at": info.get("started_at"),
        }

    def stop(self, slug: str) -> Dict[str, Any]:
        info = self._runs.pop(slug, None)
        if not info:
            return {"ok": True, "slug": slug, "stopped": False, "reason": "未在运行"}
        proc: subprocess.Popen = info["process"]
        try:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)
        except Exception as e:
            log.warning(f"停止进程失败 [{slug}]: {e}")
        return {"ok": True, "slug": slug, "stopped": True, "pid": info.get("pid")}

    def run(self, project_dir: Path, slug: str) -> Dict[str, Any]:
        if not slug or ".." in slug or "/" in slug or "\\" in slug:
            raise ValueError("非法项目 slug")

        project_dir = project_dir.resolve()
        if not project_dir.is_dir():
            raise FileNotFoundError(f"项目目录不存在: {project_dir}")

        existing = self.status(slug)
        if existing.get("running"):
            return {"ok": True, "already_running": True, **existing}

        repair_source_filenames(project_dir)
        entry = detect_entry_point(project_dir)
        if entry.get("type") == "none":
            # 尝试生成平台包装器
            from .artifact_writer import ArtifactWriter
            from .project_manager import ProjectManager

            aw = ArtifactWriter(ProjectManager())
            aw.ensure_web_wrapper(str(slug), project_dir)
            entry = detect_entry_point(project_dir)
            if entry.get("type") == "none":
                return {"ok": False, "error": entry.get("reason", "无法检测入口"), "entry": entry}

        port = _allocate_port(slug)
        env = os.environ.copy()
        env["NEZHA_APP_PORT"] = str(port)
        env["NEZHA_APP_HOST"] = DEFAULT_HOST
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"

        cmd, url = self._build_command(project_dir, entry, port, env)
        log.info(f"启动项目 [{slug}]: {' '.join(cmd)} @ {url}")

        # 写入日志文件而非 PIPE，避免 uvicorn 输出填满缓冲区后子进程阻塞
        log_dir = project_dir / ".meta"
        log_dir.mkdir(parents=True, exist_ok=True)
        run_log = log_dir / "run.log"
        try:
            from .storage_policy import rotate_run_log
            rotate_run_log(run_log)
        except Exception:
            pass
        log_fh = open(run_log, "a", encoding="utf-8")
        log_fh.write(f"\n--- start {time.strftime('%Y-%m-%d %H:%M:%S')} port={port} ---\n")
        log_fh.flush()

        proc = subprocess.Popen(
            cmd,
            cwd=str(project_dir),
            env=env,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0,
        )

        # 等待服务就绪（最多 8 秒）
        ready = self._wait_for_http(url, timeout=8.0)
        if not ready and proc.poll() is not None:
            log_fh.close()
            try:
                out = run_log.read_text(encoding="utf-8", errors="replace")[-2000:]
            except OSError:
                out = ""
            self._runs.pop(slug, None)
            return {
                "ok": False,
                "error": "进程已退出",
                "output": out,
                "entry": entry,
            }

        self._runs[slug] = {
            "process": proc,
            "port": port,
            "url": url,
            "entry": entry,
            "pid": proc.pid,
            "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        return {
            "ok": True,
            "running": True,
            "slug": slug,
            "pid": proc.pid,
            "port": port,
            "url": url,
            "entry": entry,
            "ready": ready,
        }

    def _build_command(
        self,
        project_dir: Path,
        entry: Dict[str, Any],
        port: int,
        env: dict,
    ) -> Tuple[List[str], str]:
        host = DEFAULT_HOST
        etype = entry.get("type")

        if etype == "uvicorn":
            module = entry["module"]
            app_var = entry.get("app", "app")
            cmd = [
                sys.executable, "-m", "uvicorn",
                f"{module}:{app_var}",
                "--host", host,
                "--port", str(port),
            ]
            return cmd, f"http://{host}:{port}/"

        if etype == "web_wrapper":
            wrapper_rel = "src/_nezha_web_ui.py"
            cmd = [sys.executable, "-m", "uvicorn", "src._nezha_web_ui:app", "--host", host, "--port", str(port)]
            return cmd, f"http://{host}:{port}/"

        if etype == "script":
            command = entry.get("command")
            if command:
                return command, f"http://{host}:{port}/" if "uvicorn" in " ".join(command) else ""

        rel = entry.get("path", "run.py")
        cmd = [sys.executable, rel]
        return cmd, f"http://{host}:{port}/"

    def _wait_for_http(self, url: str, timeout: float = 8.0) -> bool:
        if not url or not url.startswith("http"):
            time.sleep(0.5)
            return True
        try:
            import urllib.request
            deadline = time.time() + timeout
            while time.time() < deadline:
                try:
                    with urllib.request.urlopen(url, timeout=1.5) as resp:
                        if resp.status < 500:
                            return True
                except Exception:
                    time.sleep(0.35)
        except Exception:
            pass
        return False


# 全局单例
project_runner = ProjectRunner()
