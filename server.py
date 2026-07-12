"""
企业软件开发AI辅助平台 — FastAPI 服务端
统一的 WebSocket 接口，连接前端 VS Code WebView 和后端调度引擎
"""
import asyncio, json, sys, logging, uuid, os, time, shutil
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, UploadFile, File, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager

from src.core import ClaudeClient, Orchestrator, OrchestratorEvent, ProjectManager, PROJECTS_ROOT
from src.core.project_manager import set_default_project_manager
from src.core.platform_constraints import platform_constraints
from src.core.project_runner import project_runner
from src.core.storage_policy import (
    get_policy,
    prune_artifacts,
    project_storage_breakdown,
    global_storage_summary,
    list_ephemeral_projects,
    cleanup_project_storage,
)
from src.agents import RequirementsAgent, DesignAgent, CodingAgent, TestingAgent, IntegrationAgent
from src.knowledge.rag_store import RAGKnowledgeStore
from src.knowledge.conversation_memory import ConversationMemory, agent_to_stage

PLATFORM_VERSION = "2.2.0"

# ─── 初始化知识库和记忆 ───────────────────────────────
rag_store = RAGKnowledgeStore()
memory = ConversationMemory()

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")
log = logging.getLogger("server")

# ─── 初始化核心引擎 ──────────────────────────────────
claude = ClaudeClient()
project_manager = ProjectManager()
set_default_project_manager(project_manager)
orchestrator = Orchestrator(
    claude, memory=memory, project_manager=project_manager,
    constraints=platform_constraints, rag_store=rag_store,
)

# 注册五大智能体
orchestrator.register_agent(RequirementsAgent())
orchestrator.register_agent(DesignAgent())
orchestrator.register_agent(CodingAgent())
orchestrator.register_agent(TestingAgent())
orchestrator.register_agent(IntegrationAgent())

# 注入平台全局约束（ISO 29148 / OWASP 等）
for key, content in platform_constraints.load_global_constraints().items():
    orchestrator.inject_knowledge(key, content)

# ─── WebSocket 管理 ──────────────────────────────────
HEARTBEAT_INTERVAL = 20  # 秒，应用层保活（长任务单向 flood 时维持连接）
STREAM_LOG_INTERVAL = 500  # 每 N 个流式块打一条 info，其余 debug

class WSManager:
    def __init__(self):
        self.clients: dict[str, WebSocket] = {}
        self._heartbeat_tasks: dict[str, asyncio.Task] = {}

    async def connect(self, ws: WebSocket, cid: str):
        await ws.accept()
        self.clients[cid] = ws
        self._heartbeat_tasks[cid] = asyncio.create_task(self._heartbeat_loop(cid))

    def disconnect(self, cid: str):
        self.clients.pop(cid, None)
        hb = self._heartbeat_tasks.pop(cid, None)
        if hb and not hb.done():
            hb.cancel()

    async def _heartbeat_loop(self, cid: str):
        """定期向客户端发送 heartbeat，避免长任务仅 server→client 时被中间层断开"""
        try:
            while cid in self.clients:
                await asyncio.sleep(HEARTBEAT_INTERVAL)
                if cid not in self.clients:
                    break
                await self.send(cid, {"type": "heartbeat", "ts": time.time()}, quiet=True)
        except asyncio.CancelledError:
            pass

    async def send(self, cid: str, data: dict, quiet: bool = False) -> bool:
        msg_type = data.get("type", "")
        if ws := self.clients.get(cid):
            try:
                await ws.send_json(data)
                return True
            except Exception as e:
                log.error(f"发送失败 [{cid}]: {e}")
                self.disconnect(cid)
                return False
        if not quiet:
            log.warning(f"客户端 [{cid}] 已断开，无法发送 {msg_type}")
        return False

    async def broadcast(self, data: dict):
        for cid in list(self.clients):
            await self.send(cid, data)

ws_mgr = WSManager()


def _persist_run_result(project_slug: str, payload: dict) -> None:
    if not project_slug:
        return
    try:
        project_manager.save_last_result(project_slug, payload)
        project_manager.clear_running_task(project_slug)
    except Exception as e:
        log.warning(f"持久化 last_result 失败 [{project_slug}]: {e}")


