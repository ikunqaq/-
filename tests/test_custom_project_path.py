"""自定义项目路径 — 外部 root_path、绑定、文件树、约束、pytest"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

import server
from src.core.project_manager import ProjectManager, normalize_root_path, is_valid_windows_path_hint


@pytest.fixture(scope="module")
def client():
    with TestClient(server.app) as c:
        yield c


@pytest.fixture
def isolated_pm(tmp_path, monkeypatch):
    test_root = tmp_path / "platform_projects"
    test_root.mkdir(parents=True, exist_ok=True)
    from src.core import project_manager as pm_mod

    monkeypatch.setattr(pm_mod, "PROJECTS_ROOT", test_root)
    pm = ProjectManager(root=test_root)
    monkeypatch.setattr(server, "project_manager", pm)
    pm_mod.set_default_project_manager(pm)
    return pm, test_root


def test_normalize_root_path_absolute(tmp_path):
    p = normalize_root_path(str(tmp_path / "my-proj"))
    assert p.is_absolute()
    assert p.name == "my-proj"


def test_normalize_root_path_rejects_relative():
    with pytest.raises(ValueError):
        normalize_root_path("relative/path")


def test_is_valid_windows_path_hint():
    assert is_valid_windows_path_hint(r"D:\work\app")
    assert is_valid_windows_path_hint("/home/user/app")
    assert not is_valid_windows_path_hint("relative")


def test_create_external_root_path(isolated_pm, tmp_path):
    pm, _ = isolated_pm
    external = tmp_path / "external-radar"
    info = pm.create_project("雷达系统", root_path=str(external))
    assert info["source"] == "external"
    assert Path(info["path"]).resolve() == external.resolve()
    assert (external / "project.json").exists()
    assert (external / "docs").is_dir()
    meta = pm.get_project(info["slug"])
    assert meta["root_path"] == str(external.resolve())


def test_create_platform_default_still_works(isolated_pm):
    pm, test_root = isolated_pm
    info = pm.create_project("平台项目")
    assert info["source"] == "platform"
    assert (test_root / info["slug"]).exists()


def test_bind_existing_folder(isolated_pm, tmp_path):
    pm, _ = isolated_pm
    folder = tmp_path / "existing-app"
    folder.mkdir()
    (folder / "README.md").write_text("# existing", encoding="utf-8")
    bound = pm.bind_project("已有项目", str(folder))
    assert bound["bound"] is True
    assert (folder / ".meta" / "pipeline.json").exists()
    assert (folder / "project.json").exists()
    slug = bound["slug"]
    assert pm.get_project_path(slug).resolve() == folder.resolve()


def test_sandbox_external_path(isolated_pm, tmp_path):
    pm, _ = isolated_pm
    external = tmp_path / "sandbox-ext"
    info = pm.create_project("沙箱外部", root_path=str(external))
    slug = info["slug"]
    pm.write_file(slug, "src/main.py", "x = 1\n")
    content = pm.read_file(slug, "src/main.py")["content"]
    assert "x = 1" in content
    with pytest.raises(ValueError):
        pm.read_file(slug, "../outside.txt")


def test_list_tree(isolated_pm, tmp_path):
    pm, _ = isolated_pm
    external = tmp_path / "tree-proj"
    info = pm.create_project("树测试", root_path=str(external))
    slug = info["slug"]
    pm.write_file(slug, "docs/readme.md", "# hi")
    pm.write_file(slug, "src/app.py", "pass")
    tree = pm.list_tree(slug)
    paths = {t["path"] for t in tree}
    assert "docs" in paths
    assert "docs/readme.md" in paths
    assert "src/app.py" in paths


def test_constraints_api(isolated_pm, client, tmp_path):
    pm, _ = isolated_pm
    external = tmp_path / "constraints-proj"
    info = pm.create_project("约束项目", root_path=str(external))
    slug = info["slug"]

    resp = client.get(f"/api/projects/{slug}/constraints")
    assert resp.status_code == 200
    assert "constraints" in resp.json()

    resp = client.put(
        f"/api/projects/{slug}/constraints",
        json={"append": {"rule_a": "禁止外网"}},
    )
    assert resp.status_code == 200
    updated = pm.get_project_constraints(slug)
    assert updated["append"]["rule_a"] == "禁止外网"


def test_api_create_with_root_path(isolated_pm, client, tmp_path):
    external = tmp_path / "api-custom"
    resp = client.post(
        "/api/projects",
        json={"name": "API自定义", "root_path": str(external), "git_init": False},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["source"] == "external"
    assert external.exists()
    assert (external / "project.json").exists()


def test_api_bind(isolated_pm, client, tmp_path):
    folder = tmp_path / "bind-me"
    folder.mkdir()
    resp = client.post(
        "/api/projects/bind",
        json={"name": "绑定测试", "root_path": str(folder)},
    )
    assert resp.status_code == 200
    assert resp.json()["bound"] is True


def test_api_bind_then_get_external(isolated_pm, client, tmp_path):
    """绑定外部目录后可通过 slug 获取项目详情（打开已有项目路径流程）"""
    folder = tmp_path / "open-by-path"
    folder.mkdir()
    (folder / "README.md").write_text("# demo", encoding="utf-8")
    bind_resp = client.post(
        "/api/projects/bind",
        json={"name": "外部打开", "root_path": str(folder)},
    )
    assert bind_resp.status_code == 200
    slug = bind_resp.json()["slug"]
    assert slug

    list_resp = client.get("/api/projects")
    assert list_resp.status_code == 200
    slugs = {p["slug"] for p in list_resp.json()["projects"]}
    assert slug in slugs

    detail_resp = client.get(f"/api/projects/{slug}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert Path(detail["root_path"]).resolve() == folder.resolve()
    assert "pipeline" in detail


def test_run_pytest_skipped_without_tests(isolated_pm, tmp_path):
    pm, _ = isolated_pm
    external = tmp_path / "no-tests"
    info = pm.create_project("无测试", root_path=str(external))
    result = pm.run_pytest(info["slug"])
    assert result["skipped"] is True


def test_run_pytest_with_tests(isolated_pm, tmp_path):
    pm, _ = isolated_pm
    external = tmp_path / "with-tests"
    info = pm.create_project("有测试", root_path=str(external))
    slug = info["slug"]
    pm.write_file(slug, "tests/test_sample.py", "def test_ok():\n    assert 1 + 1 == 2\n")
    result = pm.run_pytest(slug)
    assert result.get("skipped") is not True
    assert result.get("passed") is True
    log_path = external / "artifacts" / "testing"
    assert log_path.is_dir()
    assert any(log_path.glob("run_*.log"))
