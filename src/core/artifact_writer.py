"""
智能体产出落盘 — 阶段输出写入 projects/{slug}/ 目录结构
不修改五大智能体 prompt，在 orchestrator 层调用
"""
import logging
import os
import re
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any

from .project_manager import ProjectManager

log = logging.getLogger("artifact_writer")

# 智能体名 → 落盘阶段键
AGENT_STAGE_MAP = {
    "requirements": "requirements",
    "design": "design",
    "coding": "coding",
    "testing": "testing",
    "integration": "deploy",
}

# 阶段 → 主文档路径
STAGE_DOC_PATH = {
    "requirements": "docs/requirements.md",
    "design": "docs/design.md",
    "deploy": "docs/integration.md",
    "integration": "docs/integration.md",
}

CODE_BLOCK_RE = re.compile(
    r"```(?P<lang>[^\n`]*?)\s*(?:\{(?P<filename>[^}\n]+)\})?\s*\n(?P<code>.*?)```",
    re.DOTALL,
)

LANG_WITH_FILENAME_RE = re.compile(
    r"^([\w+#.-]+)\s+(.+)$",
)

FILENAME_IN_COMMENT_RE = re.compile(
    r"(?:^|\n)\s*(?:#\s*)?(?:file(?:name)?|path)\s*[:：]\s*[`\"']?([^\s`\"']+)[`\"']?",
    re.IGNORECASE,
)

PLANTUML_BLOCK_RE = re.compile(
    r"```(?:plantuml|puml|uml)\s*(?:\{(?P<filename>[^}\n]+)\})?\s*\n(?P<code>.*?)```",
    re.DOTALL | re.IGNORECASE,
)

PLANTUML_INLINE_RE = re.compile(
    r"(@startuml[\s\S]*?@enduml)",
    re.IGNORECASE,
)

MODULE_HEADING_RE = re.compile(
    r"^##\s+(?:\{(?P<filename>[^}]+)\}\s*)?(?P<title>.+?)\s*$",
    re.MULTILINE,
)

SECTION_HEADING_RE = re.compile(
    r"^##\s+(?:\{(?P<filename>[^}]+)\}\s*)?(?P<title>.+?)\s*$",
    re.MULTILINE,
)


def _slugify_filename(title: str) -> str:
    """标题 → 安全文件名"""
    s = re.sub(r"[^\w\u4e00-\u9fff\-]+", "-", title.strip(), flags=re.UNICODE)
    s = re.sub(r"-+", "-", s).strip("-").lower()
    return (s or "section")[:60]


def _parse_lang_token(lang_raw: str) -> tuple:
    """解析围栏语言标记：python / python main.py / src/app.py"""
    lang_raw = (lang_raw or "").strip()
    if not lang_raw:
        return "", ""
    m = LANG_WITH_FILENAME_RE.match(lang_raw)
    if m:
        lang_part = m.group(1).strip()
        name_part = m.group(2).strip().strip("`\"'")
        if "." in name_part or "/" in name_part:
            return lang_part, name_part
    if lang_raw.endswith(".py") or "/" in lang_raw or "." in lang_raw:
        return _guess_extension(lang_raw.split("/")[-1].split(".")[0]), lang_raw
    return lang_raw, ""


def _resolve_code_rel_path(filename: str) -> str:
    """代码块目标相对路径（相对项目根）"""
    filename = filename.replace("\\", "/").lstrip("/")
    if ".." in filename.split("/"):
        filename = Path(filename).name

    root_names = {
        "requirements.txt", "run.py", "run.bat", "run.sh",
        "Dockerfile", "pyproject.toml",
    }
    if filename in root_names:
        return filename
    if filename.startswith(("src/", "static/", "tests/", "docs/")):
        return filename
    if filename.endswith((".html", ".css", ".js")):
        return f"static/{filename}"
    if filename.endswith(".txt") and filename == "requirements.txt":
        return filename
    return f"src/{filename}"


def _guess_extension(lang: str) -> str:
    lang = (lang or "").lower().strip()
    mapping = {
        "python": "py", "py": "py",
        "javascript": "js", "js": "js", "typescript": "ts", "ts": "ts",
        "java": "java", "go": "go", "rust": "rs", "c": "c", "cpp": "cpp",
        "html": "html", "css": "css", "json": "json", "yaml": "yaml", "yml": "yaml",
        "bash": "sh", "shell": "sh", "sh": "sh",
        "sql": "sql", "markdown": "md", "md": "md",
    }
    return mapping.get(lang, "txt")


