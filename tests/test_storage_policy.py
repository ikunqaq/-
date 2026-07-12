"""存储治理 — retention、级联删除、API、history 轻量化"""
import json
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

from src.core.storage_policy import (
    get_policy,
    prune_artifacts,
    project_storage_breakdown,
    global_storage_summary,
    is_ephemeral_slug,
    rotate_run_log,
)
from src.knowledge.conversation_memory import ConversationMemory


@pytest.fixture
def tmp_projects(tmp_path, monkeypatch):
    from src.core import project_manager as pm_mod
    import server

    test_root = tmp_path / "projects"
    test_root.mkdir(parents=True, exist_ok=True)
    mem_dir = tmp_path / "memory_db"
    mem_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(pm_mod, "PROJECTS_ROOT", test_root)
    monkeypatch.setattr(server, "PROJECTS_ROOT", test_root)
    monkeypatch.setattr(server.project_manager, "root", test_root)
    monkeypatch.setattr(server, "MEMORY_DB_DIR", mem_dir)

    return test_root


@pytest.fixture
def client(tmp_projects):
    import server
    with TestClient(server.app) as c:
        yield c


def test_artifacts_retention_keeps_newest(tmp_path):
    project_dir = tmp_path / "proj"
    stage_dir = project_dir / "artifacts" / "coding"
    stage_dir.mkdir(parents=True)
    names = []
    for i in range(5):
        f = stage_dir / f"2024010{i}_12000{i}.md"
        f.write_text(f"snapshot {i}", encoding="utf-8")
        names.append(f)
        time.sleep(0.02)

    policy = {"artifacts_per_stage": 3, "testing_logs_keep": 5}
    result = prune_artifacts(project_dir, policy)

    remaining = sorted(stage_dir.glob("*.md"))
    assert len(remaining) == 3
    assert result["deleted_count"] == 2
    # 最旧的应被删除
    assert names[0] not in remaining
    assert names[1] not in remaining


def test_testing_log_retention(tmp_path):
    project_dir = tmp_path / "proj"
    log_dir = project_dir / "artifacts" / "testing"
    log_dir.mkdir(parents=True)
    for i in range(7):
        (log_dir / f"run_2024010{i}.log").write_text(f"log {i}", encoding="utf-8")
        time.sleep(0.01)

    result = prune_artifacts(project_dir, {"artifacts_per_stage": 3, "testing_logs_keep": 5})
    logs = list(log_dir.glob("run_*.log"))
    assert len(logs) == 5
    assert result["deleted_count"] == 2


def test_delete_project_cascades_memory(client, monkeypatch):
    import server

    resp = client.post("/api/projects", json={"name": "级联删除测试"})
    slug = resp.json()["slug"]

    mock_memory = MagicMock()
    mock_memory.purge_project.return_value = {"deleted": 2, "project_slug": slug}
    mock_memory._project_clients = {}
    monkeypatch.setattr(server, "memory", mock_memory)

    with patch.object(server.project_runner, "stop", return_value={"ok": True}):
        resp = client.delete(f"/api/projects/{slug}?force=true")

    assert resp.status_code == 200
    mock_memory.purge_project.assert_called_once_with(slug)


def test_storage_summary_api(client):
    resp = client.get("/api/storage/summary")
    assert resp.status_code == 200
    data = resp.json()
    assert "memory_db_bytes" in data
    assert "knowledge_db_bytes" in data
    assert "projects_bytes" in data
    assert "project_count" in data
    assert "policy" in data
    assert data["policy"]["artifacts_per_stage"] == 3


def test_project_storage_api(client, tmp_projects):
    resp = client.post("/api/projects", json={"name": "存储测试"})
    assert resp.status_code == 200
    slug = resp.json()["slug"]

    resp = client.get(f"/api/projects/{slug}/storage")
    assert resp.status_code == 200
    body = resp.json()
    assert body["slug"] == slug
    assert "breakdown" in body
    assert "total" in body["breakdown"]


def test_storage_prune_api(client, tmp_projects):
    resp = client.post("/api/projects", json={"name": "prune测试"})
    slug = resp.json()["slug"]
    project_dir = tmp_projects / slug
    stage_dir = project_dir / "artifacts" / "design"
    stage_dir.mkdir(parents=True)
    for i in range(4):
        (stage_dir / f"2024010{i}.md").write_text("x", encoding="utf-8")
        time.sleep(0.01)

    resp = client.post(f"/api/projects/{slug}/storage/prune")
    assert resp.status_code == 200
    assert resp.json()["deleted_count"] == 1
    assert len(list(stage_dir.glob("*.md"))) == 3


