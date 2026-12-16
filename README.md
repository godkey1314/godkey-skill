# GodKey Skill

简体中文 | [English](README_EN.md)

> 跨 Harness 通用结构化编程方法论 —— 专治 AI 靠猜、单上下文偷懒漂移、看样本凑补丁、历史破窗蔓延、伪拆分与测试作弊、报喜藏忧及文档与代码脱节。

---

## 这是什么

GodKey Skill 是一套**语言无关、框架无关、宿主无关**的 Agent 工程方法论与确定性文档/质量门禁体系，适用于 Claude Code、Antigravity、Codex、Cursor、OpenCode 等任意支持 Skill / 指令加载的研发 Harness（单 Agent 与多 Agent 协同均原生适配）。

本仓库提供**完全独立、1:1 对等的双语版本**，各自包含完整的 `SKILL.md`、子流程、模板、确定性校验脚本、Hook 与行为验证集：

- **中文版（推荐优先）**：[`zh/`](zh/SKILL.md) — 中文流程、中文文档体系（`01-产品介绍` ~ `09-迭代变更`）与中文门禁输出
- **English Edition**：[`en/`](en/SKILL.md) — 原生英文流程、英文文档体系（`01-product` ~ `09-changes`）与英文门禁输出

在进入**正式工程施工或代码审查任务**后，它替换 AI 偷懒的默认施工方式（不接管非施工对话，也不覆写用户显式角色分工）：

```text
默认 AI：扫几行代码 → 凭训练记忆写补丁 → 照抄历史破窗或写空壳测试 → 改完不更文档 → 结束
加载后： 动作门控判定 → 脚本审计定模式 → 蓝图规范与权威层级对齐 → 只读源码摸底与单会话/按需编排分流 → 单包定层落盘
         → 精准施工（反原型搬运与样本补丁） → 代码冻结单次全量盲审与增量复核（反报喜） → 静态同步 + 质量与范围门禁 PASS
```

---

## 核心设计

### 1. 动静双层文档架构与单包节律（按功能驱动，目录即状态）
- **静态真相层**：只存系统当前生效的快照（产品、架构、功能蓝图、**最新数据库表结构快照**、规范、部署），拒绝僵尸文档。
- **动态迭代层**：遵循**单包节律**（一个独立可验需求 = 一个功能包，避免混装弱相关需求，也禁按 Worker 拆碎片包），将方案、跨会话进展、测试、审查、`ops/` 伴生迁移 SQL 与一次性脚本归拢到一体化工作包。
- **四态文件夹状态机**：`01-待确认/` → `02-进行中/` → `03-已搁置/` → `99-已归档/`，目录位置本身即状态，不在正文维护状态字段。

### 2. 权威层级、反 Goodhart 设计、单会话优先与按需编排、单次盲审与增量复核
- **权威层级（反历史破窗）**：显式确立 `显式项目规范 / 架构契约` > `框架/运行时真实约束` > `合法既有风格范式`，历史破窗记债不照抄；强调**领域归属与唯一事实源**（禁跨领域硬拷贝他方主数据、禁把临时原型/实验脚本结构直接搬入生产），严禁为刷绿报错样本硬塞业务词表或特例正则补丁。
- **反 Goodhart 第一性原理**：大模块拆分以**职责内聚与外部依赖数真正收敛**为标准（严禁横切强耦合状态的伪拆分）；可测性即设计信号（测业务可观测行为，禁止跳过构造器、压制 Lint/类型检查、手写假存储引擎或在生产代码植入迁就测试的后门分支）。
- **单会话优先 + 按需统领编排**：明确**用户是最终主控，用户显式分工高于 Skill 默认总包角色**；仅在施工真正阻塞需拍板时讲清缘由、后果与建议，禁止甩黑盒 A/B 按钮或未阻塞时越权推活。默认 **`orchestration.mode = "single"`**，日常 90% 需求单会话直通 Pass 0–3、省去无谓的子 Agent 冷启动与传话损耗；仅用户显式要求或满足大规模并行阈值（`auto` 默认 `>= 12` 业务文件且 `>= 3` 模块）时切入统领编排——Worker 动手前必自读齐全部必读规范、发现方案违背显式规范必停机拒写上报、返工优先复用原 Worker 热上下文，单点联调/收尾微调总包可直接收口；无 Subagent 宿主优雅降级为标准化新会话交接包。
- **代码冻结 + 单次全量盲审 + 增量复核 + 反报喜交付**：Pass 4 强制**代码冻结**（严禁边测边打补丁），拆为**视角 A（总包核验方案与真实 `git diff`）**与**视角 B（1 次无预设独立只读全量盲审，严禁附带作者自辩或“重点只盯这几项”诱导清单）**；**仅 P0/P1 阻断返工**（P2/P3 与数行微调不重开全仓盲审），P0/P1 修复后仅核验增量 `git diff`（上限 2 轮）；规则/解析/算法链路须用零重叠未见样本独立盲验；汇报强制**先列残余缺陷与盲区、后列通过项**。

