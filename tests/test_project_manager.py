"""ProjectManager 单元测试 — 创建、沙箱读写、slug sanitize"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.core.project_manager import ProjectManager, sanitize_slug, PROJECTS_ROOT
from src.core.artifact_writer import (
    extract_code_blocks, extract_plantuml_blocks, extract_markdown_sections,
    ArtifactWriter,
)
from src.core.platform_constraints import PlatformConstraints
from src.knowledge.conversation_memory import ConversationMemory
from src.knowledge.rag_store import RAGKnowledgeStore


@pytest.fixture
def pm(tmp_path):
    return ProjectManager(root=tmp_path / "projects")


def test_sanitize_slug_basic():
    assert sanitize_slug("Hello World") == "hello-world"
    assert sanitize_slug("  企业管理系统  ") != ""
    assert ".." not in sanitize_slug("../etc/passwd")
    assert sanitize_slug("") == "unnamed-project"


def test_sanitize_slug_special_chars():
    slug = sanitize_slug("项目@2024#测试!")
    assert "/" not in slug
    assert "\\" not in slug
    assert ".." not in slug


def test_create_project_structure(pm):
    info = pm.create_project("测试项目", workspace_id="ws-001")
    slug = info["slug"]
    project_dir = pm.get_project_path(slug)

    assert (project_dir / "project.json").exists()
    assert (project_dir / "docs").is_dir()
    assert (project_dir / "docs/diagrams").is_dir()
    assert (project_dir / "docs/modules").is_dir()
    assert (project_dir / "docs/architecture").is_dir()
    assert (project_dir / "docs/requirements").is_dir()
    assert (project_dir / "knowledge").is_dir()
    assert (project_dir / "src").is_dir()
    assert (project_dir / "tests").is_dir()
    assert (project_dir / "artifacts").is_dir()
    assert (project_dir / ".meta" / "pipeline.json").exists()
    assert (project_dir / ".meta" / "history").is_dir()
    assert (project_dir / ".meta" / "constraints.json").exists()

    meta = pm.get_project(slug)
    assert meta["name"] == "测试项目"
    assert meta["workspace_id"] == "ws-001"
    assert "paths" in meta
    assert meta["paths"]["knowledge"] == "knowledge"
    assert "global_constraints_applied" in meta
    assert "gjb_438b" in meta["global_constraints_applied"]
    assert "pipeline" in meta


def test_last_run_persistence(pm):
    info = pm.create_project("断线恢复测试")
    slug = info["slug"]
    pm.save_running_task(slug, {"agent": "coding", "client_id": "abc123", "status": "running"})
    assert pm.get_running_task(slug)["agent"] == "coding"

    result = {
        "type": "agent_result",
        "agent": "coding",
        "status": "done",
        "output": "完成输出",
        "task_id": "TASK-TEST01",
        "artifacts": {},
        "errors": [],
        "duration_ms": 1000,
    }
    pm.save_last_result(slug, result)
    pm.clear_running_task(slug)
    assert pm.get_running_task(slug) is None

    last = pm.get_last_result(slug)
    assert last["task_id"] == "TASK-TEST01"
    assert last["completed_at"]

    bundle = pm.get_last_run(slug)
    assert bundle["last_result"]["agent"] == "coding"
    assert bundle["running_task"] is None


def test_unique_slug_on_collision(pm):
    a = pm.create_project("同名项目")
    b = pm.create_project("同名项目")
    assert a["slug"] != b["slug"]


def test_list_projects(pm):
    pm.create_project("项目A")
    pm.create_project("项目B")
    projects = pm.list_projects()
    assert len(projects) == 2
    names = {p["name"] for p in projects}
    assert "项目A" in names
    assert "项目B" in names


def test_sandbox_read_write(pm):
    info = pm.create_project("沙箱测试")
    slug = info["slug"]

    pm.write_file(slug, "docs/requirements.md", "# 需求\n\n内容")
    data = pm.read_file(slug, "docs/requirements.md")
    assert "需求" in data["content"]

    pm.write_file(slug, "src/main.py", "print('hello')\n")
    py = pm.read_file(slug, "src/main.py")
    assert "hello" in py["content"]


def test_sandbox_rejects_path_traversal(pm):
    info = pm.create_project("安全测试")
    slug = info["slug"]

    with pytest.raises(ValueError):
        pm.read_file(slug, "../secret.txt")
    with pytest.raises(ValueError):
        pm.write_file(slug, "../../outside.txt", "hack")
    with pytest.raises(ValueError):
        pm.get_project_path("../")


def test_update_pipeline(pm):
    info = pm.create_project("流水线测试")
    slug = info["slug"]
    updated = pm.update_pipeline(slug, {
        "current_stage": "design",
        "progress": 40,
        "stages": {"requirements": {"status": "done", "progress": 100}},
    })
    assert updated["current_stage"] == "design"
    assert updated["progress"] == 40

    meta = pm.get_project(slug)
    assert meta["current_stage"] == "design"


def test_delete_project_requires_force(pm):
    info = pm.create_project("待删项目")
    slug = info["slug"]
    with pytest.raises(PermissionError):
        pm.delete_project(slug, force=False)
    pm.delete_project(slug, force=True)
    with pytest.raises(FileNotFoundError):
        pm.get_project_path(slug)


def test_extract_code_blocks():
    output = """## 代码

