"""
智能体编排与运行调度平台 — 核心调度引擎
管理智能体注册、工作流编排、状态流转、知识注入
历史对话记忆使用 ChromaDB 向量数据库存储
"""
import asyncio, logging, time, uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Callable

from .agent_base import BaseAgent, AgentContext, AgentResult, AgentStatus
from .claude_client import ClaudeClient
from .artifact_writer import ArtifactWriter
from .project_manager import ProjectManager
from .platform_constraints import platform_constraints, PlatformConstraints
from ..knowledge.conversation_memory import ConversationMemory, agent_to_stage

log = logging.getLogger("orchestrator")

class PipelineStage(Enum):
    """线性开发流程阶段"""
    REQUIREMENTS = ("requirements", "需求分析")
    DESIGN = ("design", "系统设计")
    CODING = ("coding", "代码开发")
    TESTING = ("testing", "系统测试")
    DEPLOY = ("deploy", "部署交付")

    def __new__(cls, key: str, label: str):
        obj = object.__new__(cls)
        obj._value_ = key
        obj.label = label
        return obj

@dataclass
class PipelineState:
    """流水线状态"""
    current_stage: PipelineStage = PipelineStage.REQUIREMENTS
    stages: Dict[PipelineStage, dict] = field(default_factory=dict)
    project_name: str = ""
    project_slug: str = ""
    project_path: str = ""
    auto_run_tests: bool = False
    created_at: str = ""
    updated_at: str = ""

@dataclass
class OrchestratorEvent:
    """编排器事件"""
    type: str  # stage_start | stage_end | agent_status | pipeline_complete | error
    stage: str = ""
    agent: str = ""
    status: str = ""
    data: dict = field(default_factory=dict)
    timestamp: str = ""