def _memory_fallback(mem_dir: Path) -> ConversationMemory:
    """测试用：强制 JSON 兜底模式"""
    mem = ConversationMemory(persist_dir=str(mem_dir))
    mem._collection = None
    mem._fallback_file = mem_dir / "fallback_history.json"
    mem._fallback = []
    return mem


def test_history_lightweight_format(tmp_path):
    mem = _memory_fallback(tmp_path / "mem")

    project_dir = tmp_path / "demo-proj"
    project_dir.mkdir()
    (project_dir / "project.json").write_text(
        json.dumps({"slug": "demo-proj", "name": "demo"}), encoding="utf-8",
    )
    artifact_rel = "artifacts/coding/20240101_120000.md"
    artifact_path = project_dir / artifact_rel
    artifact_path.parent.mkdir(parents=True)
    full_output = "X" * 5000
    artifact_path.write_text(f"# coding @ ts\n\n{full_output}", encoding="utf-8")

    with patch("src.knowledge.conversation_memory._resolve_project_dir", return_value=project_dir):
        task_id = mem.add(
            agent_name="coding",
            input_text="写代码",
            output=full_output,
            project_slug="demo-proj",
            artifact_path=artifact_rel,
        )

        history_file = project_dir / ".meta" / "history" / f"{task_id}.json"
        assert history_file.exists()
        record = json.loads(history_file.read_text(encoding="utf-8"))
        assert record.get("artifact_path") == artifact_rel
        assert "output" not in record or len(record.get("output", "")) < 3000
        assert len(record.get("output_preview", "")) <= 2000

        loaded = mem._load_output_from_artifact(record)
        assert loaded == full_output

        display = mem._record_to_display(record)
        assert display["content"] == full_output


def test_memory_delete_with_project_slug(tmp_path):
    mem = _memory_fallback(tmp_path / "mem")

    project_dir = tmp_path / "del-proj"
    project_dir.mkdir()
    (project_dir / "project.json").write_text("{}", encoding="utf-8")
    history_dir = project_dir / ".meta" / "history"
    history_dir.mkdir(parents=True)
    (history_dir / "abc123.json").write_text('{"task_id":"abc123"}', encoding="utf-8")

    mem._fallback.append({"task_id": "abc123", "project_slug": "del-proj", "output": "x"})
    mem._save_fallback()

    with patch("src.knowledge.conversation_memory._resolve_project_dir", return_value=project_dir):
        assert mem.delete("abc123", project_slug="del-proj") is True
        assert not (history_dir / "abc123.json").exists()
        assert all(i.get("task_id") != "abc123" for i in mem._fallback)


def test_run_log_rotation(tmp_path):
    log_path = tmp_path / "run.log"
    log_path.write_bytes(b"x" * (6 * 1024 * 1024))
    policy = {"run_log_max_bytes": 5 * 1024 * 1024, "run_log_keep_files": 3}
    assert rotate_run_log(log_path, policy) is True
    assert log_path.exists()
    assert (tmp_path / "run.log.1").exists()


def test_ephemeral_slug_detection():
    policy = get_policy()
    assert is_ephemeral_slug("stress-load-001", policy)
    assert is_ephemeral_slug("e2e-pipeline-123", policy)
    assert not is_ephemeral_slug("my-real-project", policy)


def test_global_storage_summary(tmp_path):
    (tmp_path / "memory_db").mkdir()
    (tmp_path / "knowledge_db").mkdir()
    projects = tmp_path / "projects"
    projects.mkdir()
    summary = global_storage_summary(projects, tmp_path / "memory_db", tmp_path / "knowledge_db", 0)
    assert "total_bytes" in summary
    assert summary["project_count"] == 0


def test_project_storage_breakdown(tmp_path):
    proj = tmp_path / "p"
    (proj / "docs").mkdir(parents=True)
    (proj / "docs" / "a.md").write_text("hello", encoding="utf-8")
    bd = project_storage_breakdown(proj)
    assert bd["docs"] > 0
    assert bd["total"] >= bd["docs"]
