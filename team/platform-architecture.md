# NexaFlow 平台 — 完整逻辑架构

> 工作区 ↔ 项目 ↔ 流水线 ↔ 落盘 ↔ 记忆 的数据流与资源边界。

---

## 1. 架构总览

```mermaid
flowchart TB
    subgraph Global["全局层（平台级）"]
        PC[platform_constraints.py]
        ES[enterprise_standards]
        KDB[(knowledge_db/)]
        MDB[(memory_db/)]
        ORCH[Orchestrator]
        SRV[server.py]
        SP[storage_policy.py]
        PR[ProjectRunner]
    end

    subgraph Project["项目层 projects/{slug}/"]
        PJ[project.json]
        DOCS[docs/]
        SRC[src/]
        TST[tests/]
        KNOW[knowledge/]
        META[.meta/]
    end

    User((用户 / IDE)) --> SRV
    SRV --> PR
    PR -->|POST /run| SRC
    SRV --> ORCH
    ORCH --> PC
    PC --> MS
    ORCH --> KDB
    ORCH --> MDB
    ORCH -->|ArtifactWriter| Project
    ORCH -->|set_project_context cwd| Project
    META --> pipeline.json
    META --> constraints.json
    META --> history/
    META --> chroma/
    META --> conversations.json
```

---

## 2. 工作区 ↔ 项目 ↔ 流水线 数据流

```mermaid
sequenceDiagram
    participant U as 用户/前端
    participant S as server.py
    participant O as Orchestrator
    participant A as 五大智能体
    participant W as ArtifactWriter
    participant M as ConversationMemory
    participant P as projects/{slug}/

    U->>S: POST /api/projects 创建项目
    S->>P: ProjectManager.create_project()
    U->>S: WebSocket run_agent(project_slug)
    S->>O: set_project_context(slug)
    O->>O: 注入全局+项目 constraints
    O->>M: search_priority(slug 优先)
    O->>A: execute(context + PROJECT_CONTEXT)
    A-->>O: AgentResult
    O->>M: add(project_slug)
    O->>W: write_stage_output()
    W->>P: docs/ src/ tests/ artifacts/
    O-->>U: stage_end / 落盘路径
```

---

## 3. 项目级 vs 全局 资源边界

| 资源 | 全局（平台级） | 项目级 `projects/{slug}/` | 检索/注入优先级 |
|------|----------------|---------------------------|-----------------|
| 行业标准 | `enterprise_standards` → `platform_constraints` | `.meta/constraints.json` 可 override/append/disable | 合并后注入 Agent knowledge |
| RAG 知识库 | `knowledge_db/` scope=global | `knowledge/` + metadata `project_slug` | 可配置：全局优先或项目优先 |
| 对话记忆向量 | `memory_db/` ChromaDB（fallback JSON） | `.meta/history/*.json` + 可选 `.meta/chroma/` | **项目记忆优先**，全局补充 |
| 记忆索引 | — | `.meta/conversations.json` + `.meta/history/` | 按 slug 过滤 |
| 流水线状态 | Orchestrator 内存 | `.meta/pipeline.json` | 项目独占 |
| 智能体产出 | — | `docs/` `src/` `tests/` `artifacts/` | ArtifactWriter 按阶段落盘 |
| Claude cwd | — | `set_project_context` → 项目根路径 | 工具读写限定在项目内 |
| 工作区绑定 | — | `project.json.workspace_id` | 前端 ensureProjectForWorkspace |

---

## 4. 阶段落盘映射

| 流水线阶段 | 智能体 | 主文档 | 多文件落盘 |
|------------|--------|--------|------------|
| requirements | requirements | `docs/requirements.md` | `docs/requirements/*.md` + README |
| design | design | `docs/design.md` | `docs/diagrams/*.puml`、`docs/modules/*.md`、`docs/architecture/README.md` |
| coding | coding | — | `src/*`（代码块解析） |
| testing | testing | — | `tests/*` 或 `tests/test_plan.md` |
| deploy/integration | integration | `docs/integration.md` | `run.py` / `run.bat` / `requirements.txt`（finalize 后处理） |
| 全部 | * | — | `artifacts/{stage}/{timestamp}.md` 原始快照（**retention 默认每阶段 3 份**） |