class Orchestrator:
    """大模型智能体编排与运行调度平台"""

    def __init__(self, claude: ClaudeClient = None, memory: ConversationMemory = None,
                 project_manager: ProjectManager = None,
                 constraints: PlatformConstraints = None,
                 rag_store=None):
        self.claude = claude or ClaudeClient()
        self.agents: Dict[str, BaseAgent] = {}
        self.pipeline_state = PipelineState()
        self.event_handlers: List[Callable] = []
        self.knowledge_registry: Dict[str, str] = {}
        self._task_history: List[AgentResult] = []  # 当前会话的内存缓存
        self._cancel_event = asyncio.Event()
        self._max_retries = 2
        self._retry_delay = 5
        self.memory = memory or ConversationMemory()
        self.project_manager = project_manager or ProjectManager()
        self.artifact_writer = ArtifactWriter(self.project_manager)
        self.constraints = constraints or platform_constraints
        self.rag_store = rag_store
        log.info(f"对话记忆: {self.memory.get_stats()}")

    # ─── 历史记忆（ChromaDB 向量存储）─────────────────
    def get_history(
        self,
        n: int = 50,
        project_slug: str = "",
        max_output_chars: int = 8000,
    ) -> List[dict]:
        """获取历史记录（用于前端展示；默认截断输出避免 WebSocket 帧过大）"""
        return self.memory.get_all_for_display(
            n, project_slug=project_slug or None, max_output_chars=max_output_chars,
        )

    def delete_history(self, task_id: str, project_slug: str = "") -> bool:
        """删除指定历史记录"""
        self._task_history = [r for r in self._task_history if r.task_id != task_id]
        slug = project_slug or self.pipeline_state.project_slug
        return self.memory.delete(task_id, project_slug=slug)

    def get_last_agent_output(self, agent_name: str = None) -> str:
        """获取最近一次智能体输出（用于智能体间通信）"""
        if agent_name:
            recent = self.memory.get_recent(n=1, agent_name=agent_name)
            return recent[0].get("output", "") if recent else ""
        recent = self.memory.get_recent(n=1)
        return recent[0].get("output", "") if recent else ""
    def cancel(self):
        """取消当前执行"""
        self._cancel_event.set()
        if self.claude:
            self.claude.cancel()
        log.info("已触发取消信号")

    def reset_cancel(self):
        self._cancel_event.clear()

    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    # ─── 项目上下文（cwd 隔离 + 落盘）────────────────
    def set_project_context(self, project_slug: str = "", project_name: str = "",
                            project_path: str = ""):
        """绑定当前执行的项目，切换 Claude cwd"""
        self.pipeline_state.project_slug = project_slug or ""
        self.pipeline_state.project_name = project_name or self.pipeline_state.project_name
        if project_path:
            self.pipeline_state.project_path = project_path
        elif project_slug:
            try:
                self.pipeline_state.project_path = str(
                    self.project_manager.get_project_path(project_slug)
                )
            except (FileNotFoundError, ValueError):
                self.pipeline_state.project_path = ""
        if self.pipeline_state.project_path:
            self.claude.set_cwd(self.pipeline_state.project_path)
            log.info(f"项目上下文: slug={project_slug} cwd={self.pipeline_state.project_path}")

    def _persist_stage_output(self, agent_name: str, output: str, status: str) -> str:
        """阶段完成后落盘到 projects/{slug}/，返回 artifact 相对路径"""
        slug = self.pipeline_state.project_slug
        if not slug or not output:
            return ""
        try:
            result = self.artifact_writer.write_stage_output(slug, agent_name, output, status)
            return result.get("artifact", "") or ""
        except Exception as e:
            log.error(f"落盘异常 [{slug}/{agent_name}]: {e}")
            return ""

    def sync_pipeline_to_disk(self, pipeline_data: dict):
        """前端同步 pipeline 状态到 .meta/pipeline.json"""
        slug = self.pipeline_state.project_slug
        if slug and pipeline_data:
            try:
                self.project_manager.update_pipeline(slug, pipeline_data)
            except Exception as e:
                log.warning(f"同步 pipeline 失败: {e}")

    # ─── 智能体注册 ──────────────────────────────────
    def register_agent(self, agent: BaseAgent):
        """注册智能体到调度平台"""
        agent.claude = self.claude
        agent.on_status_change(self._on_agent_status_change)
        self.agents[agent.name] = agent
        log.info(f"注册智能体: {agent.name} — {agent.description}")

    # ─── 知识注入 ─────────────────────────────────────
    def inject_knowledge(self, key: str, content: str):
        """注入领域知识（行业标准、安全规范等）"""
        self.knowledge_registry[key] = content
        log.info(f"注入知识: {key} ({len(content)} 字符)")

    def get_knowledge_context(self, stage: str = "") -> dict:
        """获取所有注入的知识，作为智能体上下文（含全局 + 项目约束）"""
        slug = self.pipeline_state.project_slug
        stage_key = stage or (
            self.pipeline_state.current_stage.value
            if self.pipeline_state.current_stage else ""
        )
        return self.constraints.merge_knowledge(
            self.knowledge_registry, project_slug=slug, stage=stage_key,
        )

    def build_agent_context_metadata(self, agent_name: str = "") -> dict:
        """平台约束 + 项目上下文 metadata"""
        slug = self.pipeline_state.project_slug
        return self.constraints.build_agent_metadata(
            project_slug=slug,
            project_name=self.pipeline_state.project_name,
            stage=agent_to_stage(agent_name),
            project_path=self.pipeline_state.project_path,
        )

    def _build_rag_reference(self, query: str) -> str:
        """项目级 + 全局 RAG 检索上下文"""
        if not self.rag_store or not query:
            return ""
        slug = self.pipeline_state.project_slug
        return self.constraints.get_rag_context(
            self.rag_store, query, project_slug=slug,
        )

    # ─── 事件系统 ─────────────────────────────────────
    def on_event(self, handler: Callable):
        """注册事件处理器"""
        self.event_handlers.append(handler)

    async def _emit(self, event: OrchestratorEvent):
        event.timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        for h in self.event_handlers:
            try:
                if asyncio.iscoroutinefunction(h):
                    await h(event)
                else:
                    h(event)
            except Exception as e:
                log.error(f"事件处理器异常: {e}")

    async def _on_agent_status_change(self, agent_name: str, status: AgentStatus):
        await self._emit(OrchestratorEvent(
            type="agent_status",
            agent=agent_name,
            status=status.value,
        ))

    # ─── 流水线执行（取消 + 重试）────────────────────
    async def run_pipeline(self, project_name: str, initial_input: str,
                           project_slug: str = "") -> List[AgentResult]:
        """执行完整的线性开发流水线，自动传递上下文"""
        self.reset_cancel()
        if project_slug:
            self.set_project_context(project_slug=project_slug, project_name=project_name)
        self.pipeline_state = PipelineState(
            project_name=project_name,
            project_slug=project_slug or self.pipeline_state.project_slug,
            project_path=self.pipeline_state.project_path,
            created_at=time.strftime("%Y-%m-%d %H:%M:%S"),
        )
        results = []
        stage_order = [
            (PipelineStage.REQUIREMENTS, "requirements"),
            (PipelineStage.DESIGN, "design"),
            (PipelineStage.CODING, "coding"),
            (PipelineStage.TESTING, "testing"),
            (PipelineStage.DEPLOY, "integration"),
        ]

        # user_query 始终不变，逐阶段累积参考内容
        reference_parts = []

        for stage, agent_name in stage_order:
            if self.is_cancelled():
                await self._emit(OrchestratorEvent(
                    type="stage_end", stage=stage.label, agent=agent_name,
                    status="cancelled", data={"output": "用户取消"}
                ))
                break

            agent = self.agents.get(agent_name)
            if not agent:
                log.warning(f"智能体 {agent_name} 未注册，跳过 {stage.label}")
                continue

            await self._emit(OrchestratorEvent(
                type="stage_start", stage=stage.label, agent=agent_name
            ))

            context = AgentContext(
                task_id=f"TASK-{uuid.uuid4().hex[:8].upper()}",
                input=initial_input,                    # 用户原始输入，始终不变
                reference_context="\n\n".join(reference_parts) if reference_parts else "",
                knowledge=self.get_knowledge_context(stage=stage.value),
                history=self._task_history,
                metadata=self.build_agent_context_metadata(agent_name),
            )

            result = None
            for attempt in range(self._max_retries + 1):
                if self.is_cancelled(): break
                result = await agent.execute(context)
                if result.status == AgentStatus.DONE:
                    break
                if attempt < self._max_retries:
                    log.warning(f"[{agent_name}] 第 {attempt+1} 次失败，重试...")
                    await asyncio.sleep(self._retry_delay)

            if result is None:
                continue

            if self.is_cancelled():
                result.status = AgentStatus.CANCELLED
                if "用户取消" not in str(result.errors):
                    result.errors.append("用户取消")

            results.append(result)
            self._task_history.append(result)
            artifact_path = ""
            if result.output and result.status == AgentStatus.DONE:
                artifact_path = self._persist_stage_output(
                    agent_name, result.output, result.status.value,
                )
                await self._maybe_auto_run_tests(agent_name)

            self.memory.add(
                agent_name=result.agent_name,
                input_text=initial_input[:500],
                output=result.output,
                status=result.status.value,
                duration_ms=result.duration_ms,
                task_id=context.task_id,
                project_name=project_name,
                project_slug=project_slug or self.pipeline_state.project_slug,
                stage=stage.value,
                artifact_path=artifact_path,
            )

            await self._emit(OrchestratorEvent(
                type="stage_end", stage=stage.label, agent=agent_name,
                status=result.status.value,
                data={"output": result.output[:500], "duration_ms": result.duration_ms},
            ))

            # 当前阶段输出追加到参考资料，供后续阶段使用
            if result.status == AgentStatus.DONE:
                label = {"requirements": "需求分析", "design": "系统设计",
                         "coding": "代码开发", "testing": "系统测试",
                         "integration": "集成部署"}.get(agent_name, agent_name)
                reference_parts.append(f"### {label}输出\n{result.output[:1500]}")
            elif result.status == AgentStatus.CANCELLED:
                break

        await self._emit(OrchestratorEvent(type="pipeline_complete"))
        return results

    async def refine_agent(self, agent_name: str, original_output: str, feedback: str) -> AgentResult:
        """微调智能体输出 — 将原始输出 + 用户反馈发给同一智能体重新生成"""
        agent = self.agents.get(agent_name)
        if not agent:
            return AgentResult(
                agent_name=agent_name, task_id="",
                status=AgentStatus.ERROR, output="",
                errors=[f"智能体 '{agent_name}' 未注册"],
            )

        refine_prompt = f"""## 上一轮输出（需要修改）
{original_output}

## 用户修改意见
{feedback}

---
请根据用户的修改意见，对上述输出进行针对性修改后重新输出完整结果。
直接输出修改后的完整内容，不要解释你做了什么改动。"""

        memory_context = self.memory.get_context_for_agent(
            agent_name=agent_name,
            current_input=feedback,
            top_k=2,
            project_slug=self.pipeline_state.project_slug,
        )

        context = AgentContext(
            task_id=f"REFINE-{uuid.uuid4().hex[:8].upper()}",
            input=refine_prompt + (memory_context or ""),
            knowledge=self.get_knowledge_context(),
            metadata=self.build_agent_context_metadata(agent_name),
        )
        result = await agent.execute(context)

        artifact_path = ""
        if result.output and result.status == AgentStatus.DONE:
            artifact_path = self._persist_stage_output(
                result.agent_name, result.output, result.status.value,
            )

        self.memory.add(
            agent_name=f"{result.agent_name}_refine",
            input_text=feedback[:500],
            output=result.output,
            status=result.status.value,
            duration_ms=result.duration_ms,
            task_id=context.task_id,
            project_name=self.pipeline_state.project_name,
            project_slug=self.pipeline_state.project_slug,
            stage=agent_to_stage(result.agent_name),
            artifact_path=artifact_path,
        )
        self._task_history.append(result)
        return result

    async def _maybe_auto_run_tests(self, agent_name: str):
        """testing 阶段完成后可选自动运行 pytest"""
        if agent_name != "testing":
            return
        slug = self.pipeline_state.project_slug
        if not slug:
            return
        auto = self.pipeline_state.auto_run_tests
        if not auto:
            try:
                auto = self.project_manager.get_auto_run_tests(slug)
            except Exception:
                auto = False
        if not auto:
            return
        try:
            result = await asyncio.to_thread(self.project_manager.run_pytest, slug)
            await self._emit(OrchestratorEvent(
                type="pytest_result",
                agent="testing",
                status="done" if result.get("passed") else ("skipped" if result.get("skipped") else "error"),
                data=result,
            ))
            log.info(f"自动 pytest [{slug}]: {result}")
        except Exception as e:
            log.error(f"自动 pytest 失败 [{slug}]: {e}")
            await self._emit(OrchestratorEvent(
                type="pytest_result", agent="testing", status="error",
                data={"error": str(e)},
            ))

    # ─── 上游上下文 ────────────────────────────────────
    PIPELINE_ORDER = ["requirements", "design", "coding", "testing", "integration"]

    def _get_upstream_context(self, agent_name: str) -> str:
        """获取流水线中当前智能体之前所有阶段的最近一次输出（完整内容）"""
        if agent_name not in self.PIPELINE_ORDER:
            return ""
        idx = self.PIPELINE_ORDER.index(agent_name)
        upstream_agents = self.PIPELINE_ORDER[:idx]
        if not upstream_agents:
            return ""

        parts = []
        slug = self.pipeline_state.project_slug
        for name in upstream_agents:
            recs = self.memory.get_recent(
                n=1, agent_name=name, project_slug=slug or None,
            )
            if recs:
                output = recs[0].get("output", "")
                if output:
                    label = {"requirements": "需求分析", "design": "系统设计",
                             "coding": "代码开发", "testing": "系统测试"}.get(name, name)
                    parts.append(f"### 「{label}」输出\n{output}")
        if parts:
            return "\n\n".join(parts)
        return ""

    async def _compress_upstream(self, upstream_full: str, user_input: str) -> str:
        """用 LLM 将上游完整输出压缩为精简参考资料"""
        if not upstream_full or self.is_cancelled():
            return ""

        compress_prompt = f"""你是信息压缩助手。请将以下前序智能体的完整输出压缩为简洁的参考资料。
规则：
1. 只保留与用户原始输入直接相关的关键结论、核心数据、架构决策和接口定义
2. 剔除冗余描述、示例代码细节、背景铺垫和不相关内容
3. 压缩后不超过 600 字

<user_input>
{user_input[:800]}
</user_input>

<upstream_output>
{upstream_full[:6000]}
</upstream_output>

请直接输出压缩后的参考资料："""

        try:
            compressed = await self.claude.invoke(compress_prompt, timeout=120)
            if self.is_cancelled():
                return ""
            return compressed[:1000]
        except Exception as e:
            log.warning(f"上游压缩失败: {e}，退回截断模式")
            return upstream_full[:800]

    # ─── 单智能体执行 ──────────────────────────────────
    async def run_single_agent_stream(
        self, agent_name: str, input_text: str,
        on_chunk, knowledge: dict = None, metadata: dict = None,
        project_name: str = "", stage: str = "",
        project_slug: str = "",
    ) -> AgentResult:
        """流式运行单个智能体，自动注入上游阶段输出（LLM 压缩） + 语义历史"""
        self.reset_cancel()  # 每次执行前重置取消信号

        if project_slug:
            self.set_project_context(project_slug=project_slug, project_name=project_name)

        agent = self.agents.get(agent_name)
        if not agent:
            return AgentResult(
                agent_name=agent_name, task_id="",
                status=AgentStatus.ERROR, output="",
                errors=[f"智能体 '{agent_name}' 未注册"],
            )

        # 上游完整输出 → LLM 压缩为精简参考资料
        upstream_full = self._get_upstream_context(agent_name)
        if self.is_cancelled():
            return AgentResult(
                agent_name=agent_name, task_id="",
                status=AgentStatus.CANCELLED, output="",
                errors=["用户取消"],
            )
        upstream = await self._compress_upstream(upstream_full, input_text) if upstream_full else ""
        if self.is_cancelled():
            return AgentResult(
                agent_name=agent_name, task_id="",
                status=AgentStatus.CANCELLED, output="",
                errors=["用户取消"],
            )
        slug = project_slug or self.pipeline_state.project_slug
        memory_context = self.memory.get_context_for_agent(
            agent_name=agent_name, current_input=input_text, top_k=2,
            project_slug=slug or None,
        )
        rag_context = self._build_rag_reference(input_text)
        reference = (upstream or "") + (memory_context or "") + (rag_context or "")

        context = AgentContext(
            task_id=f"TASK-{uuid.uuid4().hex[:8].upper()}",
            input=input_text,                        # 用户原始输入，不变
            reference_context=reference,              # 上游输出 + 语义检索 = 参考资料
            knowledge=knowledge or self.get_knowledge_context(),
            metadata={**(metadata or {}), **self.build_agent_context_metadata(agent_name)},
        )
        result = await agent.execute_stream(context, on_chunk)

        # 检查是否被用户取消
        if self.is_cancelled():
            result.status = AgentStatus.CANCELLED
            if "用户取消" not in str(result.errors):
                result.errors.append("用户取消")

        artifact_path = ""
        if result.output and result.status == AgentStatus.DONE:
            artifact_path = self._persist_stage_output(
                result.agent_name, result.output, result.status.value,
            )

        self.memory.add(
            agent_name=result.agent_name,
            input_text=input_text,
            output=result.output,
            status=result.status.value,
            duration_ms=result.duration_ms,
            task_id=context.task_id,
            project_name=project_name or self.pipeline_state.project_name,
            project_slug=project_slug or self.pipeline_state.project_slug,
            stage=stage or agent_to_stage(result.agent_name),
            artifact_path=artifact_path,
        )
        self._task_history.append(result)
        if artifact_path:
            await self._maybe_auto_run_tests(result.agent_name)
        return result

    async def run_single_agent(
        self, agent_name: str, input_text: str, knowledge: dict = None,
        project_name: str = "", stage: str = "",
        project_slug: str = "",
    ) -> AgentResult:
        """运行单个智能体，从 ChromaDB 向量记忆库检索相关历史上下文"""
        if project_slug:
            self.set_project_context(project_slug=project_slug, project_name=project_name)
        agent = self.agents.get(agent_name)
        if not agent:
            return AgentResult(
                agent_name=agent_name,
                task_id="",
                status=AgentStatus.ERROR,
                output="",
                errors=[f"智能体 '{agent_name}' 未注册"],
            )

        # 上游完整输出 → LLM 压缩为精简参考资料
        upstream_full = self._get_upstream_context(agent_name)
        upstream = await self._compress_upstream(upstream_full, input_text) if upstream_full else ""
        slug = project_slug or self.pipeline_state.project_slug
        memory_context = self.memory.get_context_for_agent(
            agent_name=agent_name, current_input=input_text, top_k=2,
            project_slug=slug or None,
        )
        rag_context = self._build_rag_reference(input_text)
        reference = (upstream or "") + (memory_context or "") + (rag_context or "")

        context = AgentContext(
            task_id=f"TASK-{uuid.uuid4().hex[:8].upper()}",
            input=input_text,
            reference_context=reference,
            knowledge=knowledge or self.get_knowledge_context(),
            metadata=self.build_agent_context_metadata(agent_name),
        )
        result = await agent.execute(context)

        artifact_path = ""
        if result.output and result.status == AgentStatus.DONE:
            artifact_path = self._persist_stage_output(
                result.agent_name, result.output, result.status.value,
            )

        self.memory.add(
            agent_name=result.agent_name,
            input_text=input_text,
            output=result.output,
            status=result.status.value,
            duration_ms=result.duration_ms,
            task_id=context.task_id,
            project_name=project_name or self.pipeline_state.project_name,
            project_slug=project_slug or self.pipeline_state.project_slug,
            stage=stage or agent_to_stage(result.agent_name),
            artifact_path=artifact_path,
        )
        self._task_history.append(result)
        return result