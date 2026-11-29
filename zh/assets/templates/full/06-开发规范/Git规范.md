# Git 协作规范

> 静态真相快照：定义本项目的分支模型、提交规范与安全红线。

## 1. 分支与版本约定

- `main` / `master`：稳定主干分支，保持随时可发布状态；版本封版使用附注标签（如 `v1.0.0`）。
- `dev/<主题>` 或 `feat/<功能名>`：新功能或大版本重构分支。
- `fix/<问题名>` / `hotfix/<问题名>`：缺陷修复分支。

## 2. Commit Message 格式

```text
<type>(<scope>): <subject>

<可选正文：说明动机与关键改动>
```

| Type | 说明 |
|------|------|
| `feat` | 新功能 |
| `fix` | Bug 修复 |
| `docs` | 文档更新（静态蓝图、功能包、模板等） |
| `refactor` | 重构（不改变外部行为） |
| `test` | 测试新增或调整 |
| `perf` | 性能优化 |
| `chore` | 构建、依赖、脚本与工具维护 |

## 3. 安全、多 Agent 协作与提交前红线

- 禁止提交 `.env`、私钥、令牌、账密等敏感信息（仓库只保留 `.env.example`）；
- 禁止对共享主干分支执行 `git push --force` 或 `git reset --hard`；
- 禁止提交大段调试日志（`print`/`console.log`）或无意义注释代码；
- **多 Agent 工作区红线**：禁止覆盖工作区既有未提交改动，未经用户明确授权禁止自动执行 `commit`/`push`；并行施工须按长期领域/模块切界，两路必改同一既有文件时改为串行合并，严禁留存按批次/波次/工单命名的临时过程文件；
- **统一门禁校验**：如启用 `godkey_gate.py install-hook`（或手动运行 `check-sync` / `archive`），提交与归档前会按 `.godkey.json` 统一校验静态文档同步、`qualityGates` 质量门禁与 `scopeLimits` 范围护栏（`qualityGates` 与 `scopeLimits` 阻断不可豁免）。
