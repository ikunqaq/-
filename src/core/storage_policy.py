"""
存储治理策略 — artifacts retention、history 轻量化参数、ephemeral 清理、目录统计
默认策略可通过仓库根 storage_policy.json 覆盖。
"""
import json
import logging
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

log = logging.getLogger("storage_policy")

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
POLICY_FILE = REPO_ROOT / "storage_policy.json"

DEFAULT_POLICY: Dict[str, Any] = {
    "artifacts_per_stage": 3,
    "testing_logs_keep": 5,
    "history_preview_chars": 2000,
    "run_log_max_bytes": 5 * 1024 * 1024,
    "run_log_keep_files": 3,
    "ephemeral_prefixes": ["stress-", "e2e-"],
    "ephemeral_max_age_days": 7,
}

_STAGE_ARTIFACT_DIRS = ("requirements", "design", "coding", "testing", "deploy", "integration")


def get_policy() -> Dict[str, Any]:
    """合并默认策略与可选 JSON 覆盖"""
    policy = dict(DEFAULT_POLICY)
    if POLICY_FILE.exists():
        try:
            override = json.loads(POLICY_FILE.read_text(encoding="utf-8"))
            if isinstance(override, dict):
                policy.update(override)
        except (json.JSONDecodeError, OSError) as e:
            log.warning(f"读取 storage_policy.json 失败: {e}")
    return policy


def dir_size(path: Path) -> int:
    """递归计算目录字节大小"""
    if not path.exists():
        return 0
    if path.is_file():
        try:
            return path.stat().st_size
        except OSError:
            return 0
    total = 0
    try:
        for entry in path.rglob("*"):
            if entry.is_file():
                try:
                    total += entry.stat().st_size
                except OSError:
                    pass
    except OSError:
        pass
    return total


