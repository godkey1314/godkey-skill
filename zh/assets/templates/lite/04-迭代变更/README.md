# 迭代变更（动态工作区）

> 本目录以**功能/需求**为单位管理动态迭代，**文件夹本身即状态**，不在文档正文手写状态文字。

## 状态流转

```text
01-待确认/  ──确认方案──▶  02-进行中/  ──同步静态文档 + 门禁通过──▶  99-已归档/
                              │  ▲
                         实验暂停 │  │ 恢复开发
                              ▼  │
                           03-已搁置/
```

## 标准功能包内容

> **单包节律**：一个独立可验需求 = 一个功能包（规模对照 `.godkey.json` `scopeLimits`），归档前须通过 `godkey_gate.py archive` 统一门禁（静态同步 + `qualityGates` + `scopeLimits`）。

- `01-方案.md`：背景目标、蓝图与权威层级对齐、代码摸底、分层方案、依赖收敛与可测性检查及测试要点
- `02-进展.md`：跨会话持续记录的进展、决策、变更前快照与统一门禁验收记录
- `03-测试.md`：测试计划 + 测试报告（含 `qualityGates` 实跑结果与反 Goodhart 自检）
- `04-审查.md`：正交双视角审查报告（视角 A 正确性与契约 + 视角 B 无预设 Diff 盲审）与多轮闭环
- `ops/`：本次迭代专属迁移 SQL、一次性清洗脚本、上线配置与回滚步骤

## 独立代码审查包（`--type review`）

独立代码审查（无关联开发功能包）时使用 `godkey_gate.py new 审查_<主题> --type review --state active --project-root <项目根>`，仅生成 `04-审查.md`，归档时独立校验审查报告并跳过 `qualityGates`（禁止在标准功能包中伪造 review 标记）。

## 小修（Hotfix）

单文件（≤ `scopeLimits.hotfixMaxFiles`，默认 1）、局部根因明确且不涉及架构/设计/DB/部署变更的小 Bug 修复，无需新建功能包目录，推荐运行 `godkey_gate.py hotfix` 登记到 `hotfix记录.md`，并执行 `godkey_gate.py check-sync --mode hotfix --project-root <项目根>` 验收。
