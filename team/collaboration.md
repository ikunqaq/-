# NexaFlow 平台协作与验收流程

## 平台使用流程（用户视角）

```
1. 创建/打开项目   POST /api/projects 或 /bind  →  projects/{slug}/
2. 绑定工作区      前端 WorkspaceManager → project_slug 写入 WebSocket
3. 执行流水线      run_pipeline / run_agent  →  Orchestrator 五阶段落盘
4. 检查交付        文件树浏览 docs/src/tests 或 GET /api/projects/{slug}
5. 启动系统        deploy done 后 POST /run  → 浏览器操作生成 Web 应用
6. 存储管理        工具面板查看占用 · 清理 artifacts / 测试项目
7. 验收            确认落盘完整性、可运行性与存储占用可接受
```

## 项目目录约定

```
projects/{slug}/
├── project.json              # workspace_id, paths, global_constraints_applied
├── docs/
│   ├── requirements.md       # 需求主文档
│   ├── requirements/         # 多节拆分（可选）
│   ├── design.md             # 设计主文档
│   ├── diagrams/*.puml       # PlantUML 架构图
│   ├── modules/*.md          # 模块说明
│   └── architecture/README.md# 架构索引
├── src/                      # coding 阶段代码
├── tests/                    # testing 阶段测试
├── artifacts/{stage}/        # 各阶段原始输出快照
├── knowledge/                # 项目专属 RAG 文档
└── .meta/
    ├── pipeline.json         # 流水线状态
    ├── constraints.json      # 项目级约束（override/append 全局行业标准）
    ├── conversations.json    # 项目记忆索引（摘要）
    ├── history/              # 单条记忆 JSON（{task_id}.json）
    └── chroma/               # 可选项目级 Chroma 子目录
```

## 发布前检查清单

### 核心引擎与 API
- [ ] 符合 `projects/{slug}/` 目录约定
- [ ] 全局约束经 `platform_constraints` 注入，未硬编码重复
- [ ] RAG/记忆检索带 `project_slug` 过滤（项目级隔离）
- [ ] WebSocket / REST 正确传递 `project_slug`
- [ ] 路径沙箱与输入校验无疏漏

### 落盘与知识
- [ ] design 阶段 PlantUML 落盘至 `docs/diagrams/`
- [ ] 模块文档落盘至 `docs/modules/`，索引在 `docs/architecture/README.md`
- [ ] requirements 多节拆分至 `docs/requirements/`（有多节时）
- [ ] 项目知识上传仅存 `projects/{slug}/knowledge/`
- [ ] 记忆写入 `.meta/history/`，检索项目优先、全局补充

### 前端与体验
- [ ] HUD 暗色主题一致
- [ ] 浏览器与 VS Code WebView 视觉与交互对齐

### 测试
- [ ] `pytest tests/` 全过
- [ ] 项目创建 → 流水线落盘 → 文件结构正确
- [ ] PlantUML 落盘与渲染正常

### 交付验收
- [ ] 鲁棒性：异常与边界可接受
- [ ] 美观度：达到企业级专业感
- [ ] 专业度：文档与代码可交付
- [ ] **落盘完整性**：`projects/{slug}/` 下 docs/src/tests 与 pipeline 状态一致
- [ ] **可运行性**：deploy 完成后可「启动系统」并在浏览器操作
- [ ] **存储占用**：artifacts retention 生效，无异常膨胀
