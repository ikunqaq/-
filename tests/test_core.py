"""核心引擎单元测试"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.knowledge.rag_store import SimpleChineseEmbeddings, RAGKnowledgeStore
from src.knowledge.conversation_memory import ConversationMemory
from src.core.orchestrator import Orchestrator, PipelineStage


def test_chinese_embeddings():
    emb = SimpleChineseEmbeddings()
    v1 = emb.embed_query("企业管理系统平台")
    v2 = emb.embed_query("企业管理系统平台")
    v3 = emb.embed_query("完全不同的文本内容")
    assert len(v1) == 128
    assert v1 == v2
    assert v1 != v3


def test_rag_chunking():
    store = RAGKnowledgeStore()
    long_text = "测试段落。" * 200
    chunks = store.add_document(long_text, {"source": "unit-test"})
    assert chunks >= 2


def test_memory_add_and_display(tmp_path):
    mem = ConversationMemory(persist_dir=str(tmp_path / "mem_test"))
    tid = mem.add(
        agent_name="requirements",
        input_text="测试输入",
        output="测试输出内容",
        status="done",
        duration_ms=100,
        task_id="TASK-TEST001",
        project_name="测试项目",
        stage="requirements",
    )
    assert tid == "TASK-TEST001"
    records = mem.get_all_for_display(5)
    assert any(r["task_id"] == "TASK-TEST001" for r in records)
    match = next(r for r in records if r["task_id"] == "TASK-TEST001")
    assert match["projectName"] == "测试项目"
    assert match["stage"] == "requirements"


def test_orchestrator_knowledge_injection():
    orch = Orchestrator()
    orch.inject_knowledge("test_key", "test content")
    ctx = orch.get_knowledge_context()
    assert ctx["test_key"] == "test content"


def test_pipeline_stage_order():
    assert PipelineStage.REQUIREMENTS.value == "requirements"
    assert PipelineStage.DEPLOY.value == "deploy"


def test_history_display_truncation_and_project_filter():
    from src.knowledge.conversation_memory import ConversationMemory

    mem = ConversationMemory(persist_dir=None)
    big = "X" * 12000
    mem.add(
        agent_name="requirements",
        input_text="大输出",
        output=big,
        status="done",
        duration_ms=1,
        task_id="TASK-BIG",
        project_slug="proj-a",
    )
    mem.add(
        agent_name="design",
        input_text="其他项目",
        output="small",
        status="done",
        duration_ms=1,
        task_id="TASK-OTHER",
        project_slug="proj-b",
    )
    rows = mem.get_all_for_display(10, project_slug="proj-a", max_output_chars=8000)
    assert len(rows) == 1
    assert rows[0]["task_id"] == "TASK-BIG"
    assert len(rows[0]["content"]) < len(big)
    assert "截断" in rows[0]["content"]


def test_history_display_agent_output_only():
    """历史数据源仅含智能体执行产出，不含落盘文件条目字段。"""
    from src.knowledge.conversation_memory import ConversationMemory

    mem = ConversationMemory(persist_dir=None)
    mem.add(
        agent_name="requirements",
        input_text="需求分析",
        output="## 需求规格\n功能列表",
        status="done",
        duration_ms=10,
        task_id="TASK-REQ",
        project_slug="demo-slug",
        stage="requirements",
    )
    rows = mem.get_all_for_display(10, project_slug="demo-slug")
    assert len(rows) == 1
    row = rows[0]
    assert row["stage"] == "requirements"
    assert "## 需求规格" in row["content"]
    assert "fromArtifact" not in row
    assert not str(row.get("id", "")).startswith("art-")
