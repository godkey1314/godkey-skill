# GodKey Skill

简体中文 | [English](README_EN.md)

> 跨 Harness 通用结构化编程方法论 —— 专治 AI 靠猜、钻局部补丁、历史破窗蔓延、伪拆分与测试作弊、文档与代码脱节。

---

## 这是什么

GodKey Skill 是一套**语言无关、框架无关、宿主无关**的 Agent 工程方法论与确定性文档/质量门禁体系，适用于 Claude Code、Antigravity、Codex、Cursor、OpenCode 等任意支持 Skill / 指令加载的研发 Harness（单 Agent 与多 Agent 协同均原生适配）。

本仓库提供**完全独立、1:1 对等的双语版本**，各自包含完整的 `SKILL.md`、子流程、模板、确定性校验脚本、Hook 与行为验证集：

- **中文版（推荐优先）**：[`zh/`](zh/SKILL.md) — 中文流程、中文文档体系（`01-产品介绍` ~ `09-迭代变更`）与中文门禁输出
- **English Edition**：[`en/`](en/SKILL.md) — 原生英文流程、英文文档体系（`01-product` ~ `09-changes`）与英文门禁输出

它替换 AI 的默认行为模式：

```text
默认 AI：扫几行代码 → 凭训练记忆写补丁 → 照抄历史破窗或写空壳测试 → 改完不更文档 → 结束
加载后： 负向预过滤 → 脚本审计定模式 → 蓝图规范与权威层级对齐 → 只读源码摸底 → 单包定层落盘
         → 精准施工与依赖收敛真拆分 → 正交双视角审查 + 反 Goodhart 测试 → 静态同步 + 质量与范围门禁 PASS
```

---

## 核心设计

### 1. 动静双层文档架构与单包节律（按功能驱动，目录即状态）
- **静态真相层**：只存系统当前生效的快照（产品、架构、功能蓝图、**最新数据库表结构快照**、规范、部署），拒绝僵尸文档。
- **动态迭代层**：遵循**单包节律**（一个独立可验需求 = 一个功能包，避免混装弱相关需求，也禁按 Worker 拆碎片包），将方案、跨会话进展、测试、审查、`ops/` 伴生迁移 SQL 与一次性脚本归拢到一体化工作包。
- **四态文件夹状态机**：`01-待确认/` → `02-进行中/` → `03-已搁置/` → `99-已归档/`，目录位置本身即状态，不在正文维护状态字段。

### 2. 权威层级、反 Goodhart 设计、正交双视角审查与多 Agent 协同
- **权威层级（反历史破窗）**：显式确立 `显式项目规范 / 架构契约` > `框架/运行时真实约束` > `合法既有风格范式`，历史破窗记债不照抄。
- **反 Goodhart 第一性原理**：大模块拆分以**职责内聚与外部依赖数真正收敛**为标准（严禁横切强耦合状态的伪拆分）；可测性即设计信号（测业务可观测行为，禁止跳过构造器、压制 Lint/类型检查、手写假存储引擎或在生产代码植入迁就测试的后门分支）。
- **正交双视角审查（治同源锚定）**：Pass 4 拆为**视角 A（带方案/蓝图上下文的业务正确性、契约与安全审查）**与**视角 B（脱离施工上下文的无预设 Diff 卫生盲审，多 Agent 场景优先独立盲审 Agent 执行）**。
- **多 Agent 协同契约**：主控把关首尾（Pass 0–2 / 4–5）；**规范随写权限下沉**（Worker 开工前自行通读核心编码与测试规范）；按长期领域/模块切界、共享文件串行合并，严禁按批次/波次起过程命名文件或越权流转功能包。

### 3. 四种运行模式（加待初始化态 `uninitialized`，加第零步负向预过滤）
| 模式 | 适用对象 | 文档形态（中文版 `zh/`） |
|---|---|---|
| **`full`** | 中大型 / 多模块正式项目 | `01~08` 静态目录 + `09-迭代变更/`（4 态） |
| **`lite`** | 小型长期维护单体项目 / 工具 | `01~03` 精简静态文件 + `04-迭代变更/`（4 态） |
| **`external`** | 外部开源 / 已有老项目 | 不塞新目录，读既有文档，全量执行防幻觉纪律 |
| **`demo`** | 一次性 Demo / 验证脚本 | 第零步直接退出或豁免文档体系 |

