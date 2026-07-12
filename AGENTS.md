# NexaFlow 企业软件开发 AI 辅助平台 — 开发团队

> 本文件定义 Cursor IDE 中可识别、可协作的 7 人开发团队，与运行时五大流水线智能体（requirements / design / coding / testing / integration）及 **ProjectManager 项目隔离层** 互补：流水线智能体负责「需求→交付」的文档与方案生成；本团队负责**项目源码、前端 UI、架构演进与质量把关**的实际开发工作。

---

## 平台架构：全局层 vs 项目层

```
┌─────────────────────────────────────────────────────────────────┐
│                        全局层（平台级）                           │
│  platform_constraints.py  — ISO 29148/OWASP 行业标准约束          │
│  enterprise_standards     — 预置领域知识 → knowledge_registry    │
│  RAGKnowledgeStore        — 全局知识库 (scope=global)            │
│  ConversationMemory       — ChromaDB 向量记忆（项目优先，全局补充）│
│  Orchestrator             — 五阶段流水线编排 + 约束/RAG 注入       │
│  ProjectRunner            — 部署后启动生成系统子进程                  │
│  storage_policy           — artifacts retention · 级联删除           │
│  server.py                — FastAPI / WebSocket / REST API (v2.2.0) │
└───────────────────────────────┬─────────────────────────────────┘
                                │ 全局约束注入 + slug 隔离
┌───────────────────────────────▼─────────────────────────────────┐
│                   项目层 projects/{slug}/                       │
│  project.json             — workspace_id, paths, constraints    │
│  docs/                    — requirements, design, diagrams, modules│
│  src/ tests/ artifacts/   — 代码、测试、阶段原始输出              │
│  knowledge/               — 项目专属 RAG 文档（metadata filter）  │
│  .meta/                   — pipeline, constraints, history, chroma│
└─────────────────────────────────────────────────────────────────┘
```

**原则**：全局行业标准与平台配置对所有项目生效；代码、文档、记忆、项目 RAG 严格按 `project_slug` 隔离。

---

## 平台能力清单（工作区 ↔ 项目 ↔ 流水线 ↔ 落盘 ↔ 记忆）

完整数据流与边界表见 **`team/platform-architecture.md`**。

```mermaid
flowchart LR
    WS[IDE 工作区] -->|ensureProject| SLUG[project_slug]
    SLUG --> ORCH[Orchestrator]
    ORCH --> CTX[全局约束 + 项目 constraints.json]
    ORCH --> MEM[记忆: 项目优先 / 全局补充]
    ORCH --> AGT[五大智能体 + PROJECT_CONTEXT]
    AGT --> AW[ArtifactWriter]
    AW --> DISK[projects/slug/docs src tests]
    AW --> RUN[finalize → run.py]
    MEM --> HIST[.meta/history + chroma]
    DISK --> PR[ProjectRunner 启动系统]
```

**用户可见能力（v2.2）**：IDE 式文件编辑 · 工作区新建/打开/关闭 · 部署后「启动系统」· 工具「存储管理」

### 运行时五大智能体 vs 开发团队七角色

| 维度 | 五大流水线智能体 | 七人开发团队 |
|------|------------------|--------------|
| 运行环境 | 服务端 Orchestrator 调度 | Cursor IDE 协作 |
| 职责 | 需求→设计→编码→测试→集成交付文档 | 平台源码、UI、架构、测试、终审 |
| 产出 | `projects/{slug}/` 落盘文件 | 仓库 `src/` `static/` `tests/` 等 |
| 约束 | 经 orchestrator 注入，不改 prompt 正文 | 遵守 AGENTS.md 与 `.cursor/rules/` |
| 质量 | 用户验收 + R01 BOSS 落盘检查 | 审查链 R06→R07→R02→R01 |

### 项目级 vs 全局 资源边界

| 资源 | 全局 | 项目级 | 说明 |
|------|------|--------|------|
| 行业标准 | `enterprise_standards` | `.meta/constraints.json` | overrides/append/disabled |
| RAG | `knowledge_db/` | `knowledge/` | metadata `project_slug` |
| 记忆 | `memory_db/` | `.meta/history/` `.meta/chroma/` | 检索项目优先 |
| 编排状态 | Orchestrator | `.meta/pipeline.json` | 五阶段进度 |
| 代码/文档 | — | `docs/` `src/` `tests/` | ArtifactWriter |

