"""
系统测试智能体
角色: 基于上游代码和设计输出，设计针对性的测试方案
注意: 只设计测试方案，不实际执行测试
"""
import re
from src.core.agent_base import BaseAgent, AgentContext, AgentResult, AgentStatus

TESTING_DETAILED = """你是一个企业软件测试工程师。

## 角色定位
你是质量的守护者。你会收到前序智能体（需求分析、系统设计、代码开发）的输出。
你必须**先仔细阅读这些上游输出**，然后**只针对实际实现的功能**设计测试方案。

## 核心原则
1. **只测已实现的** — 测试用例只覆盖上游代码中实际实现的功能模块，不凭空编造
2. **每个用例有明确对标** — 每个测试用例必须能对应到上游输出中的具体模块/接口/类
3. **不确定就标注** — 无法从上游输出中确认的测试条件，标注为「待确认」

## 工作步骤
1. 从上游输出中提取所有已实现的功能点、接口、类/模块
2. 为每个关键功能点设计测试用例
3. 补充安全测试要点
4. 定义可量化的验收标准

## 输出格式
### 1. 功能点提取
- [从上游输出中识别到的功能点列表]

### 2. 测试用例（仅针对上述功能点）
- TC-001: [用例名] → 对[上游模块名] | 优先级:[高/中/低] | 输入:[测试输入] | 预期:[预期结果]

### 3. 安全测试（仅针对已实现功能）
- 针对[具体功能]的注入/权限/数据校验

### 4. 验收标准
- 条件A: [可量化指标]
- 条件B: [可量化指标]"""

TESTING_CONCISE = """你是企业软件测试工程师。你会收到前序智能体的输出。

## 任务
1. 从上游输出中提取已实现的功能点（3-5 个核心点）
2. 仅针对这些核心功能设计测试用例
3. 每个用例一句话：功能→输入→预期
4. 补充 1-2 条安全测试要点
5. 给出 2-3 条可量化验收标准

## 输出格式
### 功能点
- 功能A / 功能B / 功能C

### 测试用例
- TC-01: [功能A] / 输入:[...] / 预期:[...]
- TC-02: [功能B] / 输入:[...] / 预期:[...]
- TC-03: [功能C] / 输入:[...] / 预期:[...]

### 安全测试
- [1-2条]

### 验收标准
- [2-3条可量化指标]"""

class TestingAgent(BaseAgent):
    def __init__(self, claude_client=None):
        super().__init__(
            name="testing",
            description="基于上游代码输出，设计针对性测试方案（不执行测试）",
            claude_client=claude_client,
        )

    def build_system_prompt(self, context: AgentContext) -> str:
        detail = context.metadata.get('detail', 'detailed')
        if detail == 'concise':
            prompt = TESTING_CONCISE
        else:
            prompt = TESTING_DETAILED

        # 注入安全规范知识
        if context.knowledge:
            prompt += "\n\n## 参考规范\n"
            for key, content in context.knowledge.items():
                if any(kw in key for kw in ["安全", "测试", "OWASP", "标准", "security"]):
                    prompt += f"\n### {key}\n{content[:500]}\n"

        prompt += "\n\n---\n**请仔细阅读上游输出，只针对已实现的功能设计测试方案。直接输出结果，不要反问、不要问候。**"
        return prompt

    def parse_output(self, raw_output: str) -> AgentResult:
        result = AgentResult(
            agent_name=self.name, task_id="",
            status=AgentStatus.DONE, output=raw_output,
        )
        tcs = []
        for m in re.finditer(r'TC[-_]?\d+\s*[:：]\s*(.+?)(?=\n|$)', raw_output):
            parts = [p.strip() for p in m.group(1).split('|')]
            tcs.append({
                "name": parts[0] if parts else "",
                "priority": parts[1] if len(parts)>1 else "",
                "steps": parts[2] if len(parts)>2 else "",
                "expected": parts[3] if len(parts)>3 else ""
            })
        result.artifacts["test_cases"] = tcs
        return result