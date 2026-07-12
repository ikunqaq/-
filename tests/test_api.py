"""API 与健康检查测试 — 不依赖 Claude CLI 运行"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

import server


@pytest.fixture(scope="module")
def client():
    with TestClient(server.app) as c:
        yield c


def test_server_import():
    assert server.orchestrator is not None
    assert len(server.orchestrator.agents) == 5


def test_health(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["version"] == "2.2.0"
    assert set(data["agents"]) == {
        "requirements", "design", "coding", "testing", "integration"
    }
    assert "rag" in data
    assert "memory" in data
    assert "plantuml" in data


def test_system_metrics(client):
    resp = client.get("/api/system/metrics")
    assert resp.status_code == 200
    data = resp.json()
    assert "timestamp" in data
    assert "errors" in data
    assert "cpu" in data
    assert "percent" in data["cpu"]
    assert "memory" in data
    assert "percent" in data["memory"]
    assert "total_bytes" in data["memory"]


def test_rag_stats(client):
    resp = client.get("/api/rag/stats")
    assert resp.status_code == 200
    assert "total_chunks" in resp.json()


def test_rag_search_empty_query(client):
    resp = client.post("/api/rag/search", json={"query": ""})
    assert resp.status_code == 400


def test_rag_index_and_search(client):
    resp = client.post(
        "/api/rag/index",
        json={"content": "ISO 29148 软件需求工程标准 需求规格说明", "metadata": {"source": "test"}},
    )
    assert resp.status_code == 200
    assert resp.json()["ok"] is True

    resp = client.post("/api/rag/search", json={"query": "需求规格", "top_k": 3})
    assert resp.status_code == 200
    results = resp.json()["results"]
    assert isinstance(results, list)


def test_plantuml_render_post(client):
    text = "@startuml\nAlice -> Bob: hello\n@enduml"
    resp = client.post("/api/plantuml/render", json={"text": text})
    assert resp.status_code == 200
    data = resp.json()
    if data.get("ok"):
        assert "<svg" in data["svg"]
    else:
        pytest.skip(f"PlantUML 不可用: {data.get('error')}")


def test_plantuml_render_empty(client):
    resp = client.post("/api/plantuml/render", json={"text": ""})
    assert resp.status_code == 400


def test_index_page(client):
    resp = client.get("/")
    assert resp.status_code == 200


def test_projects_api_create_list_get(client, tmp_path, monkeypatch):
    from src.core import project_manager as pm_mod

    test_root = tmp_path / "test_projects"
    monkeypatch.setattr(pm_mod, "PROJECTS_ROOT", test_root)
    monkeypatch.setattr(server.project_manager, "root", test_root)
    test_root.mkdir(parents=True, exist_ok=True)

    resp = client.post("/api/projects", json={"name": "API测试项目", "workspace_id": "ws-test"})
    assert resp.status_code == 200
    data = resp.json()
    assert "slug" in data
    assert "path" in data
    slug = data["slug"]

    resp = client.get("/api/projects")
    assert resp.status_code == 200
    projects = resp.json()["projects"]
    assert any(p["slug"] == slug for p in projects)

    resp = client.get(f"/api/projects/{slug}")
    assert resp.status_code == 200
    detail = resp.json()
    assert detail["name"] == "API测试项目"
    assert "pipeline" in detail


def test_projects_api_lists_existing_on_disk(client, tmp_path, monkeypatch):
    """projects/ 下已有 project.json 的目录应出现在列表中（无需先 POST 创建）"""
    import json
    from src.core import project_manager as pm_mod

    test_root = tmp_path / "disk_projects"
    monkeypatch.setattr(pm_mod, "PROJECTS_ROOT", test_root)
    monkeypatch.setattr(server.project_manager, "root", test_root)
    slug = "legacy-e2e-project"
    proj_dir = test_root / slug
    proj_dir.mkdir(parents=True)
    (proj_dir / "project.json").write_text(
        json.dumps({"name": "磁盘已有项目", "slug": slug}, ensure_ascii=False),
        encoding="utf-8",
    )
    server.project_manager._registry = {}
    server.project_manager._migrate_legacy_projects()

    resp = client.get("/api/projects")
    assert resp.status_code == 200
    slugs = [p["slug"] for p in resp.json()["projects"]]
    assert slug in slugs


def test_projects_api_file_sandbox(client, tmp_path, monkeypatch):
    from src.core import project_manager as pm_mod

    test_root = tmp_path / "test_projects2"
    monkeypatch.setattr(pm_mod, "PROJECTS_ROOT", test_root)
    monkeypatch.setattr(server.project_manager, "root", test_root)
    test_root.mkdir(parents=True, exist_ok=True)

    resp = client.post("/api/projects", json={"name": "文件测试"})
    slug = resp.json()["slug"]

    resp = client.put(
        f"/api/projects/{slug}/files",
        json={"path": "docs/design.md", "content": "# 设计\n\n架构"},
    )
    assert resp.status_code == 200

    resp = client.get(f"/api/projects/{slug}/files", params={"path": "docs/design.md"})
    assert resp.status_code == 200
    assert "架构" in resp.json()["content"]

    resp = client.get(f"/api/projects/{slug}/files", params={"path": "../project.json"})
    assert resp.status_code == 400


def test_projects_api_tree(client, tmp_path, monkeypatch):
    from src.core import project_manager as pm_mod

    test_root = tmp_path / "test_tree"
    monkeypatch.setattr(pm_mod, "PROJECTS_ROOT", test_root)
    monkeypatch.setattr(server.project_manager, "root", test_root)
    test_root.mkdir(parents=True, exist_ok=True)

    resp = client.post("/api/projects", json={"name": "树测试"})
    slug = resp.json()["slug"]
    project_dir = test_root / slug
    (project_dir / "src" / "main.py").write_text("print('ok')", encoding="utf-8")
    (project_dir / "docs" / "readme.md").write_text("# hi", encoding="utf-8")

    resp = client.get(f"/api/projects/{slug}/tree")
    assert resp.status_code == 200
    tree = resp.json()["tree"]
    paths = {item["path"] for item in tree}
    assert "src" in paths
    assert "src/main.py" in paths
    assert "docs/readme.md" in paths


def test_projects_api_delete_requires_force(client, tmp_path, monkeypatch):
    from src.core import project_manager as pm_mod

    test_root = tmp_path / "test_projects3"
    monkeypatch.setattr(pm_mod, "PROJECTS_ROOT", test_root)
    monkeypatch.setattr(server.project_manager, "root", test_root)
    test_root.mkdir(parents=True, exist_ok=True)

    resp = client.post("/api/projects", json={"name": "删除测试"})
    slug = resp.json()["slug"]

    resp = client.delete(f"/api/projects/{slug}")
    assert resp.status_code == 400

    resp = client.delete(f"/api/projects/{slug}", params={"force": True})
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


def test_projects_last_run_api(client, tmp_path, monkeypatch):
    from src.core import project_manager as pm_mod

    test_root = tmp_path / "test_last_run"
    monkeypatch.setattr(pm_mod, "PROJECTS_ROOT", test_root)
    monkeypatch.setattr(server.project_manager, "root", test_root)
    test_root.mkdir(parents=True, exist_ok=True)

    resp = client.post("/api/projects", json={"name": "LastRun测试"})
    slug = resp.json()["slug"]

    server.project_manager.save_running_task(slug, {"agent": "coding", "status": "running"})
    server.project_manager.save_last_result(slug, {
        "type": "agent_result",
        "agent": "coding",
        "status": "done",
        "output": "ok",
        "task_id": "TASK-API01",
    })
    server.project_manager.clear_running_task(slug)

    resp = client.get(f"/api/projects/{slug}/last-run")
    assert resp.status_code == 200
    data = resp.json()
    assert data["last_result"]["task_id"] == "TASK-API01"
    assert data["running_task"] is None


def test_health_includes_projects_root(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert "projects_root" in resp.json()


def test_ws_get_state_payload_size(client):
    """get_state 历史截断后应远小于 WebSocket 默认 1MB 帧限制"""
    import json
    from starlette.testclient import TestClient

    with client.websocket_connect("/ws") as ws:
        ws.receive_json()  # connected
        ws.send_json({"command": "get_state", "project_slug": "test-custom"})
        msg = ws.receive_json()
        assert msg["type"] == "state"
        payload = json.dumps(msg, ensure_ascii=False)
        assert len(payload.encode("utf-8")) < 900_000