def extract_code_blocks(output: str) -> List[Tuple[str, str, str]]:
    """从 markdown 输出解析代码块 → [(filename, lang, code), ...]"""
    blocks = []
    seen_names = set()
    for i, m in enumerate(CODE_BLOCK_RE.finditer(output or "")):
        lang_raw = (m.group("lang") or "").strip()
        lang, lang_filename = _parse_lang_token(lang_raw)
        filename = (m.group("filename") or lang_filename or "").strip()
        code = m.group("code")
        if not code or not code.strip():
            continue

        # 跳过 plantuml 块（由专门逻辑处理）
        if lang.lower() in ("plantuml", "puml", "uml"):
            continue

        if not filename:
            prefix = output[max(0, m.start() - 200): m.start()]
            fm = FILENAME_IN_COMMENT_RE.search(prefix)
            if fm:
                filename = fm.group(1).strip()

        if not filename:
            first_line = code.strip().split("\n", 1)[0]
            fm = FILENAME_IN_COMMENT_RE.search(first_line)
            if fm:
                filename = fm.group(1).strip()

        if not filename:
            ext = _guess_extension(lang)
            filename = f"main.{ext}" if i == 0 and ext != "txt" else f"module_{i + 1}.{_guess_extension(lang)}"

        rel_path = _resolve_code_rel_path(filename)
        dedupe_key = rel_path.lower()
        if dedupe_key in seen_names:
            stem = Path(rel_path).stem
            suffix = Path(rel_path).suffix
            parent = str(Path(rel_path).parent)
            rel_path = f"{parent}/{stem}_{i + 1}{suffix}" if parent != "." else f"{stem}_{i + 1}{suffix}"
            rel_path = rel_path.replace("\\", "/").lstrip("./")
        seen_names.add(dedupe_key)
        blocks.append((rel_path, lang, code.rstrip() + "\n"))
    return blocks


def extract_plantuml_blocks(output: str) -> List[Tuple[str, str]]:
    """解析 PlantUML → [(filename, content), ...]"""
    blocks: List[Tuple[str, str]] = []
    seen = set()

    for i, m in enumerate(PLANTUML_BLOCK_RE.finditer(output or "")):
        filename = (m.group("filename") or "").strip()
        code = m.group("code").strip()
        if not code:
            continue
        if not filename:
            filename = f"diagram_{i + 1}.puml"
        if not filename.endswith(".puml"):
            filename = f"{Path(filename).stem}.puml"
        base = Path(filename).name
        if base in seen:
            base = f"diagram_{i + 1}.puml"
        seen.add(base)
        content = code if code.startswith("@startuml") else f"@startuml\n{code}\n@enduml"
        blocks.append((base, content + "\n"))

    # 内联 @startuml 块（未被 ``` 包裹）
    for i, m in enumerate(PLANTUML_INLINE_RE.finditer(output or "")):
        code = m.group(1).strip()
        if not code:
            continue
        # 跳过已在 code block 中处理的
        base = f"inline_diagram_{i + 1}.puml"
        if base not in seen:
            seen.add(base)
            blocks.append((base, code + "\n"))

    return blocks


def extract_markdown_sections(output: str) -> List[Tuple[str, str, str]]:
    """按 ## 标题拆分 → [(filename, title, body), ...]"""
    text = output or ""
    matches = list(SECTION_HEADING_RE.finditer(text))
    if len(matches) < 2:
        return []

    sections = []
    for i, m in enumerate(matches):
        title = (m.group("title") or "").strip()
        filename = (m.group("filename") or "").strip()
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        if not body:
            continue
        if not filename:
            filename = f"{_slugify_filename(title)}.md"
        elif not filename.endswith(".md"):
            filename = f"{Path(filename).stem}.md"
        sections.append((Path(filename).name, title, body))
    return sections


