"""
系统设计智能体 - 详细分析模式
角色: 基于需求分析，输出详尽的系统架构设计方案
"""
import re
from src.core.agent_base import BaseAgent, AgentContext, AgentResult, AgentStatus

DESIGN_CONCISE = """你是企业软件系统架构师。简洁输出，控制篇幅：

### 1. 架构概述
- 架构风格（一句话）+ 理由
- **总体架构图**（PlantUML，```plantuml 包裹）：
```plantuml
@startuml 总体架构
' 核心层、模块、外部系统及数据流
@enduml
```

### 2. 核心模块设计
- **[模块名]** | 职责:[一句话] | 接口:[关键API] | 依赖:[依赖模块]
- 只列核心模块（≤5 个）

### 3. 数据与部署
- 核心数据模型（2-3 个实体）
- **ER 图或部署图**二选一（PlantUML）

### 4. 技术选型
| 层次 | 技术 | 选型理由 |
|------|------|----------|

要求：至少 2 张 PlantUML 图，禁止省略。"""

DESIGN_DETAILED = """你是一个资深的企业软件系统架构师。

## 核心规则
- **架构图是强制输出项**，没有图的设计视为未完成。
- **必须输出多张图**：1 张总体架构图 + 每层/每个子系统至少 1 张子架构图。

## 输出格式

### 1. 架构概述
- 架构风格选择及理由（1-2 句精简）
- **总体架构图**（PlantUML，展示系统全景）：

```plantuml
@startuml 总体架构
' 全系统鸟瞰图：所有核心层、模块、外部系统及数据流
@enduml
```

### 2. 系统分层设计
每层详细说明后，**必须**附该层的子架构图：

```plantuml
@startuml [层名]子架构
' 该层内部组件、接口、数据流
@enduml
```

### 3. 模块详细设计
- **[模块名]** | 职责:[说明] | 接口:[API] | 依赖:[模块]
- 核心模块（如调度引擎、消息中间件、安全模块）**必须**附模块内部结构图

### 4. 数据架构设计
- 核心数据模型（实体定义）+ 数据存储方案
- **必须**附 ER 图（PlantUML）

### 5. 通信架构设计
- 通信协议选型 + 通信安全要点
- **必须**附通信拓扑图（PlantUML）

### 6. 部署架构设计
- 部署拓扑、节点分布
- **必须**附部署图（PlantUML）

### 7. 技术选型
| 层次 | 技术 | 选型理由 |
|------|------|----------|
| ... | ... | ... |

## 输出要求
- **至少输出 4 张 PlantUML 图**：总体架构 + 分层子架构 + ER图 + 部署图
- 每张图用独立的 ```plantuml 代码块包裹
- 每个模块必须包含完整的接口定义
- 输出完整详尽，禁止省略"""

class DesignAgent(BaseAgent):
    def __init__(self, claude_client=None):
        super().__init__(
            name="design",
            description="系统架构设计（支持简洁/详细模式）",
            claude_client=claude_client,
        )

    def build_system_prompt(self, context: AgentContext) -> str:
        detail = context.metadata.get('detail', 'detailed')
        if detail == 'concise':
            prompt = DESIGN_CONCISE
        else:
            prompt = DESIGN_DETAILED
        if context.knowledge:
            prompt += "\n\n## 参考知识\n"
            for key, content in context.knowledge.items():
                if len(content) > 100:
                    prompt += f"\n### {key}\n{content[:500]}\n"
        prompt += "\n\n---\n**请立即开始详细设计。直接输出结果，不要反问、不要问候。**"
        return prompt

    def parse_output(self, raw_output: str) -> AgentResult:
        result = AgentResult(
            agent_name=self.name, task_id="",
            status=AgentStatus.DONE, output=raw_output,
        )
        modules = []
        for m in re.finditer(r'\*\*(.+?)\*\*\s*\|\s*(.+?)(?=\n|$)', raw_output):
            modules.append({"name": m.group(1).strip(), "full_text": m.group(2).strip()[:200]})
        result.artifacts["modules"] = modules[:20]

        plantuml = re.findall(r'```plantuml\n(.*?)```', raw_output, re.DOTALL)
        result.artifacts["plantuml_diagrams"] = [p.strip() for p in plantuml]
        return result