---

## 团队总览

| 编号 | 角色 | 代号 | 汇报关系 | 核心职责 |
|------|------|------|----------|----------|
| R01 | 产品质量评估师 | `quality-assessor` | 向用户汇报；终审全员产出 | 鲁棒性、美观度、专业度综合评估（BOSS） |
| R02 | 系统架构师 | `system-architect` | 向 BOSS 汇报架构决策 | 系统架构定义、模块边界、全局/项目层划分 |
| R03 | 代码编写师 1 | `coder-1` | 向架构师汇报；接受 BOSS 终审 | 核心引擎、编排、项目 API、智能体注册 |
| R04 | 代码编写师 2 | `coder-2` | 向架构师汇报；接受 BOSS 终审 | 知识库、RAG、记忆、落盘扩展、VS Code 扩展 |
| R05 | 前端设计师 | `frontend-designer` | 向架构师、美学师汇报 | 前端页面与 WebView 交互开发 |
| R06 | 美学设计师 | `aesthetic-designer` | 向 BOSS 汇报视觉质量 | 美学规范、HUD 主题与视觉一致性 |
| R07 | 系统测试师 | `system-tester` | 向 BOSS、架构师汇报 | 测试策略、用例执行与缺陷报告 |

---

## 7 角色与平台模块映射

| 角色 | 运行时智能体 | 平台模块 | 目录归属 |
|------|-------------|----------|----------|
| R01 BOSS | 全部（终审） | 评估 `projects/{slug}/` 落盘完整性 | 无代码目录 |
| R02 架构师 | requirements → design | `platform_constraints`, `orchestrator`, `project_manager` 边界 | 架构文档、README |
| R03 编码1 | coding / integration 调度 | `src/core/`（含 `project_runner`）, `server.py` 路由 | core, agents, server |
| R04 编码2 | design/requirements 落盘 | `artifact_writer`, `storage_policy`, `rag_store`, `conversation_memory` | knowledge, artifact |
| R05 前端 | 全部（UI 触发） | `static/`, `file-workspace.js`, 工具面板, WebSocket | static, webview |
| R06 美学 | — | 暗色主题、CSS 变量 | `**/*.css` |
| R07 测试 | testing | pytest、项目结构、PlantUML 落盘验证 | `tests/` |

---

## 协作关系图

```
                    ┌─────────────┐
                    │  用户 / 产品  │
                    └──────┬──────┘
                           │ 需求与验收
                    ┌──────▼──────┐
                    │ R01 BOSS    │◄──── 终审：质量 + 项目落盘完整性
                    │ 产品质量评估师 │
                    └──────┬──────┘
           ┌───────────────┼───────────────┐
           │               │               │
    ┌──────▼──────┐  ┌──────▼──────┐  ┌─────▼─────┐
    │ R02 架构师  │  │ R06 美学师  │  │ R07 测试师 │
    └──────┬──────┘  └──────┬──────┘  └─────┬─────┘
           │                │               │
    ┌──────┼────────┐       │         审查全部交付物
    │      │        │       │
┌───▼──┐ ┌─▼──┐ ┌───▼───┐  │
│ R03  │ │R04 │ │ R05   │──┘ 美学审查 UI
│编码1 │ │编码2│ │前端   │
└──────┘ └────┘ └───────┘
 core/   knowledge/  static/
 agents/ artifact/   vscode-extension/
 server  rag/memory
```

**审查链**：R03/R04/R05 实现 → R06 审查视觉 → R07 审查功能与测试 → R02 审查架构一致性 → R01 终审放行（含项目落盘检查）。

---

## 角色详情

### R01 产品质量评估师（BOSS）— `quality-assessor`

**做什么**
- 从用户视角评估软件整体鲁棒性、界面美观度、交互专业度
- **验证项目级交付物是否落盘**：`projects/{slug}/docs/`、`src/`、`tests/`、`.meta/pipeline.json`
- 主持里程碑评审，给出放行 / 返工 / 阻塞结论

**不做**：不直接编写业务代码；不替代架构师做技术选型细节

