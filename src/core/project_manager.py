"""
项目目录管理 — 创建/列出/读写项目文件，路径沙箱隔离
支持平台内 projects/{slug}/ 与外部自定义 root_path
"""
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

log = logging.getLogger("project_manager")

# 项目根目录（可通过 NEZHA_PROJECTS_ROOT 覆盖）
PROJECTS_ROOT = Path(
    os.environ.get("NEZHA_PROJECTS_ROOT", "")
    or str(Path(__file__).resolve().parent.parent.parent / "projects")
)

STAGE_KEYS = ["requirements", "design", "coding", "testing", "deploy"]

DEFAULT_PIPELINE = {
    "current_stage": "requirements",
    "stages": {
        s: {"status": "idle", "progress": 0, "updated_at": ""}
        for s in STAGE_KEYS
    },
    "progress": 0,
    "updated_at": "",
}

PROJECT_SUBDIRS = (
    "docs", "docs/requirements", "docs/diagrams", "docs/modules",
    "docs/architecture", "src", "tests", "artifacts", "artifacts/testing",
    "knowledge", ".meta", ".meta/history", ".meta/chroma",
)

DEFAULT_PATHS = {
    "docs": "docs",
    "requirements": "docs/requirements",
    "diagrams": "docs/diagrams",
    "modules": "docs/modules",
    "architecture": "docs/architecture",
    "src": "src",
    "tests": "tests",
    "artifacts": "artifacts",
    "knowledge": "knowledge",
    "meta": ".meta",
}

DEFAULT_CONSTRAINTS = {
    "version": 1,
    "description": "项目级约束：overrides 覆盖全局键，append 追加，disabled_global 禁用全局键",
    "overrides": {},
    "append": {},
    "disabled_global": [],
}

# 模块级单例，供 platform_constraints / conversation_memory 解析外部路径
_default_manager: Optional["ProjectManager"] = None


def get_default_project_manager() -> "ProjectManager":
    global _default_manager
    if _default_manager is None:
        _default_manager = ProjectManager()
    return _default_manager


def set_default_project_manager(pm: "ProjectManager") -> None:
    global _default_manager
    _default_manager = pm


def sanitize_slug(name: str) -> str:
    """项目名 → 安全目录 slug（防路径穿越）"""
    if not name or not str(name).strip():
        return "unnamed-project"
    s = str(name).strip().lower()
    s = re.sub(r"[^\w\u4e00-\u9fff\-]+", "-", s, flags=re.UNICODE)
    s = re.sub(r"-+", "-", s).strip("-")
    if not s:
        s = "unnamed-project"
    if s in (".", "..") or ".." in s:
        s = "unnamed-project"
    return s[:80]


def normalize_root_path(path: str) -> Path:
    """规范化 Windows/Unix 绝对路径"""
    if not path or not str(path).strip():
        raise ValueError("root_path 不能为空")
    raw = str(path).strip().strip('"').strip("'")
    p = Path(raw).expanduser()
    if not p.is_absolute():
        raise ValueError("root_path 必须是绝对路径")
    return p.resolve()


def is_valid_windows_path_hint(path: str) -> bool:
    """前端路径格式校验提示用"""
    if not path or not str(path).strip():
        return False
    raw = str(path).strip()
    if re.match(r"^[A-Za-z]:\\", raw):
        return True
    if raw.startswith("\\\\"):
        return True
    if raw.startswith("/"):
        return True
    return False


