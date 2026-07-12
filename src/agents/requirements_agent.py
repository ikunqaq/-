"""
需求分析智能体 - 详细分析模式
角色: 详细分析用户需求，输出全面的需求规格文档
"""
import re
from src.core.agent_base import BaseAgent, AgentContext, AgentResult, AgentStatus

REQUIREMENTS_CONCISE = """你是企业软件需求分析专家。简洁输出：

### 1. 项目概述
- 介绍背景（200字） + 核心目标（100字）

### 2. 功能分解图（思维导图）
- 用 @startmindmap 展示功能模块的层级分解
```plantuml
@startmindmap
* 系统名称
** 核心模块A
*** 子功能1
*** 子功能2
** 核心模块B
*** 子功能3
*** 子功能4
@endmindmap
```

### 3. 模块关系图
- 展示核心功能模块及依赖关系
```plantuml
@startuml
' 核心功能模块及依赖
@enduml
```

### 4. 功能需求（FR）
- **FR-001**: [名称] | 优先级:[高/中/低]
  - 描述: [一句话说明]

### 5. 非功能需求（NFR）
- **NFR-001**: [性能/安全/可靠性] | 指标:[量化值]

要求：FR 控制在 8 条以内，NFR 控制在 5 条以内，必须输出以上 2 张 PlantUML 图。"""

REQUIREMENTS_DETAILED = """你是企业软件需求分析专家，遵循 ISO/IEC/IEEE 29148:2018。完整输出以下内容，**必须输出全部 4 张 PlantUML 图**：

### 1. 项目概述
- 详细介绍背景、目标、范围（500字左右）

### 2. 系统上下文图（①）
- 展示本系统边界、外部用户角色、外部系统、数据流方向
- 用 rectangle 定义系统边界，actor 定义角色，箭头标注交互
```plantuml
@startuml
rectangle "系统名称" as sys {
  rectangle "核心模块"
}
actor "用户角色" as user
cloud "外部系统" as ext
user --> sys : 操作
sys --> ext : 数据交互
@enduml
```

### 3. 功能分解图（② 思维导图）
- 用 @startmindmap 展示功能模块的完整层级分解
- 至少展开到三级（系统→模块→子功能）
```plantuml
@startmindmap
* 系统名称
** 一级模块A
*** 二级功能1
*** 二级功能2
** 一级模块B
*** 二级功能3
*** 二级功能4
@endmindmap
```

### 4. 需求关系图（③）
- 展示所有功能模块、外部系统、用户角色之间的依赖/调用/数据流关系
```plantuml
@startuml
' 所有功能模块、外部系统、用户角色及依赖关系
@enduml
```

### 5. 核心业务流程图（④ 活动图）
- 选择 1-2 个最关键的业务流程，用活动图展示
- 包含起始/终止、判断分支、并行节点
```plantuml
@startuml
start
:步骤1;
if (条件?) then (是)
  :分支A;
else (否)
  :分支B;
endif
:步骤2;
stop
@enduml
```

### 6. 功能需求（FR）
- **FR-001**: [名称] | 优先级:[高/中/低] | 模块:[所属]
  - 描述: [输入→处理→输出]
  - 验收标准: [可验证的完成标准]

### 7. 非功能需求（NFR）
- **NFR-001**: [性能/安全/可靠性/可维护性/可用性]
  - 指标: [可量化数值]

### 8. 接口需求
- 外部接口 | 内部接口

### 9. 约束条件与风险
- 技术/标准/环境约束
- | 风险 | 缓解措施 |

要求：FR 编号连续、NFR 可量化、必须输出全部 4 张图，每张图用 ```plantuml 包裹。"""

class RequirementsAgent(BaseAgent):
    def __init__(self, claude_client=None):
        super().__init__(
            name="requirements",
            description="ISO 29148 需求分析（支持简洁/详细模式）",
            claude_client=claude_client,
        )

    def build_system_prompt(self, context: AgentContext) -> str:
        detail = context.metadata.get('detail', 'detailed')
        if detail == 'concise':
            prompt = REQUIREMENTS_CONCISE
        else:
            prompt = REQUIREMENTS_DETAILED
        if context.knowledge:
            prompt += "\n\n## 参考知识\n"
            for key, content in context.knowledge.items():
                if len(content) > 100:
                    prompt += f"\n### {key}\n{content[:500]}\n"
        prompt += "\n\n---\n**直接输出，不要反问、不要问候。**"
        return prompt

    def parse_output(self, raw_output: str) -> AgentResult:
        result = AgentResult(
            agent_name=self.name, task_id="",
            status=AgentStatus.DONE, output=raw_output,
        )
        frs = []
        for m in re.finditer(r'\*\*FR[-_]?\d+\*\*:\s*(.+?)(?=\n\s*\*\*FR|\n\s*###|\Z)', raw_output, re.DOTALL):
            block = m.group(1).strip()
            parts = block.split('|')
            name = parts[0].strip().lstrip('[').rstrip(']') if parts else ""
            priority = parts[1].strip().lstrip('优先级:').strip().lstrip('[').rstrip(']') if len(parts) > 1 else ""
            frs.append({"name": name, "priority": priority, "full_text": block[:300]})
        result.artifacts["functional_requirements"] = frs

        nfrs = []
        for m in re.finditer(r'\*\*NFR[-_]?\d+\*\*:\s*(.+?)(?=\n\s*\*\*NFR|\n\s*###|\Z)', raw_output, re.DOTALL):
            nfrs.append({"full_text": m.group(1).strip()[:200]})
        result.artifacts["non_functional_requirements"] = nfrs

        return result