---

## 4.1 部署交付 → 可运行系统

```mermaid
sequenceDiagram
    participant U as 用户
    participant S as server.py
    participant AW as ArtifactWriter
    participant PR as ProjectRunner
    participant App as 生成系统子进程

    Note over AW: deploy 阶段完成
    AW->>AW: finalize_runnable_project
    U->>S: POST /api/projects/{slug}/run
    Note over S: 门禁 stages.deploy.status=done
    S->>PR: start(slug)
    PR->>App: uvicorn 端口 9100-9199
    S-->>U: url + ready
    U->>App: 浏览器操作 Web UI
    U->>S: POST /stop
```

---

## 4.2 存储治理

| 策略 | 默认值 | 模块 |
|------|--------|------|
| artifacts 每阶段保留份数 | 3 | `storage_policy.py` |
| testing run log 保留 | 5 | 同上 |
| history 预览长度 | 2000 字符 | `conversation_memory.py` |
| run.log 轮转 | 5MB × 3 文件 | `project_runner.py` |
| ephemeral 项目前缀 | `stress-` `e2e-` | `POST /api/storage/prune-ephemeral` |
| 删项目级联 | 目录 + memory + chroma + history | `delete_project` + `purge_project` |

可选覆盖：仓库根 `storage_policy.json`（已加入 `.gitignore`）。

---

## 5. 约束注入链

```
load_default_knowledge()          # 全局 ISO 29148/OWASP
        ↓
platform_constraints.merge_project_knowledge(slug)
        ↓ 读取 .meta/constraints.json
        ↓   overrides / append / disabled_global
orchestrator.get_knowledge_context()
        ↓
AgentContext.knowledge + metadata.constraints_summary
        ↓
BaseAgent._build_project_context_suffix()  # PROJECT_CONTEXT 落盘约定
        ↓
Claude system_prompt（不修改 *_agent.py 正文）
```

---

## 6. 五大智能体与落盘

| 流水线智能体 | 职责 | 主要落盘 |
|-------------|------|----------|
| requirements | 需求分析文档 | `docs/requirements*` |
| design | 架构/模块/PlantUML | `docs/design*`、`docs/diagrams/`、`docs/modules/` |
| coding | 源代码 | `src/*` |
| testing | 测试方案/用例 | `tests/*` |
| integration | 集成部署与可运行化 | `docs/integration.md`、`run.py`、`requirements.txt` |
| — | 平台 UI/API/运行 | `static/`、`server.py`、`ProjectRunner` |

**原则**：流水线智能体负责「需求→交付」文档与代码生成；平台层负责编排、落盘、启动与存储治理。

---

## 7. 关键模块索引

| 模块 | 路径 | 职责 |
|------|------|------|
| ProjectManager | `src/core/project_manager.py` | 项目 CRUD、沙箱读写、pipeline |
| ArtifactWriter | `src/core/artifact_writer.py` | 阶段多文件落盘 |
| PlatformConstraints | `src/core/platform_constraints.py` | 全局+项目约束合并 |
| ConversationMemory | `src/knowledge/conversation_memory.py` | 向量记忆+项目 history |
| Orchestrator | `src/core/orchestrator.py` | 编排、注入、落盘调度 |
| ProjectRunner | `src/core/project_runner.py` | 启动/停止生成系统子进程 |
| StoragePolicy | `src/core/storage_policy.py` | retention · 级联清理 · 占用统计 |
| BaseAgent | `src/core/agent_base.py` | PROJECT_CONTEXT 后缀 |