def _mark_running_task(
    project_slug: str, cid: str, agent_name: str, kind: str = "agent",
    project_name: str = "", stage: str = "",
) -> None:
    if not project_slug:
        return
    try:
        project_manager.save_running_task(project_slug, {
            "client_id": cid,
            "agent": agent_name,
            "project_slug": project_slug,
            "project_name": project_name,
            "stage": stage,
            "kind": kind,
            "status": "running",
            "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        })
    except Exception as e:
        log.warning(f"记录 running_task 失败 [{project_slug}]: {e}")


def _agent_result_dict(result, refine: bool = False) -> dict:
    msg = {
        "type": "agent_result",
        "agent": result.agent_name,
        "status": result.status.value,
        "output": result.output,
        "artifacts": result.artifacts,
        "errors": result.errors,
        "duration_ms": result.duration_ms,
        "task_id": result.task_id,
    }
    if refine:
        msg["refine"] = True
    return msg

# ─── 事件 → WebSocket 转发 ───────────────────────────
async def forward_event(event: OrchestratorEvent):
    await ws_mgr.broadcast({
        "type": "orchestrator_event",
        "event_type": event.type,
        "stage": event.stage,
        "agent": event.agent,
        "status": event.status,
        "data": event.data,
        "timestamp": event.timestamp,
    })

orchestrator.on_event(forward_event)

# ─── FastAPI ─────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info(f"🛡️ 企业软件开发AI辅助平台 v{PLATFORM_VERSION.rsplit('.', 1)[0]} 启动")
    log.info(f"  已注册智能体: {list(orchestrator.agents.keys())}")
    log.info(f"  已注入知识: {list(orchestrator.knowledge_registry.keys())}")
    yield
    log.info("👋 关闭")

app = FastAPI(title="企业软件开发AI辅助平台", version=PLATFORM_VERSION, lifespan=lifespan)

# ─── WebSocket API ───────────────────────────────────
@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    cid = str(uuid.uuid4())[:8]
    await ws_mgr.connect(ws, cid)
    try:
        # 发送初始状态
        await ws.send_json({
            "type": "connected",
            "client_id": cid,
            "agents": [
                {"name": a.name, "description": a.description, "status": a.status.value}
                for a in orchestrator.agents.values()
            ],
            "knowledge_keys": list(orchestrator.knowledge_registry.keys()),
        })

        while True:
            msg = await ws.receive_json()
            cmd = msg.get("command", "")

            if cmd == "run_agent":
                agent_name = msg.get("agent", "")
                input_text = msg.get("input", "")
                detail = msg.get("detail", "detailed")
                project_name = msg.get("project_name", "") or msg.get("projectName", "")
                project_slug = msg.get("project_slug", "") or msg.get("projectSlug", "")
                stage = msg.get("stage", "")
                auto_run_tests = msg.get("auto_run_tests", False)
                if project_name:
                    orchestrator.pipeline_state.project_name = project_name
                if project_slug:
                    orchestrator.set_project_context(project_slug=project_slug, project_name=project_name)
                orchestrator.pipeline_state.auto_run_tests = bool(auto_run_tests)
                if not input_text.strip():
                    await ws_mgr.send(cid, {
                        "type": "agent_result",
                        "agent": agent_name,
                        "status": "error",
                        "output": "任务描述不能为空",
                        "artifacts": {},
                        "errors": ["input 为空"],
                        "duration_ms": 0,
                    })
                    continue
                log.info(f"[WS:{cid}] 运行智能体: {agent_name} (detail={detail})")
                await ws_mgr.send(cid, {"type": "agent_started", "agent": agent_name})
                asyncio.create_task(_run_agent_and_send(
                    cid, agent_name, input_text, detail, project_name, stage, project_slug))

            elif cmd == "run_pipeline":
                project = msg.get("project", "未命名项目")
                project_slug = msg.get("project_slug", "") or msg.get("projectSlug", "")
                input_text = msg.get("input", "")
                orchestrator.pipeline_state.auto_run_tests = bool(msg.get("auto_run_tests", False))
                if not input_text.strip():
                    await ws_mgr.send(cid, {"type": "pipeline_error", "error": "项目需求不能为空"})
                    continue
                log.info(f"[WS:{cid}] 运行流水线: {project} (slug={project_slug})")
                asyncio.create_task(_run_pipeline_and_send(cid, project, input_text, project_slug))

            elif cmd == "refine_agent":
                agent_name = msg.get("agent", "")
                original_output = msg.get("original_output", "")
                feedback = msg.get("feedback", "")
                project_slug = msg.get("project_slug", "") or msg.get("projectSlug", "")
                log.info(f"[WS:{cid}] 微调智能体: {agent_name}, 反馈: {feedback[:60]}...")
                await ws_mgr.send(cid, {"type": "agent_started", "agent": f"{agent_name}_refine"})
                asyncio.create_task(_run_refine_and_send(
                    cid, agent_name, original_output, feedback, project_slug))

            elif cmd == "chat":
                content = msg.get("content", "")
                log.info(f"[WS:{cid}] 对话: {content[:60]}...")
                await ws_mgr.send(cid, {"type": "chat_typing"})
                asyncio.create_task(_run_chat_and_send(cid, content))

            elif cmd == "inject_knowledge":
                key = msg.get("key", "")
                content = msg.get("content", "")
                if key and content:
                    orchestrator.inject_knowledge(key, content)
                    await ws_mgr.send(cid, {"type": "knowledge_injected", "key": key})

            elif cmd == "save_history":
                agent = msg.get("agent", "")
                output = msg.get("output", "")
                project_name = msg.get("project_name", "") or msg.get("projectName", "")
                stage = msg.get("stage", "")
                if output:
                    save_slug = msg.get("project_slug", "") or msg.get("projectSlug", "")
                    orchestrator.memory.add(
                        agent_name=agent or "manual",
                        input_text="手动保存",
                        output=output,
                        status="done",
                        duration_ms=0,
                        task_id=f"SAVE-{uuid.uuid4().hex[:8].upper()}",
                        project_name=project_name,
                        project_slug=save_slug,
                        stage=stage or agent_to_stage(agent or "manual"),
                    )
                    log.info(f"[WS:{cid}] 手动保存历史: {agent} ({len(output)} chars)")
                    # 立即回复最新历史列表，前端无需额外 get_state
                    await ws_mgr.send(cid, {
                        "type": "history_saved",
                        "history": orchestrator.get_history(project_slug=save_slug),
                    })
                else:
                    await ws_mgr.send(cid, {
                        "type": "history_saved",
                        "error": "输出内容为空，保存失败",
                    })

            elif cmd == "sync_pipeline":
                project_slug = msg.get("project_slug", "") or msg.get("projectSlug", "")
                pipeline_data = msg.get("pipeline", {})
                if project_slug and pipeline_data:
                    try:
                        project_manager.update_pipeline(project_slug, pipeline_data)
                        await ws_mgr.send(cid, {"type": "pipeline_synced", "project_slug": project_slug})
                    except Exception as e:
                        await ws_mgr.send(cid, {"type": "pipeline_sync_error", "error": str(e)})

            elif cmd == "get_state":
                project_slug = msg.get("project_slug", "") or msg.get("projectSlug", "")
                state_payload = {
                    "type": "state",
                    "agents": {
                        name: {"status": a.status.value, "description": a.description}
                        for name, a in orchestrator.agents.items()
                    },
                    "pipeline": {
                        "project_name": orchestrator.pipeline_state.project_name,
                        "current_stage": orchestrator.pipeline_state.current_stage.value if orchestrator.pipeline_state.current_stage else None,
                    },
                    "knowledge_keys": list(orchestrator.knowledge_registry.keys()),
                    "history": orchestrator.get_history(project_slug=project_slug),
                }
                if project_slug:
                    try:
                        state_payload["last_run"] = project_manager.get_last_run(project_slug)
                    except (FileNotFoundError, ValueError):
                        pass
                await ws_mgr.send(cid, state_payload)

            elif cmd == "ping":
                await ws_mgr.send(cid, {"type": "pong"})

            elif cmd == "cancel":
                log.info(f"[WS:{cid}] 取消执行")
                orchestrator.cancel()
                await ws_mgr.send(cid, {"type": "cancelled"})

            elif cmd == "delete_history":
                task_id = msg.get("task_id", "")
                del_slug = msg.get("project_slug", "") or msg.get("projectSlug", "")
                if orchestrator.delete_history(task_id, project_slug=del_slug):
                    await ws_mgr.send(cid, {"type": "history_deleted", "task_id": task_id})
                    # 推送更新后的历史
                    await ws_mgr.send(cid, {"type": "state", "agents": {
                        name: {"status": a.status.value, "description": a.description}
                        for name, a in orchestrator.agents.items()
                    }, "knowledge_keys": list(orchestrator.knowledge_registry.keys()),
                       "history": orchestrator.get_history(project_slug=del_slug)})

            else:
                log.warning(f"[WS:{cid}] 未知命令: {cmd}")
                await ws_mgr.send(cid, {"type": "error", "message": f"未知命令: {cmd or '(空)'}"})

    except WebSocketDisconnect:
        ws_mgr.disconnect(cid)
    except Exception as e:
        log.error(f"[WS:{cid}] 错误: {e}")
        ws_mgr.disconnect(cid)

async def _run_agent_and_send(cid: str, agent_name: str, input_text: str, detail: str = "detailed",
                              project_name: str = "", stage: str = "", project_slug: str = ""):
    """后台流式执行智能体并推送结果；断线时继续执行并持久化 last_result"""
    _mark_running_task(project_slug, cid, agent_name, kind="agent",
                       project_name=project_name, stage=stage)
    chunk_idx = [0]  # 用列表以便闭包内修改
    def on_chunk(text: str):
        idx = chunk_idx[0]
        chunk_idx[0] += 1
        if idx == 0 or idx % STREAM_LOG_INTERVAL == 0:
            log.info(f"[STREAM:{cid}] #{idx} {len(text)}chars (累计 {idx + 1} 块)")
        else:
            log.debug(f"[STREAM:{cid}] #{idx} {len(text)}chars")
        asyncio.ensure_future(
            ws_mgr.send(cid, {"type": "agent_stream", "agent": agent_name, "chunk": text}, quiet=True)
        )
    try:
        result = await orchestrator.run_single_agent_stream(
            agent_name, input_text,
            on_chunk=on_chunk,
            metadata={"detail": detail},
            project_name=project_name,
            stage=stage,
            project_slug=project_slug,
        )
        log.info(f"[{cid}] {agent_name} 完成 (共 {chunk_idx[0]} 个流式块): {result.status.value}, {result.duration_ms}ms")
        payload = _agent_result_dict(result)
        payload["project_slug"] = project_slug
        _persist_run_result(project_slug, payload)
        sent = await ws_mgr.send(cid, payload)
        if not sent:
            log.info(f"[{cid}] 客户端已断开，{agent_name} 结果已写入 last_result (slug={project_slug or '—'})")
    except Exception as e:
        log.error(f"[{cid}] 智能体异常: {e}")
        payload = {
            "type": "agent_result",
            "agent": agent_name,
            "status": "error",
            "output": f"执行异常: {e}",
            "artifacts": {},
            "errors": [str(e)],
            "duration_ms": 0,
            "task_id": "",
            "project_slug": project_slug,
        }
        _persist_run_result(project_slug, payload)
        await ws_mgr.send(cid, payload)

async def _run_refine_and_send(cid: str, agent_name: str, original_output: str, feedback: str,
                               project_slug: str = ""):
    """后台执行微调并推送结果"""
    slug = project_slug or orchestrator.pipeline_state.project_slug
    _mark_running_task(slug, cid, agent_name, kind="refine")
    try:
        result = await orchestrator.refine_agent(agent_name, original_output, feedback)
        log.info(f"[{cid}] refine {agent_name} 完成: {result.status.value}, {result.duration_ms}ms")
        payload = _agent_result_dict(result, refine=True)
        payload["project_slug"] = slug
        _persist_run_result(slug, payload)
        sent = await ws_mgr.send(cid, payload)
        if not sent:
            log.info(f"[{cid}] 客户端已断开，微调结果已写入 last_result (slug={slug or '—'})")
    except Exception as e:
        log.error(f"[{cid}] 微调异常: {e}")
        payload = {
            "type": "agent_result",
            "agent": agent_name,
            "status": "error",
            "output": f"微调异常: {e}",
            "artifacts": {},
            "errors": [str(e)],
            "duration_ms": 0,
            "refine": True,
            "task_id": "",
            "project_slug": slug,
        }
        _persist_run_result(slug, payload)
        await ws_mgr.send(cid, payload)

async def _run_chat_and_send(cid: str, content: str):
    """后台执行对话并推送结果"""
    try:
        reply = await claude.invoke(content)
        await ws_mgr.send(cid, {"type": "chat_reply", "content": reply})
    except Exception as e:
        await ws_mgr.send(cid, {"type": "chat_reply", "content": f"对话异常: {e}"})

async def _run_pipeline_and_send(cid: str, project: str, input_text: str, project_slug: str = ""):
    """后台执行全流程流水线并推送结果"""
    _mark_running_task(project_slug, cid, "pipeline", kind="pipeline", project_name=project)
    try:
        await ws_mgr.send(cid, {"type": "pipeline_started", "project": project, "project_slug": project_slug})
        results = await orchestrator.run_pipeline(project, input_text, project_slug=project_slug)
        result_items = [
            {
                "agent": r.agent_name,
                "status": r.status.value,
                "output": r.output,
                "duration_ms": r.duration_ms,
                "artifacts": r.artifacts,
                "errors": r.errors,
                "task_id": r.task_id,
            }
            for r in results if r is not None
        ]
        pipeline_payload = {
            "type": "pipeline_complete",
            "project": project,
            "project_slug": project_slug,
            "results": result_items,
        }
        _persist_run_result(project_slug, pipeline_payload)
        sent = await ws_mgr.send(cid, pipeline_payload)
        if not sent:
            log.info(f"[{cid}] 客户端已断开，流水线结果已写入 last_result (slug={project_slug or '—'})")
        await ws_mgr.send(cid, {
            "type": "state",
            "agents": {
                name: {"status": a.status.value, "description": a.description}
                for name, a in orchestrator.agents.items()
            },
            "knowledge_keys": list(orchestrator.knowledge_registry.keys()),
            "history": orchestrator.get_history(project_slug=project_slug),
        })
    except Exception as e:
        log.error(f"[{cid}] 流水线异常: {e}")
        _persist_run_result(project_slug, {
            "type": "pipeline_error",
            "project": project,
            "project_slug": project_slug,
            "error": str(e),
        })
        project_manager.clear_running_task(project_slug) if project_slug else None
        await ws_mgr.send(cid, {"type": "pipeline_error", "error": str(e)})

# ─── 知识文档存储 ──────────────────────────────────
KNOWLEDGE_DOCS_DIR = Path(__file__).parent / "knowledge_docs"
KNOWLEDGE_DOCS_DIR.mkdir(exist_ok=True)
KNOWLEDGE_INDEX_FILE = KNOWLEDGE_DOCS_DIR / "_index.json"

def _load_doc_index():
    if KNOWLEDGE_INDEX_FILE.exists():
        try:
            return json.loads(KNOWLEDGE_INDEX_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as e:
            log.warning(f"读取文档索引失败: {e}")
    return []

def _save_doc_index(data):
    KNOWLEDGE_INDEX_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB

@app.post("/api/knowledge/upload")
async def upload_knowledge_doc(
    file: UploadFile = File(...),
    project_slug: str = "",
):
    """上传知识文档（可选 project_slug → 仅索引到该项目）"""
    if not file.filename:
        raise HTTPException(400, "文件名不能为空")
    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"文件过大，上限 {MAX_UPLOAD_BYTES // (1024*1024)} MB")

    project_slug = (project_slug or "").strip()
    if project_slug and (".." in project_slug or "/" in project_slug):
        raise HTTPException(400, "无效的项目 slug")

    # 存储路径：全局 knowledge_docs/ 或 projects/{slug}/knowledge/
    if project_slug:
        try:
            project_dir = project_manager.get_project_path(project_slug)
            knowledge_dir = project_dir / "knowledge"
            knowledge_dir.mkdir(parents=True, exist_ok=True)
            safe_name = f"{uuid.uuid4().hex[:8]}_{file.filename}"
            file_path = knowledge_dir / safe_name
        except (FileNotFoundError, ValueError) as e:
            raise HTTPException(404, str(e))
    else:
        safe_name = f"{uuid.uuid4().hex[:8]}_{file.filename}"
        file_path = KNOWLEDGE_DOCS_DIR / safe_name

    file_path.write_bytes(content)
    # 更新索引
    index = _load_doc_index()
    doc_entry = {
        "id": safe_name,
        "original_name": file.filename,
        "size": len(content),
        "uploaded_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "path": str(file_path),
        "project_slug": project_slug,
        "scope": "project" if project_slug else "global",
    }
    index.append(doc_entry)
    _save_doc_index(index)
    # 自动索引到 RAG 知识库
    try:
        text_content = content.decode("utf-8", errors="replace")
        if len(text_content) > 50:
            meta = {
                "source": file.filename,
                "type": "upload",
                "scope": doc_entry["scope"],
            }
            if project_slug:
                meta["project_slug"] = project_slug
            meta["doc_id"] = safe_name
            rag_store.add_document(text_content, meta)
    except Exception:
        pass
    log.info(f"知识文档已上传: {file.filename} ({len(content)} bytes, slug={project_slug or 'global'})")
    return {"ok": True, "doc": doc_entry}

@app.get("/api/knowledge/docs")
async def list_knowledge_docs():
    """列出所有知识文档"""
    return _load_doc_index()

@app.delete("/api/knowledge/docs/{doc_id}")
async def delete_knowledge_doc(doc_id: str):
    """删除知识文档（同步清理 knowledge_db Chroma chunks）"""
    index = _load_doc_index()
    doc = next((d for d in index if d["id"] == doc_id), None)
    if doc:
        file_path = Path(doc["path"])
        if file_path.exists():
            file_path.unlink()
        rag_store.delete_by_doc_id(doc_id, doc.get("original_name", ""))
        index = [d for d in index if d["id"] != doc_id]
        _save_doc_index(index)
        return {"ok": True, "doc_id": doc_id}
    raise HTTPException(404, "文档不存在")

@app.get("/api/knowledge/docs/{doc_id}/content")
async def get_knowledge_doc_content(doc_id: str):
    """获取知识文档内容"""
    index = _load_doc_index()
    doc = next((d for d in index if d["id"] == doc_id), None)
    if not doc:
        raise HTTPException(404, "文档不存在")
    file_path = Path(doc["path"])
    if not file_path.exists():
        raise HTTPException(404, "文件不存在")
    content = file_path.read_text(encoding="utf-8", errors="replace")
    return {"id": doc_id, "content": content, "original_name": doc["original_name"]}

# ─── RAG 语义搜索 API ───────────────────────────────
@app.post("/api/rag/search")
async def rag_search(data: dict):
    """语义搜索知识库（可选 project_slug 项目级过滤）"""
    query = data.get("query", "")
    top_k = data.get("top_k", 5)
    project_slug = data.get("project_slug", "") or data.get("projectSlug", "")
    if not query:
        raise HTTPException(400, "查询不能为空")
    results = rag_store.search(query, top_k, project_slug=project_slug or None)
    return {"query": query, "results": results, "stats": rag_store.get_stats(), "project_slug": project_slug}

@app.post("/api/rag/index")
async def rag_index_document(data: dict):
    """将文本索引到 RAG 知识库"""
    content = data.get("content", "")
    metadata = data.get("metadata", {})
    if not content:
        raise HTTPException(400, "内容不能为空")
    chunks = rag_store.add_document(content, metadata)
    return {"ok": True, "chunks": chunks, "stats": rag_store.get_stats()}

@app.get("/api/rag/stats")
async def rag_stats():
    return rag_store.get_stats()

@app.post("/api/rag/clear")
async def rag_clear():
    rag_store.clear()
    return {"ok": True}

# ─── PlantUML 本地渲染（Java + plantuml.jar，离线零网络依赖）─────
import base64 as _b64
import subprocess as _sp


def _find_java() -> str:
    """优先使用内置 JRE，否则回退到系统 PATH 中的 java"""
    base = Path(__file__).parent / "jdk" / "bin"
    name = "java.exe" if os.name == "nt" else "java"
    bundled = base / name
    if bundled.exists():
        return str(bundled)
    if system_java := shutil.which("java"):
        return system_java
    return str(bundled)


_JAVA = _find_java()
_PLANTUML_JAR = str(Path(__file__).parent / "plantuml-1.2026.6.jar")
_CREATE_FLAGS = _sp.CREATE_NO_WINDOW if os.name == 'nt' else 0


def _run_plantuml_sync(text: str, timeout: int = 45) -> tuple:
    """同步执行一次 PlantUML Java 渲染 → (stdout, stderr, returncode)"""
    try:
        proc = _sp.run(
            [_JAVA, "-jar", _PLANTUML_JAR, "-tsvg", "-pipe", "-nometadata"],
            input=text, capture_output=True, text=True, encoding='utf-8',
            timeout=timeout,
            creationflags=_CREATE_FLAGS,
        )
        return proc.stdout, (proc.stderr or ''), proc.returncode
    except _sp.TimeoutExpired:
        return "", "渲染超时（>45s）", -1


# ── 元素声明前置：避免 "already defined" 错误 ──
_ELEM_TYPES = (
    'database|rectangle|component|node|package|cloud|actor|usecase|'
    'storage|queue|folder|frame|collections|agent|artifact|card|circle|'
    'file|interface|boundary|control|entity|participant'
)
_DECL_RE = __import__('re').compile(
    rf'^\s*(?:{_ELEM_TYPES})\s+.*\s+as\s+\w+',
    __import__('re').MULTILINE,
)
_ARROW_RE = __import__('re').compile(r'-->|<--|<->|<-->>|<<--|->|<-|<[\|]|[|]>|--|\.\.')


def _fix_plantuml_declarations(text: str) -> str:
    """将显式元素声明行移至 @startuml 之后，避免 PlantUML 的 'already defined' 错误。

    根因：PlantUML 遇到连线中的未声明 ID 时会自动推断类型（默认 component），
    之后再用显式类型声明同一 ID 就会报 "already defined (Assumed diagram type: …)"。
    解决：把所有显式声明行收集起来，统一插入到 @startuml（及 allowmixing/skinparam/title）之后。
    """
    lines = text.split('\n')
    decl_lines = []
    body_lines = []

    for line in lines:
        stripped = line.strip()
        # 跳过空行、注释、PlantUML 指令行
        if (not stripped or stripped.startswith("'") or stripped.startswith('@')
                or stripped.startswith('skinparam') or stripped.startswith('title')
                or stripped.startswith('allowmixing') or stripped.startswith('hide')
                or stripped.startswith('left to right') or stripped.startswith('top to bottom')):
            body_lines.append(line)
            continue
        # 包含箭头 → 不是声明行
        if _ARROW_RE.search(stripped):
            body_lines.append(line)
            continue
        # 匹配显式声明：element_type "name" as ID [styling]
        # ★ 跳过带 { 的块声明（entity/class/enum 等），它们的 body 必须紧随其后
        if _DECL_RE.match(stripped) and not stripped.rstrip().endswith('{'):
            decl_lines.append(line)
        else:
            body_lines.append(line)

    if not decl_lines:
        return text  # 无声明行，无需处理

    # 重新组装：header 之后、body 之前插入所有声明
    result = []
    header_done = False
    header_prefixes = ('@startuml', 'allowmixing', 'skinparam', 'title',
                       'hide', 'left to right', 'top to bottom')

    for line in body_lines:
        stripped = line.strip()
        # ★ 声明必须在第一个非 header 行之前插入，否则 PlantUML 先看到连线会误判图类型
        if not header_done and stripped and not any(stripped.startswith(p) for p in header_prefixes):
            result.extend(decl_lines)
            header_done = True
        result.append(line)

    if not header_done:
        result.extend(decl_lines)

    log.debug(f"PlantUML 声明前置: 移动了 {len(decl_lines)} 行声明")
    return '\n'.join(result)


# ── 孤立字段行修复：避免 "* fieldName : Type" 被误解析为活动图 ──
_ORPHAN_FIELD_RE = __import__('re').compile(
    r'^[\*\+\-#]\s+\w+\s*:\s*\w+',
    __import__('re').MULTILINE,
)


def _fix_orphan_fields(text: str) -> str:
    """注释掉 entity/class 块外部的字段定义行。

    根因：PlantUML 遇到行首 `*` 会将整张图当作 activity diagram 解析，
    导致 `entity`、`database` 等 ER 图语法全部报错。
    字段行（* fieldName : Type <<stereotype>>）只在 entity/class {...} 内有效。
    """
    lines = text.split('\n')
    result = []
    inside_block = 0  # { } 嵌套深度

    for line in lines:
        stripped = line.strip()
        inside_block += stripped.count('{') - stripped.count('}')

        if inside_block <= 0 and _ORPHAN_FIELD_RE.match(stripped):
            # 字段定义在块外部 → 注释掉，保留原文可见
            result.append("' [孤立字段→注释] " + line)
            log.debug(f"PlantUML 注释孤立字段行: {stripped[:60]}")
        else:
            result.append(line)

    return '\n'.join(result)


# ── skinparam 语法修复：关键字粘连中文 + | 拼接多语句 ──
_SKINPARAM_MALFORMED_RE = __import__('re').compile(
    r'^(skinparam|title|hide|allowmixing)\s*([一-鿿㐀-䶿豈-﫿])',
    __import__('re').MULTILINE,
)
_SKINPARAM_CONCAT_RE = __import__('re').compile(
    r'^(skinparam|title|hide|allowmixing)([^\s\|]+)\s*\|\s*(rectangle|component|node|package|database|cloud|actor|usecase|entity|participant|folder|frame|queue|storage|collections|agent|artifact|card|circle|file|interface|boundary|control)(.*)',
    __import__('re').MULTILINE,
)


def _fix_skinparam_syntax(text: str) -> str:
    """修复 skinparam 等指令行的常见 LLM 语法错误。

    错误模式 1：skinparam直接接中文 → 加空格 → skinparam 中文
    错误模式 2：skinparam xxx | rectangle yyy { → 拆成两行
    错误模式 3：skinparam 后只有一个中文词且无有效 key value → 注释掉
    """
    # 模式 2 先处理（更具体）：skinparam中文|element_type → 拆行
    def _split_concat(m):
        directive = m.group(1)
        param = m.group(2)
        elem_type = m.group(3)
        rest = m.group(4).strip()
        elem_line = f'{elem_type} {rest}' if rest else elem_type
        return f'{directive} {param}\n{elem_line}'

    text2, count2 = _SKINPARAM_CONCAT_RE.subn(_split_concat, text)
    if count2:
        log.debug(f"PlantUML skinparam 拼接修复: {count2} 处")

    # 模式 1：关键字直接粘连 CJK → 加空格
    text3, count3 = _SKINPARAM_MALFORMED_RE.subn(r'\1 \2', text2)
    if count3:
        log.debug(f"PlantUML skinparam 粘连修复: {count3} 处")

    # 模式 3：注释掉无效的 skinparam 行（只有 CJK 名称，缺少 key value 对）
    lines = text3.split('\n')
    fixed_lines = []
    for line in lines:
        stripped = line.strip()
        # skinparam 需要 key value 格式；只有 CJK 或少于 2 个 token → 无效
        if stripped.startswith('skinparam'):
            tokens = stripped.split()
            # tokens: ['skinparam', ...] 至少需要 3 个词才是有效 skinparam
            if len(tokens) < 3:
                fixed_lines.append(f"' [无效skinparam→注释] {line}")
                log.debug(f"PlantUML 注释无效 skinparam: {stripped[:60]}")
                continue
        fixed_lines.append(line)
    return '\n'.join(fixed_lines)


# ── state 关键字修复：state "name" as ID → rectangle "name [状态]" as ID ──
_STATE_AS_ID_RE = __import__('re').compile(
    r'^\s*state\s+"([^"]+)"\s+as\s+(\w+)',
    __import__('re').MULTILINE,
)


def _fix_state_in_component(text: str) -> str:
    """将 state "name" as ID 转换为 rectangle "name [状态]" as ID。

    根因：state 关键字仅用于状态图（@startstate），LLM 经常在组件图（@startuml）
    中混用 state 来标注模块状态，导致 "Syntax Error (Assumed diagram type: component)"。
    """
    def _convert(m):
        name = m.group(1)
        alias = m.group(2)
        return f'rectangle "{name} [状态]" as {alias}'

    new_text, count = _STATE_AS_ID_RE.subn(_convert, text)
    if count:
        log.debug(f"PlantUML state→rectangle 转换: {count} 处")
    return new_text


# ── bracket 组件 + block 修复： [name] as ID #color { 不支持嵌套 ──
_BRACKET_BLOCK_RE = __import__('re').compile(
    r'^(\s*)\[([^\]]+)\]\s+as\s+(\w+)\s*(#\w+\s*)?\{',
    __import__('re').MULTILINE,
)


def _fix_bracket_blocks(text: str) -> str:
    """将 [组件名] as ID #color { 转换为 rectangle "组件名" as ID #color {。

    根因：PlantUML bracket 语法 [Name] 不支持嵌套 block { }，
    但 rectangle "Name" 支持。LLM 经常混用这两种语法。
    """
    def _convert(m):
        indent = m.group(1)
        name = m.group(2).replace('"', "'")  # 转义内部引号
        alias = m.group(3)
        color = m.group(4) or ''
        return f'{indent}rectangle "{name}" as {alias} {color}{{'

    new_text, count = _BRACKET_BLOCK_RE.subn(_convert, text)
    if count:
        log.debug(f"PlantUML bracket→rectangle 转换: {count} 处")
    return new_text


def _plantuml_render(text: str) -> str:
    """调用本地 Java 渲染 PlantUML → SVG，失败抛异常

    关键修复：
    1. 不依赖 exit code 判断成败，直接检查 stdout 是否有 <svg 标签
    2. 首次失败自动补 allowmixing 重试
    3. 渲染前自动将元素声明移至 @startuml 之后，避免 'already defined' 错误
    """
    if '@startuml' not in text:
        text = '@startuml\n' + text + '\n@enduml'

    # ── 预处理：skinparam语法修复 → state→rectangle → 声明前置 → bracket块转换 → 孤立字段注释 ──
    text = _fix_skinparam_syntax(text)
    text = _fix_state_in_component(text)
    text = _fix_plantuml_declarations(text)
    text = _fix_bracket_blocks(text)
    text = _fix_orphan_fields(text)

    # ── 第一次尝试 ──
    stdout, stderr, rc = _run_plantuml_sync(text)
    if stdout and '<svg' in stdout:
        if stderr:
            log.debug(f"PlantUML 有警告但渲染成功: {stderr.strip()[:150]}")
        return stdout

    # ── 记录失败详情 ──
    err_info = stderr.strip()[:300] or f"exit code={rc}, stdout empty={not bool(stdout)}"
    log.warning(f"PlantUML 首次渲染失败: {err_info}")

    # ── 自动补 allowmixing 重试 ──
    if 'allowmixing' not in text.lower():
        mixed_text = text.replace('@startuml', '@startuml\nallowmixing', 1)
        mixed_text = _fix_skinparam_syntax(mixed_text)
        mixed_text = _fix_state_in_component(mixed_text)
        mixed_text = _fix_plantuml_declarations(mixed_text)
        mixed_text = _fix_bracket_blocks(mixed_text)
        mixed_text = _fix_orphan_fields(mixed_text)
        stdout2, stderr2, rc2 = _run_plantuml_sync(mixed_text)
        if stdout2 and '<svg' in stdout2:
            log.info("PlantUML 补 allowmixing 后渲染成功")
            return stdout2
        err_info2 = stderr2.strip()[:300] or f"exit code={rc2}"
        log.warning(f"PlantUML allowmixing 重试也失败: {err_info2}")

    raise RuntimeError(f"PlantUML 渲染失败: {err_info}")

@app.get("/api/plantuml/svg")
async def plantuml_svg(q: str = ""):
    """GET 渲染 PlantUML → SVG（本地 Java，离线）"""
    if not q:
        raise HTTPException(400, "缺少 q 参数")
    try:
        text = _b64.b64decode(q).decode('utf-8')
    except Exception:
        raise HTTPException(400, "编码无效")
    try:
        svg = _plantuml_render(text)
        return Response(content=svg, media_type="image/svg+xml")
    except Exception as e:
        raise HTTPException(502, str(e)[:500])

@app.post("/api/plantuml/render")
async def plantuml_render(data: dict):
    """POST 渲染 PlantUML → SVG（本地 Java，离线）"""
    text = data.get("text", "")
    if not text:
        raise HTTPException(400, "文本不能为空")
    try:
        return {"ok": True, "svg": _plantuml_render(text)}
    except Exception as e:
        return {"ok": False, "error": str(e)[:500]}

@app.get("/api/health")
async def health():
    java_ok = Path(_JAVA).exists() or shutil.which("java") is not None
    return {
        "status": "ok",
        "version": PLATFORM_VERSION,
        "agents": list(orchestrator.agents.keys()),
        "knowledge_keys": list(orchestrator.knowledge_registry.keys()),
        "rag": rag_store.get_stats(),
        "memory": memory.get_stats(),
        "projects_root": str(PROJECTS_ROOT.resolve()),
        "platform_constraints": platform_constraints.constraint_keys,
        "plantuml": {
            "jar": Path(_PLANTUML_JAR).exists(),
            "java": java_ok,
            "java_path": _JAVA,
        },
    }


# ─── 项目目录 API ─────────────────────────────────────
@app.post("/api/projects")
async def create_project(data: dict):
    name = (data.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "项目名称不能为空")
    workspace_id = data.get("workspace_id", "")
    root_path = (data.get("root_path") or "").strip()
    git_init = bool(data.get("git_init", False))
    auto_run_tests = bool(data.get("auto_run_tests", False))
    if root_path:
        try:
            from src.core.project_manager import normalize_root_path
            normalize_root_path(root_path)
        except ValueError as e:
            raise HTTPException(400, str(e))
    try:
        return project_manager.create_project(
            name,
            workspace_id=workspace_id,
            root_path=root_path,
            git_init=git_init,
            auto_run_tests=auto_run_tests,
        )
    except Exception as e:
        raise HTTPException(500, str(e))


@app.post("/api/projects/bind")
async def bind_project(data: dict):
    name = (data.get("name") or "").strip()
    root_path = (data.get("root_path") or "").strip()
    if not name:
        raise HTTPException(400, "项目名称不能为空")
    if not root_path:
        raise HTTPException(400, "root_path 不能为空")
    workspace_id = data.get("workspace_id", "")
    try:
        return project_manager.bind_project(name, root_path, workspace_id=workspace_id)
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(500, str(e))


@app.get("/api/projects")
async def list_projects():
    return {"projects": project_manager.list_projects()}


@app.get("/api/projects/{slug}")
async def get_project(slug: str):
    try:
        return project_manager.get_project(slug)
    except FileNotFoundError:
        raise HTTPException(404, f"项目不存在: {slug}")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/projects/{slug}")
async def delete_project(slug: str, force: bool = False):
    try:
        if not force:
            raise HTTPException(400, "删除项目需要 force=true 查询参数")
        try:
            project_runner.stop(slug)
        except Exception as e:
            log.warning(f"停止 project_runner 失败 [{slug}]: {e}")
        project_manager.delete_project(slug, force=True, memory=memory)
        return {"ok": True, "slug": slug}
    except FileNotFoundError:
        raise HTTPException(404, f"项目不存在: {slug}")
    except (ValueError, PermissionError) as e:
        raise HTTPException(400, str(e))


@app.get("/api/projects/{slug}/files")
async def read_project_file(slug: str, path: str = ""):
    try:
        return project_manager.read_file(slug, path)
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.put("/api/projects/{slug}/files")
async def write_project_file(slug: str, data: dict):
    rel_path = data.get("path", "")
    content = data.get("content", "")
    if not rel_path:
        raise HTTPException(400, "path 不能为空")
    try:
        return project_manager.write_file(slug, rel_path, content)
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.put("/api/projects/{slug}/pipeline")
async def update_project_pipeline(slug: str, data: dict):
    try:
        pipeline = project_manager.update_pipeline(slug, data)
        return {"ok": True, "pipeline": pipeline}
    except FileNotFoundError:
        raise HTTPException(404, f"项目不存在: {slug}")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/projects/{slug}/last-run")
async def get_project_last_run(slug: str):
    """断线重连后拉取最近运行状态与完成结果"""
    try:
        project_manager.get_project_path(slug)
        return project_manager.get_last_run(slug)
    except FileNotFoundError:
        raise HTTPException(404, f"项目不存在: {slug}")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/projects/{slug}/conversations")
async def list_project_conversations(slug: str, n: int = 50):
    """项目级对话记忆索引"""
    try:
        project_manager.get_project_path(slug)
        return {"conversations": memory.get_project_index(slug, n)}
    except FileNotFoundError:
        raise HTTPException(404, f"项目不存在: {slug}")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/projects/{slug}/artifacts")
async def list_project_artifacts(slug: str, stage: str = ""):
    try:
        return {"artifacts": project_manager.list_artifacts(slug, stage)}
    except FileNotFoundError:
        raise HTTPException(404, f"项目不存在: {slug}")


@app.get("/api/projects/{slug}/tree")
async def get_project_tree(slug: str, max_depth: int = 3):
    try:
        return {"tree": project_manager.list_tree(slug, max_depth=max_depth)}
    except FileNotFoundError:
        raise HTTPException(404, f"项目不存在: {slug}")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/projects/{slug}/constraints")
async def get_project_constraints(slug: str):
    try:
        project_manager.get_project_path(slug)
        return {"constraints": project_manager.get_project_constraints(slug)}
    except FileNotFoundError:
        raise HTTPException(404, f"项目不存在: {slug}")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.put("/api/projects/{slug}/constraints")
async def update_project_constraints(slug: str, data: dict):
    try:
        constraints = data.get("constraints") or data
        updated = project_manager.write_project_constraints(slug, constraints)
        return {"ok": True, "constraints": updated}
    except FileNotFoundError:
        raise HTTPException(404, f"项目不存在: {slug}")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/projects/{slug}/pytest")
async def run_project_pytest(slug: str):
    try:
        result = project_manager.run_pytest(slug)
        return {"ok": True, **result}
    except FileNotFoundError:
        raise HTTPException(404, f"项目不存在: {slug}")


def _is_deploy_stage_done(slug: str) -> bool:
    """部署交付（deploy/integration）阶段完成后才允许启动生成系统。"""
    deploy = project_manager.get_pipeline(slug).get("stages", {}).get("deploy", {})
    return deploy.get("status") == "done"


@app.post("/api/projects/{slug}/run")
async def run_generated_system(slug: str):
    """一键启动流水线生成的可运行系统"""
    try:
        project_dir = project_manager.get_project_path(slug)
        if not _is_deploy_stage_done(slug):
            raise HTTPException(400, "请先完成部署交付阶段")
        result = await asyncio.to_thread(project_runner.run, project_dir, slug)
        if not result.get("ok"):
            raise HTTPException(400, result.get("error", "启动失败"))
        return result
    except FileNotFoundError:
        raise HTTPException(404, f"项目不存在: {slug}")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/projects/{slug}/stop")
async def stop_generated_system(slug: str):
    """停止已启动的生成系统"""
    try:
        project_manager.get_project_path(slug)
        return project_runner.stop(slug)
    except FileNotFoundError:
        raise HTTPException(404, f"项目不存在: {slug}")


@app.get("/api/projects/{slug}/run-status")
async def get_generated_system_status(slug: str):
    """查询生成系统运行状态"""
    try:
        project_manager.get_project_path(slug)
        return project_runner.status(slug)
    except FileNotFoundError:
        raise HTTPException(404, f"项目不存在: {slug}")


# ─── 存储治理 API ─────────────────────────────────────
MEMORY_DB_DIR = Path(__file__).parent / "memory_db"
KNOWLEDGE_DB_DIR = Path(__file__).parent / "knowledge_db"


@app.get("/api/storage/summary")
async def storage_summary():
    """全局存储占用摘要"""
    return global_storage_summary(
        projects_root=PROJECTS_ROOT,
        memory_db=MEMORY_DB_DIR,
        knowledge_db=KNOWLEDGE_DB_DIR,
        project_count=len(project_manager.list_projects()),
    )


@app.get("/api/projects/{slug}/storage")
async def project_storage(slug: str):
    try:
        project_dir = project_manager.get_project_path(slug)
        breakdown = project_storage_breakdown(project_dir)
        return {"slug": slug, "breakdown": breakdown, "policy": get_policy()}
    except FileNotFoundError:
        raise HTTPException(404, f"项目不存在: {slug}")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/projects/{slug}/storage/prune")
async def project_storage_prune(slug: str):
    """手动触发 artifacts retention"""
    try:
        project_dir = project_manager.get_project_path(slug)
        result = prune_artifacts(project_dir)
        return {"ok": True, "slug": slug, **result}
    except FileNotFoundError:
        raise HTTPException(404, f"项目不存在: {slug}")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/projects/{slug}/storage/cleanup")
async def project_storage_cleanup(slug: str, data: dict = None):
    """可选清理：artifacts / history / memory"""
    body = data or {}
    try:
        project_dir = project_manager.get_project_path(slug)
        result = cleanup_project_storage(
            project_dir,
            artifacts=bool(body.get("artifacts")),
            history=bool(body.get("history")),
            purge_memory=bool(body.get("memory")),
            memory_purge_fn=memory.purge_project if body.get("memory") else None,
            slug=slug,
        )
        return {"ok": True, "slug": slug, "result": result}
    except FileNotFoundError:
        raise HTTPException(404, f"项目不存在: {slug}")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/storage/prune-ephemeral")
async def storage_prune_ephemeral(data: dict = None):
    """删除过期 ephemeral 测试项目（stress-* / e2e-* 等）"""
    body = data or {}
    policy = get_policy()
    if "ephemeral_max_age_days" in body:
        policy = {**policy, "ephemeral_max_age_days": body["ephemeral_max_age_days"]}
    candidates = list_ephemeral_projects(
        PROJECTS_ROOT, project_manager._registry, policy,
    )
    removed = []
    errors = []
    for item in candidates:
        s = item["slug"]
        try:
            project_runner.stop(s)
            project_manager.delete_project(s, force=True, memory=memory)
            removed.append(s)
        except Exception as e:
            errors.append({"slug": s, "error": str(e)})
    return {
        "ok": True,
        "removed": removed,
        "removed_count": len(removed),
        "candidates": len(candidates),
        "errors": errors,
    }


@app.delete("/api/projects/{slug}/history/{task_id}")
async def delete_project_history(slug: str, task_id: str):
    """REST 删除单条历史（与 WebSocket delete_history 等价）"""
    try:
        project_manager.get_project_path(slug)
        if orchestrator.delete_history(task_id, project_slug=slug):
            return {"ok": True, "task_id": task_id}
        raise HTTPException(404, "历史记录不存在")
    except FileNotFoundError:
        raise HTTPException(404, f"项目不存在: {slug}")
    except ValueError as e:
        raise HTTPException(400, str(e))


def _collect_system_metrics() -> dict:
    """采集 CPU / 内存 / 磁盘等系统性能指标（psutil 阻塞调用，在线程池中执行）。"""
    import psutil

    errors: list[str] = []
    payload: dict = {"timestamp": time.time(), "errors": errors}

    try:
        cpu_pct = psutil.cpu_percent(interval=0.1)
        payload["cpu"] = {
            "percent": round(cpu_pct, 1),
            "count": psutil.cpu_count(logical=True) or 0,
        }
        try:
            freq = psutil.cpu_freq()
            if freq and freq.current:
                payload["cpu"]["frequency"] = {
                    "current_mhz": round(freq.current, 0),
                    "max_mhz": round(freq.max, 0) if freq.max else None,
                    "available": True,
                }
            else:
                payload["cpu"]["frequency"] = {"available": False}
        except Exception as e:
            payload["cpu"]["frequency"] = {"available": False}
            errors.append(f"cpu_frequency: {e}")
    except Exception as e:
        errors.append(f"cpu: {e}")

    try:
        vm = psutil.virtual_memory()
        payload["memory"] = {
            "total_bytes": vm.total,
            "used_bytes": vm.used,
            "available_bytes": vm.available,
            "percent": round(vm.percent, 1),
        }
    except Exception as e:
        errors.append(f"memory: {e}")

    try:
        disk_path = (os.environ.get("SystemDrive", "C:") + "\\") if os.name == "nt" else "/"
        du = psutil.disk_usage(disk_path)
        payload["disk"] = {
            "total_bytes": du.total,
            "used_bytes": du.used,
            "free_bytes": du.free,
            "percent": round(du.percent, 1),
        }
    except Exception as e:
        errors.append(f"disk: {e}")

    try:
        payload["process_count"] = len(psutil.pids())
    except Exception as e:
        errors.append(f"process_count: {e}")

    return payload


@app.get("/api/system/metrics")
async def system_metrics():
    """系统性能监测：CPU、内存、磁盘、进程数（真实 psutil 采样）。"""
    try:
        data = await asyncio.to_thread(_collect_system_metrics)
        return JSONResponse(content=data)
    except Exception as e:
        log.warning("system metrics failed: %s", e)
        return JSONResponse(
            content={"timestamp": time.time(), "errors": [str(e)]},
            status_code=200,
        )
static_dir = Path(__file__).parent / "static"
if static_dir.exists():
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @app.get("/")
    async def index():
        return FileResponse(str(static_dir / "index.html"))

# ─── 入口 ────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn
    print(f"""
╔══════════════════════════════════════════════════════╗
║  企业软件开发 AI 辅助平台 v{PLATFORM_VERSION.rsplit('.', 1)[0]}                        ║
║  WebSocket: ws://127.0.0.1:8080/ws                  ║
║  Web UI:    http://127.0.0.1:8080                   ║
╚══════════════════════════════════════════════════════╝
    """)
    uvicorn.run(
        "server:app", host="0.0.0.0", port=8080, reload=False,
        ws_ping_interval=20, ws_ping_timeout=60,
    )