### 3. 四种运行模式（加待初始化态 `uninitialized`，加第零步白名单动作门控）
| 模式 | 适用对象 | 文档形态（中文版 `zh/`） |
|---|---|---|
| **`full`** | 中大型 / 多模块正式项目 | `01~08` 静态目录 + `09-迭代变更/`（4 态） |
| **`lite`** | 小型长期维护单体项目 / 工具 | `01~03` 精简静态文件 + `04-迭代变更/`（4 态） |
| **`external`** | 外部开源 / 已有老项目 | 不塞新目录，读既有文档，全量执行防幻觉纪律 |
| **`demo`** | 一次性 Demo / 验证脚本 | 第零步直接退出或豁免文档体系 |

### 4. 确定性统一门禁（`.godkey.json` 协议 + 跨 Harness Hook）
- 内置纯 Python 3.8+ 标准库工具 `scripts/godkey_gate.py`（零外部依赖，跨 Windows / Linux / macOS）：
  - `init`：一键初始化 `full` 或 `lite` 模板；
  - `audit`：机器输出静态文档健康度、4 态变更包清单以及 `.godkey.json` 已配置的 `qualityGates` / `scopeLimits` / `orchestration` / `guard` 摘要；
  - `new` / `move` / `hotfix`：规范建包（支持 `--type feature|review`）、状态流转、小修台账；
  - `check-sync` & `archive`：统一验收产物闭环与三类门禁，全绿才 `PASS`：
    1. **产物闭环与静态真相同步**：`archive` 自动校验 `03-测试.md` / `04-审查.md` 不存在未勾选自检项、失败验证表行或未清零 P0/P1 阻断项（防带病归档），同时核对 `git diff` 与功能包 `ops/`（支持 `archive` / `commit` / `strict` / `hotfix` 模式）；
    2. **可插拔质量门禁（`qualityGates`）**：在 `.godkey.json` 声明项目任意语言的 Lint/类型检查/单测/构建命令（如 `ruff`/`eslint`/`golangci-lint`/`checkstyle` 等，支持 `{python}`、`{project_root}` 与 `whenChanged`），**严禁 CLI 绕过参数也不接受任何 waiver 豁免**；
    3. **范围护栏（`scopeLimits`）**：约束 `hotfixMaxFiles`（默认 `1`），并可按需启用 `maxModulesPerPackage`（推荐 `5`，强告警）、`warnFiles`（推荐 `20`，强告警）与 `blockFiles`（推荐 `40`，硬阻断且不可豁免；未配置时默认不启用以 100% 兼容老项目）；
  - `install-hook` & `install-harness-hooks` & `guard`：`install-hook` 一键安装跨所有 Harness 通用的 Git `pre-commit` 钩子；`install-harness-hooks` 一键非破坏性安装 **Antigravity（`.agents/hooks.json`）与 Claude Code（`.claude/settings.json`）引擎级硬守卫（`guard`）**——支持按角色配置 `guard.requiredStandards` 逐篇强制校验必读核心规范（`PreToolUse` 点名缺失路径并自动注入子 Agent）、压缩恢复与多次压缩换新会话防抢跑止损、多工作区防叠层注入、`false` / `"orchestrator"` / `true` 三态 `blockLeadSourceEdits` 精细护栏，以及可选 `guard.requireArchiveApproval` 归档人工审批护栏。

### 5. 双层渐进披露 + 12 场景行为验证集
- `SKILL.md`（判定层）只定义第零步动作门控与角色边界、关卡标准与阻塞铁律；执行细节、模板与决策表全部下沉到 `references/`，从机制上要求 AI 先读子流程再开工。
- `evals/` 提供 **12 个**端到端行为验证场景，覆盖触发过滤、标准全链路、Hotfix、双视角审查、外部项目降级、跨会话接力、统领编排与单包节律、权威层级与反 Goodhart 设计、`qualityGates`/`scopeLimits` 门禁验收，以及防偷懒冻结盲验与引擎级硬 Hook 守卫。

---

## 仓库结构

```text
godkey-skill/
├── README.md                     # 中文主说明（本文件）
├── README_EN.md                  # English README
├── zh/                           # 中文版独立完整 Skill（可直接安装此目录）
│   ├── SKILL.md                  # 判定层：第零步动作门控与角色边界 + 前置审计 + 运行模式 + 6 关标准 + 阻塞铁律
│   ├── references/               # 开发流程 / 统领编排模式 / 代码审查 / 测试流程 / 文档与变更体系
│   ├── scripts/                  # godkey_gate.py + _gate_quality.py + _gate_guard.py + 回归测试套件
│   ├── hooks/                    # Git pre-commit 与 Antigravity / Claude Code 引擎硬守卫示例与指南
│   ├── evals/                    # 12 场景行为验证集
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

# 一键安装 Antigravity / Claude Code 引擎级硬守卫（防压缩失忆 + 防子 Agent 不看 Skill）
python zh/scripts/godkey_gate.py install-harness-hooks --harness all --project-root <项目路径>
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