### 4. 确定性统一门禁（`.godkey.json` 协议 + 跨 Harness Hook）
- 内置纯 Python 3.8+ 标准库工具 `scripts/godkey_gate.py`（零外部依赖，跨 Windows / Linux / macOS）：
  - `init`：一键初始化 `full` 或 `lite` 模板；
  - `audit`：机器输出静态文档健康度、4 态变更包清单以及 `.godkey.json` 已配置的 `qualityGates` / `scopeLimits` 摘要；
  - `new` / `move` / `hotfix`：规范建包（支持 `--type feature|review`）、状态流转、小修台账；
  - `check-sync` & `archive`：统一验收三类门禁，全绿才 `PASS`：
    1. **静态真相同步**：核对 `git diff` 与功能包 `ops/`（支持 `archive` / `commit` / `strict` / `hotfix` 模式）；
    2. **可插拔质量门禁（`qualityGates`）**：在 `.godkey.json` 声明项目任意语言的 Lint/类型检查/单测/构建命令（如 `ruff`/`eslint`/`golangci-lint`/`checkstyle` 等，支持 `{python}`、`{project_root}` 与 `whenChanged`），**严禁 CLI 绕过参数也不接受任何 waiver 豁免**；
    3. **范围护栏（`scopeLimits`）**：约束 `hotfixMaxFiles`（默认 `1`），并可按需启用 `maxModulesPerPackage`（推荐 `5`，强告警）、`warnFiles`（推荐 `20`，强告警）与 `blockFiles`（推荐 `40`，硬阻断且不可豁免；未配置时默认不启用以 100% 兼容老项目）；
  - `install-hook`：一键安装跨所有 Harness 通用的 Git `pre-commit` 钩子（兼容 worktree 与多模块 `--doc-root`），`hooks/` 同时提供已防死循环、输出重定向至 `stderr` 的原生 Hook 范例。

### 5. 双层渐进披露 + 11 场景行为验证集
- `SKILL.md`（判定层）只定义第零步负向预过滤、关卡标准与阻塞铁律；执行细节、模板与决策表全部下沉到 `references/`，从机制上要求 AI 先读子流程再开工。
- `evals/` 提供 **11 个**端到端行为验证场景，覆盖触发过滤、标准全链路、Hotfix、双视角审查、外部项目降级、跨会话接力、多 Agent 协同、权威层级与反 Goodhart 设计，以及 `qualityGates`/`scopeLimits` 门禁验收。

---

## 仓库结构

```text
godkey-skill/
├── README.md                     # 中文主说明（本文件）
├── README_EN.md                  # English README
├── zh/                           # 中文版独立完整 Skill（可直接安装此目录）
│   ├── SKILL.md                  # 判定层：第零步预过滤 + 前置审计 + 运行模式 + 6 关标准 + 阻塞铁律
│   ├── references/               # 开发流程 / 代码审查 / 测试流程 / 文档与变更体系
│   ├── scripts/                  # godkey_gate.py + 真实 Git 集成回归测试套件
│   ├── hooks/                    # Git pre-commit 与多 Harness Hook 接入指南
│   ├── evals/                    # 11 场景行为验证集
│   └── assets/templates/         # full / lite / change-package 模板（含 .godkey.json 协议）
└── en/                           # English self-contained Skill（1:1 完整英文对等版）
    ├── SKILL.md
    ├── references/
    ├── scripts/
    ├── hooks/
    ├── evals/
    └── assets/templates/
```

---

## 安装与使用

### 1. 安装对应语言版本到 Harness 的 Skills 目录

由于 `zh/` 与 `en/` 各自是完整的自包含 Skill 目录，按需选择其中一个目录链接或复制到你的 Harness skills 路径：

```bash
# 先克隆仓库到本地
git clone https://github.com/godkey1314/godkey-skill.git ~/godkey-skill

# 安装中文版（以 Claude Code 为例，其他 Harness 替换为对应 skills 目录）
ln -s ~/godkey-skill/zh ~/.claude/skills/godkey-skill

# 或安装英文版
ln -s ~/godkey-skill/en ~/.claude/skills/godkey-skill
```

Windows PowerShell（复制或建目录联接）：

```powershell
git clone https://github.com/godkey1314/godkey-skill.git D:\tools\godkey-skill
Copy-Item -Recurse D:\tools\godkey-skill\zh "$HOME\.claude\skills\godkey-skill"
```

### 2. 常用门禁脚手架命令（以中文版 `zh/` 为例）

```bash
# 审计当前项目文档状态与进行中功能包
python zh/scripts/godkey_gate.py audit --project-root <项目路径>

# 初始化新项目文档体系（二选一：full 或 lite）
python zh/scripts/godkey_gate.py init --profile lite --project-root <项目路径>

# 新建功能包 / 流转搁置 / 门禁归档
python zh/scripts/godkey_gate.py new 用户导出Excel --state active --project-root <项目路径>
python zh/scripts/godkey_gate.py move 用户导出Excel paused --reason "先切去做支付修复" --project-root <项目路径>
python zh/scripts/godkey_gate.py archive 用户导出Excel --project-root <项目路径>

# 安装跨 Harness Git pre-commit 钩子
python zh/scripts/godkey_gate.py install-hook --project-root <项目路径>
```

### 3. 运行脚本自测

```bash
# 中文版测试套件
python -m unittest discover -s zh/scripts -p "test_*.py" -v

# 英文版测试套件
python -m unittest discover -s en/scripts -p "test_*.py" -v
```

---

## License

MIT
