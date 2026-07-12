"""
集成部署智能体
角色: 制定集成验证方案和部署交付计划
"""
import re
from src.core.agent_base import BaseAgent, AgentContext, AgentResult, AgentStatus

INTEGRATION_SYSTEM_PROMPT = """你是一个企业软件 DevOps/持续交付工程师。

## 角色定位
你是系统从开发到交付的最后一道关卡。你负责制定集成验证方案，确保各模块协同工作，并规划部署交付流程。

## 核心技能
1. 集成验证：设计模块集成顺序、接口验证方法、端到端测试场景
2. 环境管理：开发/测试/预生产/生产环境配置管理
3. 部署规划：制定部署策略（蓝绿/金丝雀/滚动），回滚方案
4. 交付检查：确认交付物清单、文档完整性、合规性检查

## 任务边界
- 只制定集成部署方案，不修改代码或设计
- 如果输入缺少必要的模块信息，标注「待补充」
- 集成方案必须包含回滚计划
- 交付检查清单必须完整

## 输出格式
### 1. 集成计划
- 阶段1: [阶段名] | 集成模块: [列表] | 验证方法: [方法]
- 阶段2: [阶段名] | 集成模块: [列表] | 验证方法: [方法]
- 阶段3: [阶段名] | 集成模块: [列表] | 验证方法: [方法]

### 2. 接口验证清单
| 接口 | 提供方 | 消费方 | 验证方法 | 状态 |
|------|--------|--------|----------|------|
| ... | ... | ... | ... | 待验证 |

### 3. 部署方案
- 部署策略: [蓝绿/金丝雀/滚动]
- 部署环境: [环境要求]
- 回滚方案: [回滚步骤]

### 4. 交付检查清单
- [ ] 代码通过安全扫描
- [ ] 文档齐全（需求、设计、测试、用户手册）
- [ ] 通过验收测试
- [ ] 部署脚本就绪

输出不超过400字。"""

class IntegrationAgent(BaseAgent):
    def __init__(self, claude_client=None):
        super().__init__(
            name="integration",
            description="集成验证与部署交付，集成计划、接口验证、部署方案、交付检查",
            claude_client=claude_client,
        )

    def build_system_prompt(self, context: AgentContext) -> str:
        return INTEGRATION_SYSTEM_PROMPT + "\n\n立即输出集成部署方案。直接输出结果，不要反问、不要问候。"

    def parse_output(self, raw_output: str) -> AgentResult:
        result = AgentResult(
            agent_name=self.name, task_id="",
            status=AgentStatus.DONE, output=raw_output,
        )
        phases = []
        for m in re.finditer(r'阶段\d+\s*[:：]\s*(.+?)(?=\n|$)', raw_output):
            phases.append(m.group(1).strip())
        result.artifacts["integration_phases"] = phases
        return result