```python main.py
def main():
    pass
```

```javascript {app.js}
console.log(1);
```
"""
    blocks = extract_code_blocks(output)
    assert len(blocks) == 2
    paths = [b[0] for b in blocks]
    assert "src/main.py" in paths
    assert "static/app.js" in paths or "app.js" in paths


def test_artifact_writer_stage_persist(pm):
    info = pm.create_project("落盘测试")
    slug = info["slug"]
    writer = ArtifactWriter(pm)

    result = writer.write_stage_output(
        slug, "requirements", "# 需求文档\n\n功能列表", "done"
    )
    assert "docs/requirements.md" in result["written"]
    assert pm.read_file(slug, "docs/requirements.md")["content"].startswith("# 需求")

    code_out = """# 实现

```python
def add(a, b):
    return a + b
```
"""
    result2 = writer.write_stage_output(slug, "coding", code_out, "done")
    assert any("src/" in w for w in result2["written"])
    src_files = list((pm.get_project_path(slug) / "src").glob("*"))
    assert len(src_files) >= 1


def test_extract_plantuml_blocks():
    output = """## 架构

```plantuml {system-overview.puml}
@startuml
A -> B
@enduml
```

@startuml
C -> D
@enduml
"""
    blocks = extract_plantuml_blocks(output)
    assert len(blocks) >= 2
    names = [b[0] for b in blocks]
    assert "system-overview.puml" in names


def test_artifact_writer_design_plantuml_and_modules(pm):
    info = pm.create_project("设计落盘")
    slug = info["slug"]
    writer = ArtifactWriter(pm)

    design_out = """# 系统设计

## {auth-module.md} 认证模块
负责用户登录与鉴权。

## 数据层
数据库访问封装。

```plantuml {auth-flow.puml}
@startuml
User -> Auth : login
@enduml
```
"""
    result = writer.write_stage_output(slug, "design", design_out, "done")
    written = result["written"]

    assert "docs/design.md" in written
    assert "docs/diagrams/auth-flow.puml" in written
    assert "docs/architecture/README.md" in written
    assert any("docs/modules/" in w for w in written)

    puml = pm.read_file(slug, "docs/diagrams/auth-flow.puml")
    assert "@startuml" in puml["content"]
    assert "Auth" in puml["content"]

    index = pm.read_file(slug, "docs/architecture/README.md")
    assert "架构文档索引" in index["content"]
    assert "auth-flow.puml" in index["content"]


def test_artifact_writer_requirements_sections(pm):
    info = pm.create_project("需求拆分")
    slug = info["slug"]
    writer = ArtifactWriter(pm)

    req_out = """# 需求规格

## {functional.md} 功能需求
系统应支持登录。

