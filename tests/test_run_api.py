"""生成系统 run/stop/status API 测试（mock 子进程）"""
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

import server
from src.core.artifact_writer import ArtifactWriter, extract_code_blocks
from src.core.project_manager import ProjectManager
from src.core.project_runner import ProjectRunner, repair_source_filenames


@pytest.fixture
def pm(tmp_path):
    return ProjectManager(root=tmp_path / "projects")


@pytest.fixture(scope="module")
def client():
    with TestClient(server.app) as c:
        yield c


def test_extract_code_blocks_python_main_filename():
    output = """```python main.py
def main():
    pass
```

```python src/app.py
from fastapi import FastAPI
app = FastAPI()
```
"""
    blocks = extract_code_blocks(output)
    paths = [b[0] for b in blocks]
    assert "src/main.py" in paths
    assert "src/app.py" in paths


def test_repair_source_filenames(pm, tmp_path):
    slug = "repair-test"
    info = pm.create_project("修复测试", root_path=str(tmp_path / slug))
    slug = info["slug"]
    src = pm.get_project_path(slug) / "src"
    src.mkdir(parents=True, exist_ok=True)
    (src / "module_1.py").write_text(
        "# 任务系统 — 主入口 (main.py)\ndef main():\n    return 0\n",
        encoding="utf-8",
    )
    repaired = repair_source_filenames(pm.get_project_path(slug))
    assert any("main.py" in r for r in repaired)
    assert (src / "main.py").is_file()


def test_finalize_runnable_project(pm, tmp_path):
    slug_info = pm.create_project("集成后处理", root_path=str(tmp_path / "finalize"))
    slug = slug_info["slug"]
    writer = ArtifactWriter(pm)
    src = pm.get_project_path(slug) / "src"
    src.mkdir(parents=True, exist_ok=True)
    (src / "main.py").write_text("def main():\n    return 0\n", encoding="utf-8")
    written = writer.finalize_runnable_project(slug)
    root = pm.get_project_path(slug)
    assert (root / "run.py").is_file()
    assert (root / "requirements.txt").is_file()
    assert (root / "run.bat").is_file()
    assert any("run.py" in w for w in written)


@patch("src.core.project_runner.subprocess.Popen")
def test_run_api_mock_subprocess(mock_popen, client, pm, tmp_path, monkeypatch):
    from src.core import project_manager as pm_mod
    test_root = tmp_path / "projects"
    monkeypatch.setattr(pm_mod, "PROJECTS_ROOT", test_root)
    monkeypatch.setattr(server.project_manager, "root", test_root)
    test_root.mkdir(parents=True, exist_ok=True)

    slug_info = pm.create_project("RunAPI-Mock-Test")
    slug = slug_info["slug"]
    writer = ArtifactWriter(pm)
    ui = '''from fastapi import FastAPI\napp = FastAPI()\n@app.get("/")\ndef root():\n    return {"ok": True}\n'''
    pm.write_file(slug, "src/app.py", ui)
    writer.finalize_runnable_project(slug)
    server.project_manager.update_stage_status(slug, "deploy", "done")

    proc = MagicMock()
    proc.pid = 12345
    proc.poll.return_value = None
    proc.stdout = MagicMock()
    proc.stdout.read.return_value = b""
    mock_popen.return_value = proc

    with patch.object(ProjectRunner, "_wait_for_http", return_value=True):
        resp = client.post(f"/api/projects/{slug}/run")
    assert resp.status_code == 200
    data = resp.json()
    assert data.get("ok") is True
    assert data.get("running") is True
    assert "url" in data

    status = client.get(f"/api/projects/{slug}/run-status")
    assert status.status_code == 200
    assert status.json().get("running") is True

    stop = client.post(f"/api/projects/{slug}/stop")
    assert stop.status_code == 200
    assert stop.json().get("stopped") is True


def test_run_api_no_project(client):
    resp = client.post("/api/projects/nonexistent-slug-xyz/run")
    assert resp.status_code == 404


def test_run_api_requires_deploy_done(client, pm, tmp_path, monkeypatch):
    from src.core import project_manager as pm_mod

    test_root = tmp_path / "projects"
    monkeypatch.setattr(pm_mod, "PROJECTS_ROOT", test_root)
    monkeypatch.setattr(server.project_manager, "root", test_root)
    test_root.mkdir(parents=True, exist_ok=True)

    slug_info = pm.create_project("DeployGate-Unique-Test")
    slug = slug_info["slug"]
    writer = ArtifactWriter(pm)
    pm.write_file(slug, "src/app.py", "def main():\n    return 0\n")
    writer.finalize_runnable_project(slug)
    server.project_manager.update_stage_status(slug, "coding", "done")

    resp = client.post(f"/api/projects/{slug}/run")
    assert resp.status_code == 400
    assert "部署交付" in resp.json().get("detail", "")

    server.project_manager.update_stage_status(slug, "deploy", "done")
    with patch("src.core.project_runner.subprocess.Popen") as mock_popen:
        proc = MagicMock()
        proc.pid = 99999
        proc.poll.return_value = None
        proc.stdout = MagicMock()
        proc.stdout.read.return_value = b""
        mock_popen.return_value = proc
        with patch.object(ProjectRunner, "_wait_for_http", return_value=True):
            ok = client.post(f"/api/projects/{slug}/run")
    assert ok.status_code == 200
    assert ok.json().get("ok") is True
