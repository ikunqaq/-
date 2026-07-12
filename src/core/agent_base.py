"""
智能体基类 — 所有功能智能体的抽象基类
定义统一的接口：注册、执行、状态反馈
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Optional
import time, uuid, logging, asyncio

log = logging.getLogger("agent")

class AgentStatus(Enum):
    IDLE = "idle"
    RUNNING = "running"
    DONE = "done"
    ERROR = "error"
    CANCELLED = "cancelled"

@dataclass
class AgentContext:
    """智能体执行上下文 — 包含输入、知识、历史记录"""
    task_id: str
    input: str                              # 用户原始输入（始终传递，不变）
    knowledge: dict = field(default_factory=dict)
    history: list = field(default_factory=list)
    metadata: dict = field(default_factory=dict)
    reference_context: str = ""             # 上游智能体输出（参考资料，非核心任务）

@dataclass
class AgentResult:
    """智能体执行结果"""
    agent_name: str
    task_id: str
    status: AgentStatus
    output: str
    artifacts: dict = field(default_factory=dict)  # 结构化产物（需求列表、设计图等）
    errors: list = field(default_factory=list)
    duration_ms: float = 0

class BaseAgent(ABC):
    """智能体基类"""

    def __init__(self, name: str, description: str, claude_client=None):
        self.name = name
        self.description = description
        self.claude = claude_client
        self.status = AgentStatus.IDLE
        self._on_status_change: Optional[Callable] = None

    def on_status_change(self, callback: Callable):
        """注册状态变更回调"""
        self._on_status_change = callback

    async def _set_status(self, status: AgentStatus):
        self.status = status
        if self._on_status_change:
            if asyncio.iscoroutinefunction(self._on_status_change):
                await self._on_status_change(self.name, status)
            else:
                self._on_status_change(self.name, status)

    @abstractmethod
    def build_system_prompt(self, context: AgentContext) -> str:
        """构建系统提示词 — 注入领域知识和规范"""
        ...

    @abstractmethod
    def parse_output(self, raw_output: str) -> AgentResult:
        """解析大模型输出为结构化结果"""
        ...

    def _build_user_prompt(self, context: AgentContext) -> str:
        """构建用户 prompt：用户原始输入（最高优先）+ 上游参考资料（LLM 压缩）"""
        parts = []

        parts.append(
            "<user_input>\n"
            f"{context.input}\n"
            "</user_input>"
        )

        if context.reference_context:
            parts.append(
                "<previous_agent_context>\n"
                "以下是前序智能体的输出结果。\n"
                "请注意：\n"
                "1. 此内容仅作为你完成任务的背景参考资料。\n"
                "2. 不要盲目照搬原文，请运用「扫描-提取-应用」的原则，从中提取与当前任务直接相关的关键结论、数据或逻辑。\n"
                "3. 若此参考内容与 <user_input> 的诉求存在冲突，请绝对以 <user_input> 为准。\n"
                f"{context.reference_context}\n"
                "</previous_agent_context>"
            )

        parts.append(
            "请基于 <user_input> 的核心诉求，结合 <previous_agent_context> 中的有效参考信息，完成你的专业任务。\n"
            "直接输出结果，不要包含多余的解释性废话。\n\n"
            "请现在开始执行任务："
        )

        return "\n\n".join(parts)

    def _build_project_context_suffix(self, context: AgentContext) -> str:
        """PROJECT_CONTEXT 后缀 — 不修改各智能体 SYSTEM_PROMPT 正文"""
        meta = context.metadata or {}
        slug = meta.get("project_slug", "")
        path = meta.get("project_path", "")
        if not slug and not path:
            return ""
        lines = [
            "",
            "---",
            "## PROJECT_CONTEXT（平台注入，落盘约定）",
            f"- 当前工作目录: {path or '(未绑定)'}",
            f"- 项目 slug: {slug or '(未绑定)'}",
            "- 产出将落盘到: docs/（文档）、src/（代码）、tests/（测试）、artifacts/（阶段快照）",
            "- 设计阶段: docs/diagrams/*.puml、docs/modules/*.md、docs/architecture/",
        ]
        summary = meta.get("constraints_summary", "")
        if summary:
            lines.append("")
            lines.append(summary[:800])
        return "\n".join(lines)

    async def execute(self, context: AgentContext) -> AgentResult:
        """执行智能体任务"""
        await self._set_status(AgentStatus.RUNNING)
        start = time.time()
        try:
            system_prompt = self.build_system_prompt(context)
            system_prompt += self._build_project_context_suffix(context)
            user_prompt = self._build_user_prompt(context)
            raw = await self.claude.invoke(
                prompt=user_prompt,
                system_prompt=system_prompt,
            )
            result = self.parse_output(raw)
            result.agent_name = self.name
            result.task_id = context.task_id
            result.duration_ms = (time.time() - start) * 1000
            await self._set_status(AgentStatus.DONE)
            return result
        except Exception as e:
            log.error(f"[{self.name}] 执行失败: {e}")
            await self._set_status(AgentStatus.ERROR)
            return AgentResult(
                agent_name=self.name,
                task_id=context.task_id,
                status=AgentStatus.ERROR,
                output="",
                errors=[str(e)],
                duration_ms=(time.time() - start) * 1000,
            )

    async def execute_stream(self, context: AgentContext, on_chunk):
        """流式执行智能体"""
        await self._set_status(AgentStatus.RUNNING)
        start = time.time()
        raw_chunks = []
        try:
            system_prompt = self.build_system_prompt(context)
            system_prompt += self._build_project_context_suffix(context)
            user_prompt = self._build_user_prompt(context)
            async for chunk in self.claude.invoke_stream(
                prompt=user_prompt,
                system_prompt=system_prompt,
            ):
                raw_chunks.append(chunk)
                on_chunk(chunk)
            raw = ''.join(raw_chunks)
            if "[已取消]" in raw:
                await self._set_status(AgentStatus.CANCELLED)
                return AgentResult(
                    agent_name=self.name,
                    task_id=context.task_id,
                    status=AgentStatus.CANCELLED,
                    output=raw,
                    errors=["用户取消"],
                    duration_ms=(time.time() - start) * 1000,
                )
            result = self.parse_output(raw)
            result.agent_name = self.name
            result.task_id = context.task_id
            result.duration_ms = (time.time() - start) * 1000
            await self._set_status(AgentStatus.DONE)
            return result
        except Exception as e:
            log.error(f"[{self.name}] 流式执行失败: {e}")
            await self._set_status(AgentStatus.ERROR)
            return AgentResult(
                agent_name=self.name,
                task_id=context.task_id,
                status=AgentStatus.ERROR,
                output=''.join(raw_chunks) if raw_chunks else "",
                errors=[str(e)],
                duration_ms=(time.time() - start) * 1000,
            )