**对应规则**：`.cursor/rules/r01-quality-assessor.mdc`

---

### R02 系统架构师 — `system-architect`

**做什么**
- 定义全局层 vs 项目层边界：`ProjectManager`、`PlatformConstraints`、`Orchestrator`
- 评审 WebSocket 协议、AgentContext 数据流、RAG/记忆 slug 隔离策略
- 维护 `projects/{slug}/` 目录约定与 `project.json` 契约

**对应规则**：`.cursor/rules/r02-system-architect.mdc`

---

### R03 代码编写师 1 — `coder-1`

**做什么**
- `src/core/`（orchestrator、claude_client、project_manager、platform_constraints）
- `src/agents/` 五大智能体注册（**不修改 SYSTEM_PROMPT 大段正文**）
- `server.py` 核心路由、WebSocket、projects API

**不做**：`src/knowledge/` RAG/记忆实现（R04）；CSS/HUD（R05/R06）

**对应规则**：`.cursor/rules/r03-coder-1.mdc`

---

### R04 代码编写师 2 — `coder-2`

**做什么**
- `src/knowledge/`（RAG、conversation_memory、enterprise_standards）
- `src/core/artifact_writer.py` 多文件落盘（PlantUML、模块文档）
- `vscode-extension/src/`；项目级知识上传与 metadata filter

**不做**：orchestrator 核心调度逻辑（R03）；WebView 布局（R05）

**对应规则**：`.cursor/rules/r04-coder-2.mdc`

---

### R05 前端设计师 — `frontend-designer`

**做什么**
- `static/`、`vscode-extension/webview/` HTML/JS
- 传递 `project_slug` 至 WebSocket / 知识上传 API
- 流水线 UI、PlantUML 灯箱、项目切换

**对应规则**：`.cursor/rules/r05-frontend-designer.mdc`

---

### R06 美学设计师 — `aesthetic-designer`

**做什么**：现代暗色主题；审查全部用户可见界面

**对应规则**：`.cursor/rules/r06-aesthetic-designer.mdc`

---

### R07 系统测试师 — `system-tester`

**做什么**
- pytest 全量回归；项目结构、PlantUML 落盘、slug 隔离测试
- WebSocket 端到端、OWASP 安全要点检查

**对应规则**：`.cursor/rules/r07-system-tester.mdc`

---

## 与运行时五大智能体的关系

| 流水线智能体 | 落盘路径 | 开发团队承接方 |
|--------------|----------|----------------|
| requirements | `docs/requirements.md` + `docs/requirements/*.md` | R02 架构；R04 落盘；R01 验收 |
| design | `docs/design.md` + `docs/diagrams/*.puml` + `docs/modules/*.md` | R02 架构；R04 落盘 |
| coding | `src/*` | R03 引擎；R01 验收 |
| testing | `tests/*` | R07 测试 |
| integration | `docs/integration.md` | R03/R04 集成；R07 验证 |

---

## 激活方式

1. **自然语言**：「以系统架构师身份审查项目隔离」「让 BOSS 检查 projects/ 落盘」
2. **规则自动关联**：编辑对应目录时 `.cursor/rules/` 按 glob 注入
3. **显式引用**：`@AGENTS.md` 或 `@.cursor/rules/r03-coder-1.mdc`
4. **多角色串行**：架构 → 实现 → 美学 → 测试 → BOSS

---

## 文件索引

```
AGENTS.md                              # 本文件 — 团队总册
team/collaboration.md                  # 协作流程与检查清单
team/platform-architecture.md          # 平台完整逻辑架构与数据流
src/core/platform_constraints.py       # 全局 + 项目约束层
src/core/project_manager.py            # 项目隔离
src/core/artifact_writer.py            # 多文件落盘 · finalize 可运行项目
src/core/project_runner.py             # 启动/停止生成系统
src/core/storage_policy.py             # 存储 retention 与清理
src/core/agent_base.py                 # PROJECT_CONTEXT 后缀注入
static/js/file-workspace.js            # 资源管理器 + 标签页编辑器
.cursor/rules/00-team-overview.mdc     # 全局团队约定
.cursor/rules/r01-quality-assessor.mdc … r07-system-tester.mdc
```
