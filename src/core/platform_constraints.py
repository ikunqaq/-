"""
平台全局约束层 — 行业标准、RAG 优先级、Agent 执行 metadata 注入
全局约束对所有项目生效；项目级约束见 projects/{slug}/.meta/constraints.json
"""
import json
import logging
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..knowledge.enterprise_standards import load_default_knowledge
from . import project_manager

log = logging.getLogger("platform_constraints")

# True：检索时全局行业标准优先于项目文档；False：项目文档优先
GLOBAL_KNOWLEDGE_PRIORITY = os.environ.get(
    "NEXAFLOW_GLOBAL_KNOWLEDGE_PRIORITY", "true"
).lower() in ("1", "true", "yes")

# 注入 Agent 的约束摘要最大字符数
CONSTRAINTS_SUMMARY_MAX_CHARS = 2000

# 可运行系统交付约束（注入 coding / integration 阶段）
RUNNABLE_DELIVERY_KEY = "runnable_delivery"
RUNNABLE_DELIVERY_CONSTRAINTS = """## 可运行系统交付约束（平台强制）

流水线产出必须是**可直接运行**的系统，操作者无需手动改文件名或敲命令。

### coding 阶段必须产出
1. **Web 可操作系统**：推荐 FastAPI + `static/` 单页，或带 REST API 的后端
2. **明确入口文件**：`main.py` 或 `app.py` 或 `run.py`（代码块标注 ` ```python main.py` 或 ` ```python {src/app.py}`）
3. **`requirements.txt`**：列出 pip 依赖（fastapi、uvicorn 等）
4. 代码块首行可用注释标注：`# filename: src/models.py`

### integration 阶段必须产出
1. 集成说明写入 `docs/integration.md`
2. 确认入口、依赖、启动方式已就绪
3. 系统可在平台内「启动系统」按钮一键运行

### 禁止
- 仅输出文档而无可运行代码
- 使用 `module_1.py` 等无语义文件名（务必标注真实路径）
"""


