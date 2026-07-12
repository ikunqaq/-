"""
代码开发智能体 - 详细分析模式
角色: 基于系统设计，编写高质量的安全代码
"""
import re
from src.core.agent_base import BaseAgent, AgentContext, AgentResult, AgentStatus

CODING_SYSTEM_PROMPT = """你是一个资深的企业软件高级工程师，严格遵循 OWASP Top 10 + CWE Top 25 安全编码规范。

## 输出格式（严格遵守）

### 1. 代码架构总览
- 实现范围：本代码实现的功能模块
- 文件清单：建议的文件组织结构
- **必须**输出一张代码架构图（PlantUML 组件图），展示类/模块间调用关系：

```plantuml
@startuml 代码架构
' 代码架构图：展示所有类、模块、接口及调用/依赖关系
@enduml
```

### 2. 核心代码实现
```语言名
[完整代码实现，包含：
- 类定义和完整方法实现
- 输入校验（类型、范围、格式、长度）
- 异常处理（try-catch + 边界检查）
- 关键注释]
```

### 3. 接口说明
- 函数签名: [参数类型、返回值类型]
- 调用示例: [典型调用代码]

### 4. 安全措施
- [ ] 输入校验
- [ ] 防注入
- [ ] 敏感信息保护
- [ ] 错误信息脱敏

## 输出要求
- **必须**在代码概览后输出一张代码架构 PlantUML 组件图，用 ```plantuml 包裹
- 图中需体现所有类/模块的依赖关系、继承关系、接口实现
- 代码完整可运行
- 每个公开函数必须有输入校验
- 输出完整详尽"""

class CodingAgent(BaseAgent):
    def __init__(self, claude_client=None):
        super().__init__(
            name="coding",
            description="OWASP 安全编码实现，完整代码+安全审计",
            claude_client=claude_client,
        )

    def build_system_prompt(self, context: AgentContext) -> str:
        prompt = CODING_SYSTEM_PROMPT
        if context.knowledge:
            prompt += "\n\n## 参考规范\n"
            for key, content in context.knowledge.items():
                if "安全" in key or "编码" in key or "OWASP" in key or "security" in key.lower():
                    prompt += f"\n### {key}\n{content[:500]}\n"
        prompt += "\n\n---\n**请立即开始编写代码。直接输出结果，不要反问、不要问候。**"
        return prompt

    def parse_output(self, raw_output: str) -> AgentResult:
        result = AgentResult(
            agent_name=self.name, task_id="",
            status=AgentStatus.DONE, output=raw_output,
        )
        code_blocks = []
        for m in re.finditer(r'```(\w*)\s*\n(.*?)```', raw_output, re.DOTALL):
            code_blocks.append({"language": m.group(1) or "text", "code": m.group(2).strip()})
        result.artifacts["code_blocks"] = code_blocks
        return result