class ArtifactWriter:
    """将智能体输出写入项目目录"""

    def __init__(self, project_manager: ProjectManager = None):
        self.pm = project_manager or ProjectManager()

    def _write_design_artifacts(self, slug: str, output: str) -> List[str]:
        """设计阶段：PlantUML、模块文档、架构索引"""
        written = []

        # PlantUML → docs/diagrams/
        puml_blocks = extract_plantuml_blocks(output)
        for fname, content in puml_blocks:
            rel = f"docs/diagrams/{fname}"
            self.pm.write_file(slug, rel, content)
            written.append(rel)

        # 模块文档 → docs/modules/
        sections = extract_markdown_sections(output)
        module_files = []
        for fname, title, body in sections:
            rel = f"docs/modules/{fname}"
            md = f"# {title}\n\n{body}\n"
            self.pm.write_file(slug, rel, md)
            written.append(rel)
            module_files.append((fname, title))

        # 架构索引 → docs/architecture/README.md
        if puml_blocks or module_files:
            lines = [
                "# 架构文档索引",
                "",
                f"> 自动生成于 {time.strftime('%Y-%m-%d %H:%M:%S')}",
                "",
            ]
            if module_files:
                lines.append("## 模块说明")
                lines.append("")
                for fname, title in module_files:
                    lines.append(f"- [{title}](../modules/{fname})")
                lines.append("")
            if puml_blocks:
                lines.append("## 架构图 (PlantUML)")
                lines.append("")
                for fname, _ in puml_blocks:
                    lines.append(f"- [{fname}](../diagrams/{fname})")
                lines.append("")
            self.pm.write_file(slug, "docs/architecture/README.md", "\n".join(lines))
            written.append("docs/architecture/README.md")

        return written

    def _write_requirements_artifacts(self, slug: str, output: str) -> List[str]:
        """需求阶段：多节拆分 → docs/requirements/*.md"""
        written = []
        sections = extract_markdown_sections(output)
        if len(sections) < 2:
            return written

        index_lines = [
            "# 需求文档索引",
            "",
            f"> 自动生成于 {time.strftime('%Y-%m-%d %H:%M:%S')}",
            "",
        ]
        for fname, title, body in sections:
            rel = f"docs/requirements/{fname}"
            md = f"# {title}\n\n{body}\n"
            self.pm.write_file(slug, rel, md)
            written.append(rel)
            index_lines.append(f"- [{title}]({fname})")

        self.pm.write_file(
            slug, "docs/requirements/README.md", "\n".join(index_lines) + "\n"
        )
        written.append("docs/requirements/README.md")
        return written

    def write_stage_output(
        self,
        slug: str,
        agent_name: str,
        output: str,
        status: str = "done",
    ) -> Dict[str, Any]:
        """阶段完成后落盘，返回写入的文件列表"""
        if not slug or not output:
            return {"written": [], "skipped": True}

        stage = AGENT_STAGE_MAP.get(agent_name.replace("_refine", ""), agent_name)
        ts = time.strftime("%Y%m%d_%H%M%S")
        written = []

        try:
            # 1. artifacts 原始输出
            artifact_path = f"artifacts/{stage}/{ts}.md"
            header = f"# {agent_name} @ {time.strftime('%Y-%m-%d %H:%M:%S')}\n\n"
            self.pm.write_file(slug, artifact_path, header + output)
            written.append(artifact_path)

            # 2. 主文档
            doc_path = STAGE_DOC_PATH.get(stage)
            if doc_path:
                self.pm.write_file(slug, doc_path, output)
                written.append(doc_path)

            # 3. 阶段专属多文件落盘
            if stage == "requirements":
                written.extend(self._write_requirements_artifacts(slug, output))
            elif stage == "design":
                written.extend(self._write_design_artifacts(slug, output))

            # 4. 代码/测试文件
            if stage == "coding":
                blocks = extract_code_blocks(output)
                for rel, _lang, code in blocks:
                    self.pm.write_file(slug, rel, code)
                    written.append(rel)
                if not blocks and output.strip():
                    self.pm.write_file(slug, "src/README.md", output)
                    written.append("src/README.md")

            elif stage == "testing":
                blocks = extract_code_blocks(output)
                test_files = []
                for fname, _lang, code in blocks:
                    rel = f"tests/{fname}"
                    self.pm.write_file(slug, rel, code)
                    test_files.append(rel)
                if test_files:
                    written.extend(test_files)
                else:
                    self.pm.write_file(slug, "tests/test_plan.md", output)
                    written.append("tests/test_plan.md")

            # 5. 集成阶段后处理：启动脚本、依赖、Web 包装
            if stage in ("deploy", "integration"):
                try:
                    extra = self.finalize_runnable_project(slug)
                    written.extend(extra)
                except Exception as e:
                    log.warning(f"集成后处理失败 [{slug}]: {e}")

            # 6. 更新 pipeline 状态
            self.pm.update_stage_status(slug, stage, status)

            log.info(f"落盘完成 [{slug}/{agent_name}]: {len(written)} 文件")
            try:
                from .storage_policy import prune_artifacts
                prune_artifacts(self.pm.get_project_path(slug))
            except Exception as e:
                log.warning(f"artifacts retention 失败 [{slug}]: {e}")
            return {"written": written, "stage": stage, "artifact": artifact_path}

        except Exception as e:
            log.error(f"落盘失败 [{slug}/{agent_name}]: {e}")
            return {"written": written, "error": str(e)}

    def finalize_runnable_project(self, slug: str) -> List[str]:
        """集成后处理：修复文件名、requirements、run 脚本、Web UI"""
        from .project_runner import repair_source_filenames

        written: List[str] = []
        project_dir = self.pm.get_project_path(slug)

        for rel in repair_source_filenames(project_dir):
            written.append(rel)

        written.extend(self._ensure_requirements(slug, project_dir))
        written.extend(self._ensure_run_scripts(slug, project_dir))
        written.extend(self._ensure_static_index(slug, project_dir))
        written.extend(self.ensure_web_wrapper(slug, project_dir))
        return written

    def _ensure_static_index(self, slug: str, project_dir: Path) -> List[str]:
        """将 static/module_*.html 提升为 index.html，供 FastAPI 根路由服务"""
        static_dir = project_dir / "static"
        index_html = static_dir / "index.html"
        if index_html.is_file() and index_html.stat().st_size > 100:
            return []
        if not static_dir.is_dir():
            return []
        for html in sorted(static_dir.glob("*.html")):
            if html.name == "index.html":
                continue
            try:
                content = html.read_text(encoding="utf-8")
            except OSError:
                continue
            if len(content) > 100:
                self.pm.write_file(slug, "static/index.html", content)
                return ["static/index.html"]
        return []

    def _scan_python_imports(self, project_dir: Path) -> List[str]:
        """从 src/*.py 推断第三方依赖"""
        known_stdlib = {
            "abc", "argparse", "asyncio", "collections", "contextlib", "copy",
            "csv", "dataclasses", "datetime", "enum", "functools", "hashlib",
            "http", "importlib", "io", "itertools", "json", "logging", "math",
            "os", "pathlib", "re", "shutil", "socket", "sqlite3", "string",
            "subprocess", "sys", "tempfile", "textwrap", "threading", "time",
            "typing", "unittest", "urllib", "uuid", "warnings", "weakref",
        }
        mapping = {
            "fastapi": "fastapi",
            "uvicorn": "uvicorn[standard]",
            "pydantic": "pydantic",
            "flask": "flask",
            "jinja2": "jinja2",
            "requests": "requests",
            "httpx": "httpx",
            "sqlalchemy": "sqlalchemy",
            "pytest": "pytest",
        }
        found = set()
        src = project_dir / "src"
        if not src.is_dir():
            return []
        import_re = re.compile(r"^\s*(?:from|import)\s+([\w.]+)", re.MULTILINE)
        for py in src.glob("**/*.py"):
            try:
                text = py.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for m in import_re.finditer(text):
                top = m.group(1).split(".")[0]
                if top in known_stdlib:
                    continue
                if top in mapping:
                    found.add(mapping[top])
        if any("fastapi" in f for f in found) or (src / "_nezha_web_ui.py").exists():
            found.add("fastapi")
            found.add("uvicorn[standard]")
        return sorted(found)

    def _ensure_requirements(self, slug: str, project_dir: Path) -> List[str]:
        req_path = project_dir / "requirements.txt"
        if req_path.is_file() and req_path.stat().st_size > 0:
            return []
        packages = self._scan_python_imports(project_dir)
        if not packages:
            packages = ["fastapi", "uvicorn[standard]"]
        content = "\n".join(packages) + "\n"
        self.pm.write_file(slug, "requirements.txt", content)
        return ["requirements.txt"]

    def _ensure_run_scripts(self, slug: str, project_dir: Path) -> List[str]:
        written = []
        if not (project_dir / "run.py").is_file():
            run_py = '''#!/usr/bin/env python3
"""平台自动生成启动器 — 由 NexaFlow 流水线集成阶段创建"""
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "src")
if os.path.isdir(SRC) and SRC not in sys.path:
    sys.path.insert(0, SRC)

PORT = int(os.environ.get("NEZHA_APP_PORT", "8765"))
HOST = os.environ.get("NEZHA_APP_HOST", "127.0.0.1")


def _try_uvicorn():
    for mod in ("app", "main", "_nezha_web_ui"):
        path = os.path.join(SRC, mod + ".py")
        if not os.path.isfile(path):
            continue
        try:
            import importlib
            m = importlib.import_module(mod)
            app = getattr(m, "app", None) or getattr(m, "application", None)
            if app is not None:
                import uvicorn
                uvicorn.run(app, host=HOST, port=PORT)
                return True
        except Exception as exc:
            print(f"[run.py] 无法加载 {mod}: {exc}", file=sys.stderr)
    return False


def _try_main():
    for mod in ("main", "app"):
        path = os.path.join(SRC, mod + ".py")
        if not os.path.isfile(path):
            continue
        import importlib
        m = importlib.import_module(mod)
        if hasattr(m, "main"):
            return m.main()
    return None


if __name__ == "__main__":
    if _try_uvicorn():
        sys.exit(0)
    code = _try_main()
    sys.exit(code if isinstance(code, int) else 0)
'''
            self.pm.write_file(slug, "run.py", run_py)
            written.append("run.py")

        port = os.environ.get("NEZHA_APP_PORT", "8765")
        if not (project_dir / "run.bat").is_file():
            bat = f'''@echo off
set NEZHA_APP_PORT={port}
set NEZHA_APP_HOST=127.0.0.1
cd /d "%~dp0"
python run.py
'''
            self.pm.write_file(slug, "run.bat", bat)
            written.append("run.bat")

        if not (project_dir / "run.sh").is_file():
            sh = f'''#!/usr/bin/env bash
export NEZHA_APP_PORT={port}
export NEZHA_APP_HOST=127.0.0.1
cd "$(dirname "$0")"
python3 run.py
'''
            self.pm.write_file(slug, "run.sh", sh)
            written.append("run.sh")
        return written

    def ensure_web_wrapper(self, slug: str, project_dir: Path = None) -> List[str]:
        """若无 Web UI，生成 FastAPI 简易操作面板"""
        project_dir = project_dir or self.pm.get_project_path(slug)
        static_dir = project_dir / "static"
        has_static = static_dir.is_dir() and any(static_dir.iterdir())
        src_dir = project_dir / "src"
        has_fastapi = False
        if src_dir.is_dir():
            for py in src_dir.glob("*.py"):
                if py.name.startswith("_nezha"):
                    continue
                try:
                    text = py.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                if "FastAPI" in text:
                    has_fastapi = True
                    break

        if has_fastapi and has_static:
            return []

        written = []
        wrapper = src_dir / "_nezha_web_ui.py"
        if not wrapper.is_file():
            ui_py = '''"""平台 Web 操作面板 — 为 CLI/无 UI 项目提供浏览器界面"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
PORT = int(os.environ.get("NEZHA_APP_PORT", "8765"))
HOST = os.environ.get("NEZHA_APP_HOST", "127.0.0.1")

app = FastAPI(title="生成系统", docs_url="/docs")
STATIC = ROOT / "static"
STATIC.mkdir(parents=True, exist_ok=True)


def _find_cli_main() -> Optional[Path]:
    for name in ("main.py", "app.py"):
        p = SRC / name
        if p.is_file():
            return p
    for py in sorted(SRC.glob("*.py")):
        if py.name.startswith("_nezha"):
            continue
        text = py.read_text(encoding="utf-8", errors="ignore")
        if "def main(" in text:
            return py
    return None


def _run_cli(args: List[str]) -> Dict[str, Any]:
    main_py = _find_cli_main()
    if not main_py:
        raise HTTPException(404, "未找到 CLI 入口")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SRC) + os.pathsep + env.get("PYTHONPATH", "")
    proc = subprocess.run(
        [sys.executable, str(main_py)] + args,
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
    )
    return {
        "returncode": proc.returncode,
        "stdout": proc.stdout or "",
        "stderr": proc.stderr or "",
    }


@app.get("/", response_class=HTMLResponse)
async def index():
    index_html = STATIC / "index.html"
    if index_html.is_file():
        return HTMLResponse(index_html.read_text(encoding="utf-8"))
    return HTMLResponse(_DEFAULT_HTML)


@app.get("/api/health")
async def health():
    return {"status": "ok", "entry": str(_find_cli_main() or "")}


@app.get("/api/tasks")
async def list_tasks():
  result = _run_cli(["list"])
  return result


@app.post("/api/tasks")
async def add_task(body: Dict[str, Any]):
    title = str(body.get("title", "")).strip()
    priority = str(body.get("priority", "中")).strip() or "中"
    if not title:
        raise HTTPException(400, "title 不能为空")
    return _run_cli(["add", title, priority])


@app.post("/api/tasks/{task_id}/done")
async def done_task(task_id: str):
    return _run_cli(["done", task_id])


@app.delete("/api/tasks/{task_id}")
async def remove_task(task_id: str):
    return _run_cli(["remove", task_id])


if STATIC.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")


_DEFAULT_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>生成系统</title>
  <style>
    * { box-sizing: border-box; }
    body { font-family: system-ui, sans-serif; margin: 0; background: #0b1220; color: #e2e8f0; }
    header { padding: 16px 20px; border-bottom: 1px solid #1e293b; }
    h1 { margin: 0; font-size: 18px; }
    main { max-width: 720px; margin: 0 auto; padding: 20px; }
    .card { background: #111827; border: 1px solid #1f2937; border-radius: 8px; padding: 16px; margin-bottom: 16px; }
    input, select, button { font: inherit; padding: 8px 10px; border-radius: 6px; border: 1px solid #334155; background: #0f172a; color: #e2e8f0; }
    button { cursor: pointer; background: #0891b2; border-color: #0891b2; }
    button:hover { filter: brightness(1.1); }
    pre { white-space: pre-wrap; background: #020617; padding: 12px; border-radius: 6px; overflow: auto; }
    .row { display: flex; gap: 8px; flex-wrap: wrap; }
    .row input { flex: 1; min-width: 160px; }
  </style>
</head>
<body>
  <header><h1>生成系统 — 任务管理</h1></header>
  <main>
    <div class="card">
      <div class="row">
        <input id="title" placeholder="任务标题" />
        <select id="priority"><option>高</option><option selected>中</option><option>低</option></select>
        <button onclick="addTask()">添加</button>
        <button onclick="refresh()">刷新列表</button>
      </div>
    </div>
    <div class="card"><pre id="output">加载中...</pre></div>
  </main>
  <script>
    async function refresh() {
      const r = await fetch('/api/tasks');
      const d = await r.json();
      document.getElementById('output').textContent = d.stdout || d.stderr || JSON.stringify(d, null, 2);
    }
    async function addTask() {
      const title = document.getElementById('title').value;
      const priority = document.getElementById('priority').value;
      await fetch('/api/tasks', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({title, priority})});
      document.getElementById('title').value = '';
      refresh();
    }
    refresh();
  </script>
</body>
</html>"""


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=HOST, port=PORT)
'''
            self.pm.write_file(slug, "src/_nezha_web_ui.py", ui_py)
            written.append("src/_nezha_web_ui.py")

        index_html = static_dir / "index.html"
        if not has_static and not index_html.is_file():
            static_dir.mkdir(parents=True, exist_ok=True)
            # 使用内嵌默认页，写入轻量 redirect
            html = '''<!DOCTYPE html><html><head><meta charset="utf-8">
<meta http-equiv="refresh" content="0;url=/" />
<title>生成系统</title></head><body></body></html>'''
            self.pm.write_file(slug, "static/index.html", html)
            written.append("static/index.html")

        return written
