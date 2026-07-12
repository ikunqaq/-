# NexaFlow — 企业软件开发 AI 辅助平台

> 面向企业级应用的全流程智能化软件工程平台 — 从需求到交付的 AI 协同开发

[![Python](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.100+-009688.svg)](https://fastapi.tiangolo.com/)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](./LICENSE)
[![Version](https://img.shields.io/badge/version-2.2.0-brightgreen.svg)](./server.py)

---
https://github.com/ikunqaq/-/blob/main/%E5%BE%AE%E4%BF%A1%E5%9B%BE%E7%89%87_2026-07-12_111649_955.png?raw=true
## 一、平台概览

**NexaFlow** 是一个基于大语言模型的软件工程辅助平台，围绕 "需求分析 → 系统设计 → 代码开发 → 系统测试 → 部署交付" 这条线性开发流水线，提供五个专业智能体协同工作的完整开发环境。

平台以 [Claude Code CLI](https://docs.anthropic.com/en/docs/claude-code) 为推理引擎，通过 FastAPI + WebSocket 构建实时双向通信架构，前端采用现代化暗色主题的浏览器端 UI，并可作为 VS Code 扩展嵌入 IDE 中使用。

### 核心能力一览

```
┌──────────────────────────────────────────────────────────────┐
│  任务输入 → 智能体分流 → Claude Code 推理 → 流式返回结果      │
│                    ↑                ↓                        │
│           领域知识注入          输出可微调 / 保存 / 导出       │
│     (ISO 29148 / OWASP / TOGAF)  架构图实时渲染 (PlantUML → SVG)│
│                    ↑                                         │
│         ChromaDB 向量记忆库 ← 历史记录自动归档 + 语义检索     │
└──────────────────────────────────────────────────────────────┘
```

- **五大智能体**：需求分析、系统设计、代码开发、系统测试、集成部署 — 各自拥有独立的 System Prompt 与输出规范
- **智能体间上下文传递**：上游输出经 LLM 压缩后注入下游智能体，同时从 ChromaDB 语义检索最相关历史记录
- **领域知识注入**：内置 ISO/IEC/IEEE 29148（软件需求工程）、OWASP 安全编码标准、TOGAF 企业架构模式，支持 PDF/Markdown 文档上传与 RAG 检索
- **PlantUML 架构图**：智能体输出的 PlantUML 代码通过本地 Java 引擎渲染为 SVG，可点击放大、缩放拖拽
- **流式输出 + 微调**：结果逐字推送前端，不满意可提交修改意见让智能体重新生成
- **向量记忆**：所有对话历史自动存入 ChromaDB，支持语义搜索和历史回溯
- **项目隔离**：`projects/{slug}/` 独立落盘 docs/src/tests，全局约束 + 项目级覆盖
- **可运行系统交付**：部署交付完成后一键「启动系统」，浏览器直接操作生成的 Web 应用
- **IDE 式工作区**：Activity Bar + 资源管理器 + 主区标签页编辑器（CodeMirror 语法高亮）
- **存储治理**：artifacts 自动 retention、删项目级联清理、工具面板查看占用

---

## 二、系统架构

```
┌────────────────────────────────────────────────────────────────────────┐
│              前端 UI (Browser / VS Code WebView)  v2.2                  │
│  [Activity Bar] │ 侧栏(工作区/文件树/工具) │ 主区(指挥台/编辑器) │ 流水线 │
│   工作区·文件·工具  任务工作区·资源管理器     输入/输出·标签页CodeMirror  5阶段 │
└───────────────────────────────┬────────────────────────────────────────┘
                                │ WebSocket + REST  project_slug 隔离
┌───────────────────────────────▼────────────────────────────────────────┐
│                    FastAPI 后端 (server.py · PLATFORM_VERSION 2.2.0)      │
│  WebSocket │ 项目 API │ 存储治理 │ PlantUML │ ProjectRunner 启动生成系统   │
└───────────────────────────────┬────────────────────────────────────────┘
                                │
        ┌───────────────────────┼───────────────────────┐
        ▼                       ▼                       ▼
┌───────────────┐    ┌─────────────────────┐    ┌──────────────────┐
│ Orchestrator  │    │ ProjectManager      │    │ memory_db /      │
│ 五阶段流水线   │───▶│ projects/{slug}/    │    │ knowledge_db     │
│ ArtifactWriter│    │ docs·src·tests·meta  │    │ ChromaDB 双库     │
└───────┬───────┘    └─────────────────────┘    └──────────────────┘
        │ --system-prompt + stdin
┌───────▼───────────────────────────────────────────────────────────────┐
│              Claude Code CLI (src/core/claude_client.py)                 │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 三、目录结构

```
nexaflow/
├── server.py                          # FastAPI 入口（PLATFORM_VERSION=2.2.0）
├── requirements.txt
├── plantuml-1.2026.6.jar
├── storage_policy.json                # 可选：存储 retention 策略覆盖
├── knowledge_docs/                    # 用户上传文档
├── knowledge_db/                      # 全局 RAG（ChromaDB）
├── memory_db/                         # 对话记忆（ChromaDB，运行时生成）
├── projects/                          # 项目落盘根目录（.gitignore 默认不提交子项目）
│   └── {slug}/                        # docs/ src/ tests/ artifacts/ .meta/
│
├── src/
│   ├── core/
│   │   ├── agent_base.py
│   │   ├── claude_client.py
│   │   ├── orchestrator.py            # 五阶段流水线编排
│   │   ├── project_manager.py         # 项目 CRUD · 沙箱 · pipeline 状态
│   │   ├── artifact_writer.py         # 多文件落盘 · finalize 可运行项目
│   │   ├── project_runner.py          # 启动/停止生成系统子进程
│   │   ├── platform_constraints.py    # 行业标准全局 + 项目约束合并
│   │   └── storage_policy.py          # artifacts retention · 级联清理策略
│   ├── agents/                        # 五大流水线智能体
│   └── knowledge/
│       ├── enterprise_standards.py
│       ├── rag_store.py
│       └── conversation_memory.py
│
├── static/
│   ├── index.html
│   ├── style.css
│   ├── app.js
│   └── js/
│       ├── file-workspace.js          # 资源管理器 + 标签页 CodeMirror 编辑器
│       └── tools/                     # 系统性能监测 · 存储管理
│
├── tests/                             # pytest 回归 + e2e 脚本
└── vscode-extension/
```

---

## 四、五大智能体

### 4.1 需求分析 · `requirements`

| 维度 | 内容 |
|------|------|
| **角色** | 资深企业软件需求分析专家 |
| **遵循规范** | ISO/IEC/IEEE 29148:2018《系统和软件工程 — 生命周期过程 — 需求工程》 |
| **双模式** | `concise` 简洁模式（FR ≤ 8 条） / `detailed` 详细模式（完整需求规格） |
| **输出内容** | 项目概述 + 需求关系图（PlantUML）、功能需求（FR，含验收标准）、非功能需求（NFR，含量化指标）、接口需求、约束条件与风险矩阵 |
| **产物提取** | 自动解析 FR 编号/优先级、NFR 指标 |

### 4.2 系统设计 · `design`

| 维度 | 内容 |
|------|------|
| **角色** | 资深企业软件系统架构师 |
| **遵循规范** | TOGAF 企业架构框架 + 微服务/云原生架构模式 |
| **输出内容** | 架构概述 + 架构总览图、分层设计（逻辑/物理）、模块详细设计（含组件图/类图/部署图）、数据架构（含 ER 图）、通信架构（含时序图）、安全架构（含 OWASP 对照）、技术选型对比 |
| **图产出** | ≥ 4 张多维度 PlantUML 架构图（总览·组件·部署·数据·时序·安全） |

### 4.3 代码开发 · `coding`

| 维度 | 内容 |
|------|------|
| **角色** | 资深企业软件高级工程师 |
| **遵循规范** | OWASP Top 10 安全编码规范 + CWE Top 25 |
| **输出内容** | 代码组件关系图（PlantUML）、分层目录结构、核心模块实现、接口契约、安全措施检查清单（逐条对照 OWASP）、错误处理策略、性能分析 |
| **安全要点** | 输入验证、SQL 注入防护、XSS 防护、CSRF 防护、日志审计 |

### 4.4 系统测试 · `testing`

| 维度 | 内容 |
|------|------|
| **角色** | 企业软件测试工程师 |
| **输出内容** | 测试场景图（PlantUML 活动图/状态机）、测试策略（单元·集成·系统·验收）、测试用例表格（含优先级·覆盖 FR·安全测试项）、安全测试要点、验收标准检查清单 |

### 4.5 集成部署 · `integration`

| 维度 | 内容 |
|------|------|
| **角色** | 企业软件 DevOps/持续交付工程师 |
| **输出内容** | 部署架构图（PlantUML）、集成策略与分阶段计划、接口验证清单（含数据格式·协议·安全认证）、部署方案（CI/CD Pipeline·Docker·回滚·备份）、交付检查清单 |

---

## 五、智能体间通信与上下文传递

### 5.1 流水线上下文传递

「执行全流程」模式下，各阶段自动传递上下文：

```
需求分析 ──→ LLM 压缩 ──→ 系统设计 ──→ LLM 压缩 ──→ 代码开发 ──→ LLM 压缩 ──→ 系统测试 ──→ LLM 压缩 ──→ 集成部署
    │                          │                          │                          │
    └── ChromaDB ──────────────┴── ChromaDB ──────────────┴── ChromaDB ──────────────┘
                        每条结果自动存档，语义检索 top-2 注入下阶段
```

- **压缩策略**：上游完整输出（可能数万字）先经 LLM 压缩为 ≤600 字的精简参考资料，避免上下文膨胀
- **记忆注入**：每个智能体执行前自动从 ChromaDB 搜索 top-2 最相关历史记录，与压缩后的上游上下文合并注入
- **用户输入优先**：系统指令明确要求「若参考内容与用户诉求冲突，以用户输入为准」

### 5.2 向量记忆引擎

| 特性 | 说明 |
|------|------|
| **存储** | ChromaDB `conversation_history` collection，持久化到 `memory_db/` |
| **嵌入** | 自研中文 2-gram + TF-IDF 向量化（零外部依赖，开箱即用） |
| **检索** | `query()` 语义相似度搜索；`get_recent()` 时间倒序获取最新记录 |
| **上下文生成** | `get_context_for_agent()` 自动搜索指定智能体的 top-k 相关历史 |
| **兜底** | ChromaDB 不可用时自动降级为 JSON 文件存储 |

### 5.3 手动保存

输出结果旁的 **💾 保存** 按钮可将当前结果手动存入向量记忆库，保存后立即刷新历史记录列表。

---

## 六、领域知识系统

### 6.1 预置企业软件标准

系统启动时自动注入三条领域知识：

1. **ISO/IEC/IEEE 29148:2018** — 软件需求工程标准（利益相关者需求定义 · 系统需求分析 · 需求验证与确认）
2. **OWASP Top 10 + CWE Top 25** — 企业软件安全编码规范（注入防护 · 认证安全 · 敏感数据保护 · 访问控制 · 日志监控）
3. **企业架构模式** — TOGAF 分层架构 · 微服务架构 · 事件驱动架构 · 云原生部署模式

### 6.2 手动知识注入

在「领域知识」Tab 中可随时添加自定义知识（`标识 + 内容`），注入后自动附加到所有智能体的 System Prompt 中。

### 6.3 文档上传与 RAG 检索

支持上传 `.txt` / `.md` / `.json` / `.pdf` / `.py` / `.docx` 等格式文件：

```
文件上传 → 保存到 knowledge_docs/ → 文本分块（500 字/块，100 字重叠）
         → 中文 2-gram TF-IDF 向量化 → 索引到 ChromaDB enterprise_knowledge collection
```

- 在「领域知识」Tab 可**查看 / 删除**已上传文档
- 点击文档即可在输出区查看完整内容
- RAG 搜索接口支持语义相似度检索，搜索结果可一键注入为智能体知识

---

## 七、PlantUML 架构图渲染

### 7.1 渲染机制

平台内置**本地 PlantUML 渲染引擎**，无需任何网络依赖：

```
智能体输出中含 PlantUML 代码
        │
        ▼
前端 Markdown 解析 → 提取 ```plantuml 和 @startuml 块
        │
        ▼
Base64 + URL 编码 → GET /api/plantuml/svg?q=...
        │
        ▼
server.py 解码 → Java -jar plantuml.jar -tsvg -pipe → SVG 响应
        │
        ▼
前端 <img> 显示 ── 点击 → 全屏灯箱（缩放·拖拽·键盘控制）
```

### 7.2 灯箱操作

| 操作 | 快捷键 |
|------|--------|
| 打开灯箱 | 点击架构图 |
| 放大 / 缩小 | 滚轮 或 `+`/`-` |
| 重置缩放 | `0` 或 ↺ 按钮 |
| 拖拽平移 | 鼠标左键拖拽 |
| 关闭 | `Esc` 或 ✕ 按钮 |

### 7.3 容错机制

- PlantUML 返回非零退出码但已生成有效 SVG 时正常返回（不误判为失败）
- 混合图类型（actor + component + package）首次失败时自动补 `allowmixing` 重试
- 渲染超时阈值 45s，超时返回明确错误信息

---

## 八、启动与使用

### 8.1 环境要求

| 组件 | 版本要求 | 说明 |
|------|---------|------|
| Python | ≥ 3.10 | 运行 FastAPI 后端（推荐 3.11） |
| Node.js | ≥ 16 | Claude Code CLI 运行环境 |
| Claude Code | `npm install -g @anthropic-ai/claude-code` | LLM 推理引擎（流水线必需） |
| Java | JDK 8+ | PlantUML 架构图本地渲染（**仓库未含内置 JRE**） |
| 操作系统 | Windows / macOS / Linux | 全平台支持 |

> **说明**：仓库已包含 `plantuml-1.2026.6.jar`；`jdk/`、`memory_db/`、`knowledge_db/`、`projects/` 下用户项目等**不会**随 Git 提交，Fork 后需按下面步骤自行准备。

---

### 8.2 Fork / 克隆后首次部署

#### 步骤 1：获取代码

```bash
git clone https://github.com/<你的用户名>/nexaflow.git
cd nexaflow
```

#### 步骤 2：创建 Python 虚拟环境（强烈推荐）

**Windows（PowerShell）：**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -U pip setuptools wheel
pip install -r requirements.txt
```

**macOS / Linux：**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -U pip setuptools wheel
pip install -r requirements.txt
```

`requirements.txt` 主要依赖：`fastapi`、`uvicorn`、`websockets`、`chromadb`、`httpx`、`psutil`、`pytest` 等。

#### 步骤 3：安装 Node.js 与 Claude Code CLI

1. 安装 [Node.js](https://nodejs.org/)（LTS，≥ 16）
2. 全局安装 Claude Code：

```bash
npm install -g @anthropic-ai/claude-code
claude --version
```

3. **完成 Claude 登录与 API 配置**（仅首次）：

```bash
claude
```

按提示登录；或在 `%APPDATA%\Claude\settings.json`（Windows）中配置 `env.ANTHROPIC_API_KEY` 等变量。  
平台通过子进程调用 `claude` 命令，**未配置时流水线无法调用 LLM**。

验证 CLI 是否可用：

```bash
claude -p "hello" --output-format text
```

#### 步骤 4：安装 Java（PlantUML 渲染）

架构图渲染需要本机 Java，**仓库内没有 `jdk/` 目录**。

1. 安装 [JDK 8+](https://adoptium.net/) 或 Oracle JDK  
2. 确认命令行可用：

```bash
java -version
```

3. （可选）将 JDK 解压到项目根目录的 `jdk/`，平台会优先使用 `jdk/bin/java.exe`（该目录已在 `.gitignore` 中，不会提交）。

#### 步骤 5：初始化运行时目录

首次启动前，以下目录会自动创建；也可手动保证 `projects/` 存在：

```bash
# 仓库已含 projects/.gitkeep 与空 .registry.json
# 以下目录启动后自动生成，无需提交 Git：
#   memory_db/     对话记忆（ChromaDB）
#   knowledge_db/  全局 RAG（若上传知识）
#   projects/<slug>/  用户项目落盘
```

#### 步骤 6：启动服务

**Windows 快捷方式：**

```bat
start.bat
```

（后台启动 `server.py` 并打开浏览器）

**手动启动（所有平台）：**

```bash
# 确保虚拟环境已激活
python server.py
```

启动成功后：

| 地址 | 说明 |
|------|------|
| http://127.0.0.1:8080 | Web 界面 |
| ws://127.0.0.1:8080/ws | WebSocket 实时通信 |

#### 步骤 7：健康检查

```bash
curl http://127.0.0.1:8080/api/health
```

正常应返回 `"status": "ok"`、`"version": "2.2.0"`，且 `plantuml.java_ok` 为 true（需 Java 可用）。

---

### 8.3 依赖问题排查

| 现象 | 可能原因 | 处理办法 |
|------|----------|----------|
| `pip install` 失败 / ChromaDB 报错 | Python 版本过低或缺少编译环境 | 使用 Python 3.10+；Windows 可安装 [VS Build Tools](https://visualstudio.microsoft.com/visual-cpp-build-tools/) |
| `claude: command not found` | 未安装 CLI 或未加入 PATH | `npm install -g @anthropic-ai/claude-code`；重启终端；Windows 检查 `%APPDATA%\npm` 是否在 PATH |
| 流水线执行无输出 / 报错 | Claude 未登录或 API Key 无效 | 运行 `claude` 完成登录；检查 `settings.json` 中 `ANTHROPIC_API_KEY` |
| 架构图不显示 / PlantUML 失败 | 未安装 Java | 安装 JDK 并确保 `java -version` 可用 |
| `8080` 端口占用 | 旧进程未退出 | 结束占用进程或修改 `server.py` 末尾 `port=8080` |
| 打开项目列表出现测试项目名 | 本地 `.registry.json` 被 pytest 污染 | 清空 `projects/.registry.json` 为 `{"projects":{}}` 并重启服务 |
| 生成系统「启动」后无响应 | 子项目缺 `fastapi`/`uvicorn` | 在项目目录执行 `pip install -r requirements.txt` |

**运行自动化测试（可选）：**

```bash
python -m pytest tests/ -q
```

---

### 8.4 典型使用流程

1. **新建或打开项目**：侧栏「任务工作区」右上角 `+` 新建，或文件夹图标打开已有项目（支持 `projects/` 列表或指定本地路径 bind）
2. **输入需求**：在指挥台输入项目描述，按 **Enter** 执行当前阶段（**Ctrl+Enter** 换行）
3. **执行流水线**：逐阶段执行或 WebSocket `run_pipeline` 一键跑完全流程
4. **查看落盘**：左侧「文件」图标 → 资源管理器浏览 `docs/` `src/` `tests/`，点击文件在主区标签页编辑（CodeMirror 高亮，`Ctrl+S` 保存）
5. **部署交付**：五阶段完成后，右侧流水线出现 **「启动系统」**（仅 `deploy` 阶段 done 后显示）
6. **操作生成系统**：点击启动 → 浏览器新标签打开生成应用的 Web UI，可直接增删查等业务操作
7. **存储管理**：左侧「工具」→「存储管理」查看占用，按需清理 artifacts 或过期测试项目

### 8.5 高级用法

- **工作区管理**：多工作区 Tab、关闭当前工作区、命令面板（Ctrl+K）新建/打开项目
- **流水线阶段历史**：点击流水线阶段，右侧显示该阶段智能体产出（不含落盘杂项）
- **自由对话**：指挥台「自由对话」直接与 Claude Code 对话
- **全流程执行**：WebSocket `run_pipeline` + `project_slug` 自动五阶段落盘
- **VS Code 集成**：`vscode-extension/` WebView 与浏览器 UI 功能对齐

---

## 九、API 接口

### REST API

| 方法 | 路径 | 说明 |
|------|------|------|
| `GET` | `/` | Web 界面入口 |
| `GET` | `/api/health` | 健康检查（含 `version`: 2.2.0） |
| `GET` | `/api/system/metrics` | CPU/内存占用 |
| **项目** | | |
| `POST` | `/api/projects` | 创建项目 |
| `POST` | `/api/projects/bind` | 绑定外部目录为项目 |
| `GET` | `/api/projects` | 列出全部项目 |
| `GET` | `/api/projects/{slug}` | 项目详情与 pipeline |
| `DELETE` | `/api/projects/{slug}?force=true` | 删除项目（级联清 memory） |
| `GET` | `/api/projects/{slug}/tree` | 目录树（docs/src/tests） |
| `GET` | `/api/projects/{slug}/files` | 读文件（路径沙箱） |
| `PUT` | `/api/projects/{slug}/files` | 写文件 |
| `GET` | `/api/projects/{slug}/constraints` | 项目约束 |
| `GET` | `/api/projects/{slug}/last-run` | 最近执行结果 |
| `POST` | `/api/projects/{slug}/pytest` | 运行项目测试 |
| `POST` | `/api/projects/{slug}/run` | 启动生成系统（需 deploy done） |
| `POST` | `/api/projects/{slug}/stop` | 停止生成系统 |
| `GET` | `/api/projects/{slug}/run-status` | 运行状态与 URL |
| `DELETE` | `/api/projects/{slug}/history/{task_id}` | 删除单条历史（级联） |
| **存储治理** | | |
| `GET` | `/api/storage/summary` | 全局存储占用 |
| `GET` | `/api/projects/{slug}/storage` | 项目分项占用 |
| `POST` | `/api/projects/{slug}/storage/prune` | 执行 artifacts retention |
| `POST` | `/api/projects/{slug}/storage/cleanup` | 可选清理 artifacts/history/memory |
| `POST` | `/api/storage/prune-ephemeral` | 清理过期 stress/e2e 测试项目 |
| **知识 / RAG / 图** | | |
| `POST` | `/api/knowledge/upload` | 上传知识文档 |
| `GET` | `/api/knowledge/docs` | 列出文档 |
| `DELETE` | `/api/knowledge/docs/{id}` | 删除文档（同步 Chroma） |
| `GET` | `/api/knowledge/docs/{id}/content` | 文档内容 |
| `POST` | `/api/rag/search` | RAG 语义搜索 |
| `POST` | `/api/rag/index` | 索引文本 |
| `GET` | `/api/rag/stats` | RAG 统计 |
| `POST` | `/api/rag/clear` | 清空 RAG |
| `GET` | `/api/plantuml/svg?q={base64}` | PlantUML → SVG |
| `POST` | `/api/plantuml/render` | PlantUML 渲染 |

### WebSocket 消息协议

**客户端 → 服务端：**

```jsonc
{ "command": "run_agent",     "agent": "requirements", "input": "需求描述", "detail": "detailed" }
{ "command": "refine_agent",  "agent": "requirements", "original_output": "...", "feedback": "修改建议" }
{ "command": "run_pipeline",  "input": "需求描述", "project_slug": "项目slug" }
{ "command": "chat",          "content": "对话内容" }
{ "command": "inject_knowledge", "key": "OWASP_Top10", "content": "知识正文" }
{ "command": "save_history",  "agent": "requirements", "output": "输出全文", "project_slug": "项目slug" }
{ "command": "delete_history","task_id": "TASK-xxx", "project_slug": "项目slug" }
{ "command": "get_state",     "project_slug": "项目slug" }
{ "command": "cancel" }
{ "command": "ping" }
```

**服务端 → 客户端：**

```jsonc
{ "type": "connected",        "agents": [...], "knowledge_keys": [...] }
{ "type": "agent_started",    "agent": "requirements" }
{ "type": "agent_stream",     "agent": "requirements", "chunk": "增量文本" }
{ "type": "agent_result",     "agent": "requirements", "status": "done", "output": "...", "artifacts": {...} }
{ "type": "orchestrator_event","event_type": "stage_start/stage_end", "stage": "...", "agent": "..." }
{ "type": "pipeline_complete","results": [...] }
{ "type": "chat_reply",       "content": "..." }
{ "type": "chat_typing" }
{ "type": "state",            "agents": {...}, "history": [...], "knowledge_keys": [...] }
{ "type": "history_saved",    "history": [...] }
{ "type": "history_deleted",  "task_id": "..." }
{ "type": "knowledge_injected","key": "..." }
{ "type": "cancelled" }
{ "type": "pong" }
```

---

## 十、技术栈

| 层级 | 技术选型 |
|------|---------|
| **前端 UI** | 原生 HTML5 / CSS3 / JavaScript（零框架），暗色主题，CSS 网格 |
| **实时通信** | WebSocket（FastAPI `WebSocket`），指数退避自动重连 |
| **后端框架** | Python FastAPI + uvicorn，异步非阻塞 |
| **AI 推理** | Claude Code CLI — `--output-format stream-json` + `--system-prompt` + stdin 传 prompt |
| **流式输出** | 增量解析 `content_block_delta` JSON 事件，前端逐字渲染 Markdown |
| **向量数据库** | ChromaDB PersistentClient — 双库（`knowledge_db` + `memory_db`）独立管理 |
| **嵌入模型** | 自研中文 2-gram TF-IDF（128 维向量，零外部依赖） |
| **架构图渲染** | PlantUML 1.2026.6 — 本地 Java 渲染 SVG（离线可用） |
| **VS Code 集成** | Extension API + WebView Panel |
| **代码编辑** | CodeMirror 5（CDN）+ 暗色主题 `nezhacm` |
| **生成系统运行** | `ProjectRunner` 子进程 uvicorn，端口沙箱 9100–9199 |

---

## 十一、版本历史

| 版本 | 日期 | 关键变更 |
|------|------|---------|
| **v2.2** | 2026-06 | **项目隔离** `projects/{slug}/`；**IDE 式 UI**（文件树·标签页编辑器）；**工作区**管理；**启动系统**（deploy 后运行生成 Web 应用）；**存储治理**；PlantUML 灯箱；Enter 执行 |
| **v2.1** | 2026-06 | 对话记忆 ChromaDB；Claude CLI `--system-prompt` + stdin；Markdown 表格修复 |
| **v2.0** | 2026-06 | 五大智能体 + Orchestrator + RAG + WebSocket + 暗色主题前端 |

---

## 十二、贡献指南

欢迎贡献！请查看 [CONTRIBUTING.md](./CONTRIBUTING.md) 了解详细的贡献流程。

### 快速开始

1. Fork 本项目
2. 创建特性分支 (`git checkout -b feature/amazing-feature`)
3. 提交更改 (`git commit -m 'Add some amazing feature'`)
4. 推送到分支 (`git push origin feature/amazing-feature`)
5. 创建 Pull Request

### 开发环境设置

```bash
# 克隆并安装依赖
git clone https://github.com/<your-username>/nexaflow.git
cd nexaflow
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 运行测试
python -m pytest tests/ -q

# 启动开发服务器
python server.py
```

---

## 十三、许可证

本项目基于 MIT 许可证开源。详见 [LICENSE](./LICENSE) 文件。
