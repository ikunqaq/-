# 贡献指南 / Contributing Guide

感谢你对 NexaFlow 企业软件开发 AI 辅助平台的关注！我们欢迎社区的任何贡献。

## 行为准则

请以专业和尊重的态度参与本项目讨论。我们致力于营造一个开放友好的开源社区环境。

## 如何贡献

### 报告 Bug

1. 在 [GitHub Issues](../../issues) 中搜索是否已有类似问题
2. 如果没有，创建一个新 Issue，包含以下信息：
   - 清晰的标题和描述
   - 复现步骤
   - 预期行为 vs 实际行为
   - 运行环境（操作系统、Python 版本、Node.js 版本等）
   - 相关日志输出

### 提出功能建议

1. 在 [GitHub Issues](../../issues) 中搜索是否已有类似建议
2. 创建新 Issue，描述：
   - 功能的使用场景
   - 期望的行为
   - 为什么这个功能对你有用

### 提交代码

1. **Fork** 本项目
2. 创建你的特性分支：
   ```bash
   git checkout -b feature/amazing-feature
   ```
3. 确保代码风格一致，遵循现有代码模式
4. 运行测试确保无回归：
   ```bash
   python -m pytest tests/ -q
   ```
5. 提交你的更改：
   ```bash
   git commit -m 'feat: add amazing feature'
   ```
6. 推送到分支：
   ```bash
   git push origin feature/amazing-feature
   ```
7. 创建 **Pull Request**

### Commit 规范

我们推荐使用 [Conventional Commits](https://www.conventionalcommits.org/) 规范：

- `feat:` — 新功能
- `fix:` — Bug 修复
- `docs:` — 文档更新
- `style:` — 代码风格调整（不影响功能）
- `refactor:` — 代码重构
- `test:` — 测试相关
- `chore:` — 构建/工具/依赖更新

### PR 审核流程

1. 确保 PR 目标明确，变更尽量聚焦
2. PR 描述中说明改了什么、为什么改
3. 所有 CI 检查通过
4. 至少一位维护者审核通过
5. 合并采用 Squash Merge

## 开发环境

见 [README.md](./README.md#八启动与使用) 中的详细说明。

## 项目架构

详细架构请参阅：
- [README.md](./README.md) — 项目概览
- [AGENTS.md](./AGENTS.md) — 开发团队与模块映射
- [team/platform-architecture.md](./team/platform-architecture.md) — 完整逻辑架构与数据流

## 联系方式

如有问题，请通过 GitHub Issues 联系我们。