class PlatformConstraints:
    """加载并分发平台级约束到智能体执行上下文"""

    def __init__(self):
        self._global_knowledge = load_default_knowledge()
        self._constraint_keys = list(self._global_knowledge.keys())

    @property
    def global_knowledge(self) -> Dict[str, str]:
        return dict(self._global_knowledge)

    @property
    def constraint_keys(self) -> List[str]:
        return list(self._constraint_keys)

    def load_global_constraints(self) -> Dict[str, str]:
        """返回 ISO 29148 / OWASP 等行业标准全文（供 knowledge_registry 注入）"""
        return self.global_knowledge

    def load_project_constraints(self, project_slug: str = "") -> Dict[str, Any]:
        """读取项目 .meta/constraints.json（项目级覆盖/追加）"""
        if not project_slug or ".." in project_slug:
            return {}
        try:
            root = project_manager.get_default_project_manager().get_project_path(project_slug)
        except (FileNotFoundError, ValueError):
            root = project_manager.PROJECTS_ROOT / project_slug
        path = root / ".meta" / "constraints.json"
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (json.JSONDecodeError, OSError) as e:
            log.warning(f"项目约束读取失败 [{project_slug}]: {e}")
            return {}

    def merge_project_knowledge(
        self,
        project_slug: str = "",
    ) -> Dict[str, str]:
        """全局约束 + 项目 constraints.json（overrides 覆盖 / append 追加 / disabled 禁用）"""
        merged = dict(self._global_knowledge)
        cfg = self.load_project_constraints(project_slug)
        if not cfg:
            return merged

        for key in cfg.get("disabled_global") or []:
            merged.pop(key, None)

        for key, content in (cfg.get("overrides") or {}).items():
            if content:
                merged[key] = str(content)

        for key, content in (cfg.get("append") or {}).items():
            if content:
                merged[key] = str(content)

        return merged

    def get_constraints_summary(
        self,
        project_slug: str = "",
    ) -> str:
        """压缩版约束摘要，写入 AgentContext.metadata（含项目级约束说明）"""
        effective_keys = list(self.merge_project_knowledge(project_slug).keys())
        proj_root = ""
        if project_slug:
            try:
                proj_root = str(
                    project_manager.get_default_project_manager().get_project_path(project_slug)
                )
            except (FileNotFoundError, ValueError):
                proj_root = str(project_manager.PROJECTS_ROOT / project_slug)
        parts = [
            "## 平台约束（全局 + 项目级）",
            f"- 项目根目录: {proj_root or project_manager.PROJECTS_ROOT}",
            f"- 全局知识优先级: {'全局行业标准优先' if GLOBAL_KNOWLEDGE_PRIORITY else '项目知识优先'}",
            f"- 生效约束键: {', '.join(effective_keys[:8])}{'…' if len(effective_keys) > 8 else ''}",
            "",
        ]
        if project_slug:
            cfg = self.load_project_constraints(project_slug)
            if cfg.get("overrides") or cfg.get("append"):
                parts.append(f"### 项目 [{project_slug}] 已加载 .meta/constraints.json")
            if cfg.get("disabled_global"):
                parts.append(f"- 已禁用全局键: {', '.join(cfg['disabled_global'])}")
            parts.append("")

        for key in effective_keys[:5]:
            content = self.merge_project_knowledge(project_slug).get(key, "")
            preview = content.strip().split("\n")[0][:80] if content else ""
            parts.append(f"### {key}\n{preview}…")
        summary = "\n".join(parts)
        return summary[:CONSTRAINTS_SUMMARY_MAX_CHARS]

    def build_agent_metadata(
        self,
        project_slug: str = "",
        project_name: str = "",
        stage: str = "",
        project_path: str = "",
    ) -> Dict[str, Any]:
        """构建注入 AgentContext.metadata 的结构化约束"""
        proj_cfg = self.load_project_constraints(project_slug)
        effective = self.merge_project_knowledge(project_slug)
        summary = self.get_constraints_summary(project_slug)
        stage_norm = (stage or "").replace("_refine", "")
        if stage_norm in ("coding", "deploy", "integration"):
            summary = (summary + "\n\n" + RUNNABLE_DELIVERY_CONSTRAINTS)[:CONSTRAINTS_SUMMARY_MAX_CHARS + 800]
        return {
            "platform": "nezha",
            "project_slug": project_slug or "",
            "project_name": project_name or "",
            "project_path": project_path or "",
            "stage": stage or "",
            "global_constraints_applied": list(self._constraint_keys),
            "project_constraints_applied": list(
                set(list((proj_cfg.get("overrides") or {}).keys())
                    + list((proj_cfg.get("append") or {}).keys()))
            ),
            "effective_constraint_keys": list(effective.keys()),
            "global_knowledge_priority": GLOBAL_KNOWLEDGE_PRIORITY,
            "projects_root": str(project_manager.PROJECTS_ROOT.resolve()),
            "constraints_summary": summary,
            "runnable_delivery": stage_norm in ("coding", "deploy", "integration"),
        }

    def merge_knowledge(
        self,
        base_registry: Optional[Dict[str, str]] = None,
        project_slug: str = "",
        stage: str = "",
    ) -> Dict[str, str]:
        """合并全局 + 项目约束到 orchestrator knowledge_registry"""
        merged = self.merge_project_knowledge(project_slug)
        stage_norm = (stage or "").replace("_refine", "")
        if stage_norm in ("coding", "deploy", "integration"):
            merged[RUNNABLE_DELIVERY_KEY] = RUNNABLE_DELIVERY_CONSTRAINTS
        if base_registry:
            merged.update(base_registry)
        return merged

    def get_rag_context(
        self,
        rag_store,
        query: str,
        project_slug: str = "",
        top_k: int = 3,
    ) -> str:
        """按优先级检索 RAG：全局 + 项目级"""
        if not query or not rag_store:
            return ""
        try:
            if project_slug:
                return rag_store.get_context(
                    query, top_k=top_k, project_slug=project_slug,
                    include_global=GLOBAL_KNOWLEDGE_PRIORITY,
                )
            return rag_store.get_context(query, top_k=top_k)
        except Exception as e:
            log.warning(f"RAG 约束检索失败: {e}")
            return ""


# 单例，server / orchestrator 共用
platform_constraints = PlatformConstraints()