def format_bytes(size: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    v = float(max(0, size))
    i = 0
    while v >= 1024 and i < len(units) - 1:
        v /= 1024
        i += 1
    if i == 0:
        return f"{int(v)} {units[i]}"
    return f"{v:.1f} {units[i]}"


def _sorted_files(directory: Path, pattern: str) -> List[Path]:
    if not directory.is_dir():
        return []
    files = [f for f in directory.glob(pattern) if f.is_file()]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return files


def prune_artifacts(project_dir: Path, policy: Dict[str, Any] = None) -> Dict[str, Any]:
    """按阶段保留最近 N 份 artifacts 快照；testing/run_*.log 单独 retention"""
    policy = policy or get_policy()
    per_stage = int(policy.get("artifacts_per_stage", 3))
    logs_keep = int(policy.get("testing_logs_keep", 5))
    deleted: List[str] = []
    kept = 0

    artifacts_root = project_dir / "artifacts"
    if not artifacts_root.is_dir():
        return {"deleted": deleted, "kept": kept}

    for stage in _STAGE_ARTIFACT_DIRS:
        stage_dir = artifacts_root / stage
        if stage == "testing":
            logs = _sorted_files(stage_dir, "run_*.log")
            for f in logs[logs_keep:]:
                try:
                    rel = str(f.relative_to(project_dir)).replace("\\", "/")
                    f.unlink()
                    deleted.append(rel)
                except OSError as e:
                    log.warning(f"删除 testing log 失败 {f}: {e}")
            kept += min(len(logs), logs_keep)
            md_files = _sorted_files(stage_dir, "*.md")
            for f in md_files[per_stage:]:
                try:
                    rel = str(f.relative_to(project_dir)).replace("\\", "/")
                    f.unlink()
                    deleted.append(rel)
                except OSError as e:
                    log.warning(f"删除 artifact 失败 {f}: {e}")
            kept += min(len(md_files), per_stage)
        else:
            md_files = _sorted_files(stage_dir, "*.md")
            for f in md_files[per_stage:]:
                try:
                    rel = str(f.relative_to(project_dir)).replace("\\", "/")
                    f.unlink()
                    deleted.append(rel)
                except OSError as e:
                    log.warning(f"删除 artifact 失败 {f}: {e}")
            kept += min(len(md_files), per_stage)

    return {"deleted": deleted, "kept": kept, "deleted_count": len(deleted)}


def rotate_run_log(log_path: Path, policy: Dict[str, Any] = None) -> bool:
    """run.log 超限时轮转，保留 N 个历史文件 (.meta/run.log.1 …)"""
    policy = policy or get_policy()
    max_bytes = int(policy.get("run_log_max_bytes", 5 * 1024 * 1024))
    keep_files = max(1, int(policy.get("run_log_keep_files", 3)))

    if not log_path.exists():
        return False
    try:
        if log_path.stat().st_size < max_bytes:
            return False
    except OSError:
        return False

    parent = log_path.parent
    oldest = parent / f"run.log.{keep_files}"
    if oldest.exists():
        try:
            oldest.unlink()
        except OSError:
            pass

    for i in range(keep_files - 1, 0, -1):
        src = parent / f"run.log.{i}"
        dst = parent / f"run.log.{i + 1}"
        if src.exists():
            try:
                if dst.exists():
                    dst.unlink()
                src.rename(dst)
            except OSError as e:
                log.warning(f"run.log 轮转失败 {src}→{dst}: {e}")

    dst1 = parent / "run.log.1"
    try:
        if dst1.exists():
            dst1.unlink()
        log_path.rename(dst1)
        log_path.write_text(
            f"--- rotated {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n",
            encoding="utf-8",
        )
    except OSError as e:
        log.warning(f"run.log 轮转失败: {e}")
        return False

    log.info(f"run.log 已轮转: {log_path}")
    return True


def project_storage_breakdown(project_dir: Path) -> Dict[str, Any]:
    """单项目分项占用"""
    parts = {
        "docs": project_dir / "docs",
        "src": project_dir / "src",
        "artifacts": project_dir / "artifacts",
        "history": project_dir / ".meta" / "history",
        "chroma": project_dir / ".meta" / "chroma",
        "knowledge": project_dir / "knowledge",
    }
    breakdown = {k: dir_size(v) for k, v in parts.items()}
    breakdown["total"] = sum(breakdown.values())
    breakdown["formatted"] = {k: format_bytes(v) for k, v in breakdown.items()}
    return breakdown


def global_storage_summary(
    projects_root: Path,
    memory_db: Path,
    knowledge_db: Path,
    project_count: int,
) -> Dict[str, Any]:
    """全局存储摘要"""
    projects_size = dir_size(projects_root) if projects_root.is_dir() else 0
    return {
        "memory_db_bytes": dir_size(memory_db),
        "knowledge_db_bytes": dir_size(knowledge_db),
        "projects_bytes": projects_size,
        "project_count": project_count,
        "total_bytes": (
            dir_size(memory_db) + dir_size(knowledge_db) + projects_size
        ),
        "formatted": {
            "memory_db": format_bytes(dir_size(memory_db)),
            "knowledge_db": format_bytes(dir_size(knowledge_db)),
            "projects": format_bytes(projects_size),
            "total": format_bytes(
                dir_size(memory_db) + dir_size(knowledge_db) + projects_size
            ),
        },
        "policy": get_policy(),
    }


def is_ephemeral_slug(slug: str, policy: Dict[str, Any] = None) -> bool:
    policy = policy or get_policy()
    prefixes = policy.get("ephemeral_prefixes") or []
    return any(slug.startswith(p) for p in prefixes)


def parse_project_age_days(project_dir: Path) -> Optional[float]:
    """从 project.json created_at 或目录 mtime 估算项目年龄（天）"""
    pj = project_dir / "project.json"
    if pj.exists():
        try:
            meta = json.loads(pj.read_text(encoding="utf-8"))
            created = meta.get("created_at") or meta.get("registered_at")
            if created:
                for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
                    try:
                        ts = time.mktime(time.strptime(str(created)[:19], fmt))
                        return (time.time() - ts) / 86400
                    except ValueError:
                        continue
        except (json.JSONDecodeError, OSError):
            pass
    try:
        mtime = project_dir.stat().st_mtime
        return (time.time() - mtime) / 86400
    except OSError:
        return None


def list_ephemeral_projects(
    projects_root: Path,
    registry: Dict[str, dict],
    policy: Dict[str, Any] = None,
) -> List[Dict[str, Any]]:
    """列出可清理的 ephemeral 测试项目"""
    policy = policy or get_policy()
    max_age = float(policy.get("ephemeral_max_age_days", 7))
    candidates: List[Dict[str, Any]] = []
    seen = set()

    def check_slug(slug: str, project_dir: Path):
        if slug in seen or not project_dir.is_dir():
            return
        seen.add(slug)
        if not is_ephemeral_slug(slug, policy):
            return
        age = parse_project_age_days(project_dir)
        if age is not None and age >= max_age:
            candidates.append({
                "slug": slug,
                "path": str(project_dir),
                "age_days": round(age, 1),
            })

    for slug, info in (registry or {}).items():
        root_path = info.get("root_path")
        if root_path:
            check_slug(slug, Path(root_path))

    if projects_root.is_dir():
        for d in projects_root.iterdir():
            if d.is_dir() and (d / "project.json").exists():
                check_slug(d.name, d)

    return candidates


def cleanup_project_storage(
    project_dir: Path,
    artifacts: bool = False,
    history: bool = False,
    purge_memory: bool = False,
    memory_purge_fn=None,
    slug: str = "",
) -> Dict[str, Any]:
    """可选清理：artifacts prune / history 目录 / memory（由调用方注入）"""
    result: Dict[str, Any] = {"artifacts": None, "history": None, "memory": None}
    if artifacts:
        result["artifacts"] = prune_artifacts(project_dir)
    if history:
        history_dir = project_dir / ".meta" / "history"
        removed = 0
        if history_dir.is_dir():
            for f in history_dir.glob("*.json"):
                try:
                    f.unlink()
                    removed += 1
                except OSError:
                    pass
        conv = project_dir / ".meta" / "conversations.json"
        if conv.exists():
            try:
                conv.unlink()
            except OSError:
                pass
        result["history"] = {"removed_files": removed}
    if purge_memory and memory_purge_fn and slug:
        result["memory"] = memory_purge_fn(slug)
    return result