class ProjectManager:
    """管理项目目录结构与沙箱读写（平台内 + 外部 root_path）"""

    REGISTRY_FILE = ".registry.json"

    def __init__(self, root: Path = None):
        self.root = Path(root or PROJECTS_ROOT)
        self.root.mkdir(parents=True, exist_ok=True)
        self._registry: Dict[str, dict] = {}
        self._load_registry()
        self._prune_stale_registry()
        self._migrate_legacy_projects()

    @property
    def _registry_path(self) -> Path:
        """注册表与 self.root 同目录；测试 monkeypatch root 时须同步生效"""
        return self.root / self.REGISTRY_FILE

    # ─── 注册表 ───────────────────────────────────────
    def _load_registry(self):
        if self._registry_path.exists():
            try:
                data = json.loads(self._registry_path.read_text(encoding="utf-8"))
                self._registry = data.get("projects", {}) if isinstance(data, dict) else {}
            except (json.JSONDecodeError, OSError) as e:
                log.warning(f"注册表读取失败: {e}")
                self._registry = {}
        else:
            self._registry = {}

    def _save_registry(self):
        self._registry_path.parent.mkdir(parents=True, exist_ok=True)
        self._registry_path.write_text(
            json.dumps({"projects": self._registry}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _should_prune_registry_entry(self, entry: dict) -> bool:
        """是否应从注册表移除该条目"""
        rp = entry.get("root_path", "")
        if not rp:
            return True
        root = Path(rp)
        pj = root / "project.json"
        if not root.is_dir() or not pj.exists():
            return True
        try:
            root.resolve().relative_to(self.root.resolve())
            return False
        except ValueError:
            pass
        norm = str(rp).replace("\\", "/").lower()
        if "pytest-of" in norm and entry.get("source", "platform") == "platform":
            return True
        return False

    def _prune_stale_registry(self) -> int:
        """移除不存在、无 project.json 或 pytest 误入的生产注册项"""
        removed: List[str] = []
        for slug, entry in list(self._registry.items()):
            if self._should_prune_registry_entry(entry):
                removed.append(slug)
        for slug in removed:
            self._registry.pop(slug, None)
        if removed:
            self._save_registry()
            log.info(f"注册表清理: 移除 {len(removed)} 条无效项")
        return len(removed)

    def _register(self, slug: str, root_path: Path, source: str, name: str):
        self._registry[slug] = {
            "root_path": str(root_path.resolve()),
            "source": source,
            "name": name,
            "registered_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        self._save_registry()

    def _unregister(self, slug: str):
        self._registry.pop(slug, None)
        self._save_registry()

    def _migrate_legacy_projects(self):
        """扫描 projects/ 下旧项目，补登记到注册表"""
        if not self.root.exists():
            return
        for d in self.root.iterdir():
            if not d.is_dir() or d.name.startswith("."):
                continue
            pj = d / "project.json"
            if not pj.exists():
                continue
            slug = d.name
            if slug in self._registry:
                continue
            pname = slug
            try:
                meta = json.loads(pj.read_text(encoding="utf-8"))
                slug = meta.get("slug") or slug
                pname = meta.get("name", slug)
            except (json.JSONDecodeError, OSError):
                pass
            self._register(slug, d.resolve(), "platform", pname)

    def _unique_slug(self, base_slug: str) -> str:
        slug = base_slug
        n = 1
        while slug in self._registry or (self.root / slug).exists():
            slug = f"{base_slug}-{n}"
            n += 1
        return slug

    def _init_project_structure(self, project_dir: Path):
        for sub in PROJECT_SUBDIRS:
            (project_dir / sub).mkdir(parents=True, exist_ok=True)

    def _write_default_constraints(self, project_dir: Path):
        cf = project_dir / ".meta" / "constraints.json"
        if not cf.exists():
            cf.write_text(
                json.dumps(DEFAULT_CONSTRAINTS, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

    def _maybe_git_init(self, project_dir: Path):
        git_dir = project_dir / ".git"
        if git_dir.exists():
            return False
        try:
            subprocess.run(
                ["git", "init"],
                cwd=str(project_dir),
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            log.info(f"git init: {project_dir}")
            return True
        except Exception as e:
            log.warning(f"git init 失败 [{project_dir}]: {e}")
            return False

    def _build_project_meta(
        self,
        name: str,
        slug: str,
        root_path: Path,
        source: str,
        workspace_id: str = "",
        git_init: bool = False,
        auto_run_tests: bool = False,
    ) -> dict:
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        return {
            "id": uuid.uuid4().hex[:12],
            "name": name.strip() or slug,
            "slug": slug,
            "root_path": str(root_path.resolve()),
            "source": source,
            "created_at": now,
            "current_stage": "requirements",
            "workspace_id": workspace_id or "",
            "paths": dict(DEFAULT_PATHS),
            "git_init": bool(git_init),
            "auto_run_tests": bool(auto_run_tests),
            "global_constraints_applied": [
                "iso_29148", "security_coding", "enterprise_architecture",
            ],
        }

    def create_project(
        self,
        name: str,
        workspace_id: str = "",
        root_path: str = "",
        git_init: bool = False,
        auto_run_tests: bool = False,
    ) -> dict:
        """创建项目：未指定 root_path 时使用 projects/{slug}/"""
        base_slug = sanitize_slug(name)
        slug = self._unique_slug(base_slug)
        now = time.strftime("%Y-%m-%d %H:%M:%S")

        if root_path:
            project_dir = normalize_root_path(root_path)
            source = "external"
            project_dir.mkdir(parents=True, exist_ok=True)
        else:
            project_dir = self.root / slug
            source = "platform"
            project_dir.mkdir(parents=True, exist_ok=True)

        self._init_project_structure(project_dir)

        meta = self._build_project_meta(
            name, slug, project_dir, source, workspace_id, git_init, auto_run_tests,
        )
        pj_path = project_dir / "project.json"
        if pj_path.exists():
            try:
                existing = json.loads(pj_path.read_text(encoding="utf-8"))
                meta["id"] = existing.get("id") or meta["id"]
                meta["created_at"] = existing.get("created_at") or now
            except (json.JSONDecodeError, OSError):
                pass
        pj_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

        pipeline = dict(DEFAULT_PIPELINE)
        pipeline["updated_at"] = now
        self._write_pipeline_at(project_dir, pipeline)

        self._write_default_constraints(project_dir)

        if git_init:
            self._maybe_git_init(project_dir)

        self._register(slug, project_dir, source, meta["name"])

        log.info(f"项目已创建: {slug} -> {project_dir} (source={source})")
        return {
            "slug": slug,
            "name": meta["name"],
            "path": str(project_dir.resolve()),
            "root_path": str(project_dir.resolve()),
            "source": source,
            "id": meta["id"],
            "created_at": meta["created_at"],
            "git_init": bool(git_init),
        }

    def bind_project(
        self,
        name: str,
        root_path: str,
        workspace_id: str = "",
    ) -> dict:
        """绑定已有本地文件夹为项目（缺失结构则初始化）"""
        project_dir = normalize_root_path(root_path)
        if not project_dir.exists():
            raise FileNotFoundError(f"目录不存在: {project_dir}")
        if not project_dir.is_dir():
            raise ValueError(f"路径不是目录: {project_dir}")

        pj_path = project_dir / "project.json"
        now = time.strftime("%Y-%m-%d %H:%M:%S")

        if pj_path.exists():
            meta = json.loads(pj_path.read_text(encoding="utf-8"))
            slug = meta.get("slug") or sanitize_slug(name)
            meta["name"] = name.strip() or meta.get("name") or slug
            meta["root_path"] = str(project_dir.resolve())
            meta.setdefault("source", "external")
            if workspace_id:
                meta["workspace_id"] = workspace_id
        else:
            slug = self._unique_slug(sanitize_slug(name))
            meta = self._build_project_meta(name, slug, project_dir, "external", workspace_id)
            pj_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

        self._init_project_structure(project_dir)
        self._write_default_constraints(project_dir)

        if not (project_dir / ".meta" / "pipeline.json").exists():
            pipeline = dict(DEFAULT_PIPELINE)
            pipeline["updated_at"] = now
            self._write_pipeline_at(project_dir, pipeline)

        meta["root_path"] = str(project_dir.resolve())
        meta["source"] = meta.get("source") or "external"
        pj_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

        self._register(slug, project_dir, meta.get("source", "external"), meta["name"])

        log.info(f"项目已绑定: {slug} -> {project_dir}")
        return {
            "slug": slug,
            "name": meta["name"],
            "path": str(project_dir.resolve()),
            "root_path": str(project_dir.resolve()),
            "source": meta.get("source", "external"),
            "id": meta.get("id", ""),
            "bound": True,
        }

    def list_projects(self) -> List[dict]:
        self._prune_stale_registry()
        self._migrate_legacy_projects()
        projects = []
        seen = set()
        for slug, entry in sorted(self._registry.items()):
            root = Path(entry.get("root_path", ""))
            pj = root / "project.json"
            if not root.is_dir() or not pj.exists():
                continue
            try:
                meta = json.loads(pj.read_text(encoding="utf-8"))
                meta.setdefault("slug", slug)
                meta.setdefault("root_path", str(root.resolve()))
                meta.setdefault("source", entry.get("source", "platform"))
                meta["path"] = str(root.resolve())
                projects.append(meta)
                seen.add(slug)
            except (json.JSONDecodeError, OSError) as e:
                log.warning(f"跳过无效项目 {slug}: {e}")
        return projects

    def get_project_path(self, slug: str) -> Path:
        """解析 slug → 项目根路径（registry 或 legacy），拒绝逃逸"""
        if not slug or ".." in slug or "/" in slug or "\\" in slug:
            raise ValueError("无效的项目 slug")

        if slug in self._registry:
            project_dir = Path(self._registry[slug]["root_path"]).resolve()
            if not project_dir.is_dir():
                raise FileNotFoundError(f"项目目录不存在: {slug}")
            return project_dir

        # legacy: projects/{slug}
        project_dir = (self.root / slug).resolve()
        root_resolved = self.root.resolve()
        if str(project_dir).startswith(str(root_resolved)) and project_dir.is_dir():
            pj = project_dir / "project.json"
            if pj.exists():
                self._register(slug, project_dir, "platform", slug)
                return project_dir

        raise FileNotFoundError(f"项目不存在: {slug}")

    def get_project(self, slug: str) -> dict:
        project_dir = self.get_project_path(slug)
        meta = json.loads((project_dir / "project.json").read_text(encoding="utf-8"))
        meta.setdefault("slug", slug)
        meta.setdefault("root_path", str(project_dir.resolve()))
        meta.setdefault("source", self._registry.get(slug, {}).get("source", "platform"))
        meta["path"] = str(project_dir)
        meta["pipeline"] = self.get_pipeline(slug)
        meta["artifacts"] = self.list_artifacts(slug)
        return meta

    def delete_project(self, slug: str, force: bool = False, memory=None) -> bool:
        project_dir = self.get_project_path(slug)
        if not force:
            raise PermissionError("删除项目需要 force=true")

        if memory is not None:
            try:
                memory.purge_project(slug)
            except Exception as e:
                log.warning(f"purge 项目记忆失败 [{slug}]: {e}")

        shutil.rmtree(project_dir)
        self._unregister(slug)
        if slug in getattr(memory, "_project_clients", {}):
            memory._project_clients.pop(slug, None)
        log.info(f"项目已删除: {slug}")
        return True

    def _resolve_sandbox_path(self, slug: str, rel_path: str) -> Path:
        project_dir = self.get_project_path(slug)
        rel = (rel_path or "").replace("\\", "/").lstrip("/")
        if not rel:
            raise ValueError("路径不能为空")
        if ".." in rel.split("/"):
            raise ValueError("路径逃逸被拒绝")
        target = (project_dir / rel).resolve()
        if not str(target).startswith(str(project_dir.resolve())):
            raise ValueError("路径逃逸被拒绝")
        return target

    def read_file(self, slug: str, rel_path: str) -> dict:
        target = self._resolve_sandbox_path(slug, rel_path)
        if not target.is_file():
            raise FileNotFoundError(f"文件不存在: {rel_path}")
        return {
            "path": rel_path.replace("\\", "/"),
            "content": target.read_text(encoding="utf-8", errors="replace"),
            "size": target.stat().st_size,
        }

    def write_file(self, slug: str, rel_path: str, content: str) -> dict:
        target = self._resolve_sandbox_path(slug, rel_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        log.info(f"写入文件: {slug}/{rel_path} ({len(content)} chars)")
        return {"path": rel_path.replace("\\", "/"), "size": len(content.encode("utf-8"))}

    def list_tree(self, slug: str, max_depth: int = 3) -> List[dict]:
        """列出 docs/src/tests 目录树（浅层递归）"""
        project_dir = self.get_project_path(slug)
        roots = ["docs", "src", "tests"]
        items: List[dict] = []

        def walk(base: Path, rel_prefix: str, depth: int):
            if depth > max_depth:
                return
            try:
                entries = sorted(base.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
            except OSError:
                return
            for entry in entries:
                if entry.name.startswith("."):
                    continue
                rel = f"{rel_prefix}/{entry.name}" if rel_prefix else entry.name
                rel = rel.replace("\\", "/")
                if entry.is_dir():
                    items.append({"path": rel, "type": "dir", "name": entry.name})
                    walk(entry, rel, depth + 1)
                else:
                    items.append({
                        "path": rel,
                        "type": "file",
                        "name": entry.name,
                        "size": entry.stat().st_size,
                    })

        for root_name in roots:
            root_dir = project_dir / root_name
            if root_dir.is_dir():
                items.append({"path": root_name, "type": "dir", "name": root_name})
                walk(root_dir, root_name, 1)
        return items

    def run_pytest(self, slug: str) -> dict:
        """在项目 root_path 运行 pytest，结果写入 artifacts/testing/"""
        project_dir = self.get_project_path(slug)
        tests_dir = project_dir / "tests"
        if not tests_dir.is_dir():
            return {"skipped": True, "reason": "tests/ 目录不存在"}

        test_files = list(tests_dir.glob("test_*.py"))
        if not test_files:
            return {"skipped": True, "reason": "无 test_*.py 文件"}

        ts = time.strftime("%Y%m%d_%H%M%S")
        log_dir = project_dir / "artifacts" / "testing"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_file = log_dir / f"run_{ts}.log"

        try:
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", "tests/", "-q", "--tb=no"],
                cwd=str(project_dir),
                capture_output=True,
                text=True,
                timeout=300,
            )
            output = (proc.stdout or "") + (proc.stderr or "")
            log_file.write_text(output, encoding="utf-8")
            passed = proc.returncode == 0
            return {
                "skipped": False,
                "passed": passed,
                "returncode": proc.returncode,
                "log_path": str(log_file.relative_to(project_dir)).replace("\\", "/"),
                "output": output[-4000:],
            }
        except subprocess.TimeoutExpired:
            msg = "pytest 超时 (300s)"
            log_file.write_text(msg, encoding="utf-8")
            return {"skipped": False, "passed": False, "error": msg, "log_path": str(log_file.relative_to(project_dir)).replace("\\", "/")}
        except Exception as e:
            msg = f"pytest 执行异常: {e}"
            log_file.write_text(msg, encoding="utf-8")
            return {"skipped": False, "passed": False, "error": msg, "log_path": str(log_file.relative_to(project_dir)).replace("\\", "/")}

    def get_pipeline(self, slug: str) -> dict:
        project_dir = self.get_project_path(slug)
        pf = project_dir / ".meta" / "pipeline.json"
        if not pf.exists():
            return dict(DEFAULT_PIPELINE)
        try:
            return json.loads(pf.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return dict(DEFAULT_PIPELINE)

    def update_pipeline(self, slug: str, pipeline: dict) -> dict:
        project_dir = self.get_project_path(slug)
        existing = self.get_pipeline(slug)
        existing.update(pipeline)
        existing["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        self._write_pipeline_at(project_dir, existing)

        pj = project_dir / "project.json"
        if pj.exists() and existing.get("current_stage"):
            meta = json.loads(pj.read_text(encoding="utf-8"))
            meta["current_stage"] = existing["current_stage"]
            pj.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return existing

    def _write_pipeline(self, slug: str, pipeline: dict):
        try:
            project_dir = self.get_project_path(slug)
        except FileNotFoundError:
            project_dir = self.root / slug
            project_dir.mkdir(parents=True, exist_ok=True)
        self._write_pipeline_at(project_dir, pipeline)

    def _write_pipeline_at(self, project_dir: Path, pipeline: dict):
        pf = project_dir / ".meta" / "pipeline.json"
        pf.parent.mkdir(parents=True, exist_ok=True)
        pf.write_text(json.dumps(pipeline, ensure_ascii=False, indent=2), encoding="utf-8")

    def update_stage_status(
        self,
        slug: str,
        stage: str,
        status: str,
        progress: int = None,
    ):
        pipeline = self.get_pipeline(slug)
        stages = pipeline.setdefault("stages", {})
        stage_key = "deploy" if stage == "integration" else stage
        if stage_key not in stages:
            stages[stage_key] = {"status": "idle", "progress": 0}
        stages[stage_key]["status"] = status
        stages[stage_key]["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        if progress is not None:
            stages[stage_key]["progress"] = progress
        pipeline["current_stage"] = stage_key
        done = sum(1 for s in STAGE_KEYS if stages.get(s, {}).get("status") == "done")
        pipeline["progress"] = int(done / len(STAGE_KEYS) * 100)
        self.update_pipeline(slug, pipeline)

    def list_artifacts(self, slug: str, stage: str = "") -> List[dict]:
        project_dir = self.get_project_path(slug)
        artifacts_dir = project_dir / "artifacts"
        if not artifacts_dir.exists():
            return []
        items = []
        if stage:
            search_dirs = [artifacts_dir / stage] if (artifacts_dir / stage).is_dir() else []
        else:
            search_dirs = [d for d in artifacts_dir.iterdir() if d.is_dir()]
        for d in search_dirs:
            if not d.is_dir():
                continue
            stage_name = d.name
            for f in sorted(d.glob("*"), reverse=True):
                if not f.is_file():
                    continue
                items.append({
                    "stage": stage_name,
                    "filename": f.name,
                    "path": str(f.relative_to(project_dir)).replace("\\", "/"),
                    "modified": time.strftime(
                        "%Y-%m-%d %H:%M:%S",
                        time.localtime(f.stat().st_mtime),
                    ),
                    "size": f.stat().st_size,
                })
        return items

    def bind_workspace(self, slug: str, workspace_id: str):
        project_dir = self.get_project_path(slug)
        pj = project_dir / "project.json"
        meta = json.loads(pj.read_text(encoding="utf-8"))
        meta["workspace_id"] = workspace_id
        pj.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    def get_project_constraints(self, slug: str) -> dict:
        project_dir = self.get_project_path(slug)
        cf = project_dir / ".meta" / "constraints.json"
        if not cf.exists():
            return dict(DEFAULT_CONSTRAINTS)
        try:
            return json.loads(cf.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return dict(DEFAULT_CONSTRAINTS)

    def write_project_constraints(self, slug: str, constraints: dict) -> dict:
        project_dir = self.get_project_path(slug)
        cf = project_dir / ".meta" / "constraints.json"
        cf.parent.mkdir(parents=True, exist_ok=True)
        existing = self.get_project_constraints(slug)
        if isinstance(constraints, dict):
            for key in ("append", "overrides", "disabled_global", "description", "version"):
                if key in constraints:
                    existing[key] = constraints[key]
            if not any(k in constraints for k in ("append", "overrides", "disabled_global")):
                existing.update(constraints)
        cf.write_text(
            json.dumps(existing, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return existing

    def get_auto_run_tests(self, slug: str) -> bool:
        try:
            meta = self.get_project(slug)
            return bool(meta.get("auto_run_tests"))
        except (FileNotFoundError, ValueError):
            return False

    # ─── 断线恢复：运行中任务 + 最近完成结果 ─────────────
    def _meta_path(self, slug: str, filename: str) -> Path:
        return self.get_project_path(slug) / ".meta" / filename

    def save_running_task(self, slug: str, task: dict) -> None:
        """记录当前正在执行的任务（WebSocket 断线后前端可轮询/重连拉取）"""
        path = self._meta_path(slug, "running_task.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = dict(task)
        payload.setdefault("status", "running")
        payload.setdefault("updated_at", time.strftime("%Y-%m-%d %H:%M:%S"))
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def clear_running_task(self, slug: str) -> None:
        path = self._meta_path(slug, "running_task.json")
        if path.exists():
            path.unlink()

    def get_running_task(self, slug: str) -> Optional[dict]:
        path = self._meta_path(slug, "running_task.json")
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None

    def save_last_result(self, slug: str, result: dict) -> None:
        """持久化最近一次 agent/pipeline 完成结果，供断线重连后 REST 拉取"""
        path = self._meta_path(slug, "last_result.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = dict(result)
        payload["completed_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def get_last_result(self, slug: str) -> Optional[dict]:
        path = self._meta_path(slug, "last_result.json")
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None

    def get_last_run(self, slug: str) -> dict:
        """返回 running_task + last_result，供 GET /api/projects/{slug}/last-run"""
        return {
            "running_task": self.get_running_task(slug),
            "last_result": self.get_last_result(slug),
        }