## {nonfunctional.md} 非功能需求
响应时间小于 1 秒。
"""
    result = writer.write_stage_output(slug, "requirements", req_out, "done")
    assert "docs/requirements/functional.md" in result["written"]
    assert "docs/requirements/README.md" in result["written"]


def test_platform_constraints():
    pc = PlatformConstraints()
    constraints = pc.load_global_constraints()
    assert "gjb_438b" in constraints
    meta = pc.build_agent_metadata(project_slug="demo", stage="design")
    assert meta["project_slug"] == "demo"
    assert "global_constraints_applied" in meta
    assert meta["constraints_summary"]


def test_platform_constraints_project_override(pm, monkeypatch):
    from src.core import project_manager as pm_mod
    monkeypatch.setattr(pm_mod, "PROJECTS_ROOT", pm.root)
    pm_mod.set_default_project_manager(pm)

    info = pm.create_project("约束测试")
    slug = info["slug"]
    pc = PlatformConstraints()
    pm.write_project_constraints(slug, {
        "version": 1,
        "overrides": {"iso_29148": "项目定制需求工程标准"},
        "append": {"project_rule": "本项目禁止外网调用"},
        "disabled_global": [],
    })
    merged = pc.merge_project_knowledge(slug)
    assert merged.get("iso_29148") == "项目定制需求工程标准"
    assert "project_rule" in merged
    meta = pc.build_agent_metadata(
        project_slug=slug,
        project_path=str(pm.get_project_path(slug)),
        stage="requirements",
    )
    assert "project_constraints_applied" in meta
    assert "project_rule" in meta["project_constraints_applied"]


def test_conversation_memory_project_index(pm, tmp_path, monkeypatch):
    from src.knowledge import conversation_memory as cm
    monkeypatch.setattr(cm, "PROJECTS_ROOT", pm.root)

    mem = ConversationMemory(persist_dir=str(tmp_path / "mem_db"))
    info = pm.create_project("记忆测试")
    slug = info["slug"]

    mem.add(
        agent_name="requirements",
        input_text="分析需求",
        output="需求文档内容",
        project_slug=slug,
        project_name="记忆测试",
    )
    index = mem.get_project_index(slug)
    assert len(index) >= 1
    assert index[0]["agent_name"] == "requirements"

    history_files = mem.get_project_history_files(slug)
    assert len(history_files) >= 1
    assert history_files[0]["output"] == "需求文档内容"
    assert (pm.get_project_path(slug) / ".meta" / "history").is_dir()


def test_conversation_memory_search_priority(pm, tmp_path, monkeypatch):
    from src.knowledge import conversation_memory as cm
    monkeypatch.setattr(cm, "PROJECTS_ROOT", pm.root)

    mem = ConversationMemory(persist_dir=str(tmp_path / "mem_priority"))
    info_a = pm.create_project("项目A")
    info_b = pm.create_project("项目B")
    slug_a, slug_b = info_a["slug"], info_b["slug"]

    mem.add(
        agent_name="design",
        input_text="架构设计",
        output="项目A专属架构输出",
        project_slug=slug_a,
    )
    mem.add(
        agent_name="design",
        input_text="架构设计",
        output="项目B专属架构输出",
        project_slug=slug_b,
    )
    mem.add(
        agent_name="design",
        input_text="通用架构",
        output="全局通用架构参考",
        project_slug="",
    )

    hits = mem.search_priority("架构", top_k=3, project_slug=slug_a)
    assert len(hits) >= 1
    outputs = " ".join(h.get("output", "") for h in hits)
    assert "项目A" in outputs or slug_a in str(hits)


def test_rag_project_filter(tmp_path):
    rag = RAGKnowledgeStore(persist_dir=str(tmp_path / "rag_db"))
    rag.add_document("全局企业标准内容", {"scope": "global", "source": "global"})
    rag.add_document("项目A专属文档", {"project_slug": "proj-a", "scope": "project"})
    rag.add_document("项目B专属文档", {"project_slug": "proj-b", "scope": "project"})

    global_results = rag.search("企业标准", top_k=5)
    assert len(global_results) >= 1

    proj_results = rag.search("专属", top_k=5, project_slug="proj-a")
    for r in proj_results:
        meta = r.get("metadata") or {}
        ps = meta.get("project_slug", "")
        assert not ps or ps == "proj-a" or meta.get("scope") == "global"


def test_registry_path_follows_root(tmp_path):
    """monkeypatch root 时注册表应写入测试目录，而非生产 projects/.registry.json"""
    test_root = tmp_path / "isolated_projects"
    pm = ProjectManager(root=test_root)
    assert pm._registry_path == test_root / ".registry.json"
    pm.create_project("隔离测试")
    assert pm._registry_path.exists()
    data = json.loads(pm._registry_path.read_text(encoding="utf-8"))
    assert len(data.get("projects", {})) == 1


def test_prune_stale_registry_removes_pytest_and_missing(pm, tmp_path):
    pm._registry["ghost"] = {
        "root_path": "C:/Users/x/AppData/Local/Temp/pytest-of-x/pytest-0/p/ghost",
        "source": "platform",
        "name": "ghost",
    }
    pm._registry["missing"] = {
        "root_path": str(pm.root / "no-such-dir"),
        "source": "platform",
        "name": "missing",
    }
    ext_dir = tmp_path / "bind-ok"
    ext_dir.mkdir()
    (ext_dir / "project.json").write_text('{"name":"ext","slug":"ext"}', encoding="utf-8")
    pm._registry["external-bind"] = {
        "root_path": str(ext_dir.resolve()),
        "source": "external",
        "name": "ext",
    }
    n = pm._prune_stale_registry()
    assert n == 2
    assert "ghost" not in pm._registry
    assert "missing" not in pm._registry
    assert "external-bind" in pm._registry
