# 跨 Harness Hook 与硬门禁接入指南

纯 Prompt 约束无法根治模型在长上下文末期“忘记更新静态真相文档”的问题。
GodKey Skill 把核心校验逻辑全部沉淀在平台无关的 `scripts/godkey_gate.py`（纯 Python 标准库，零外部依赖）中，提供两层接入方式：

---

## 一、推荐默认：Git `pre-commit` Hook（所有 Harness 通用）

无论使用 Antigravity、Claude Code、Codex、Cursor 还是人工提交，只要走 Git 就会触发同一份校验脚本（支持常规仓库、Git Worktree 与 Submodule，并自动探测可用 Python 3 解释器以避开 Windows Store 空壳 `python3`）。该脚本会按 `.godkey.json` 统一执行**静态文档同步 + `scopeLimits` 范围护栏 + 命中的 `qualityGates` 质量门禁**。

```bash
# 在目标项目根目录一键安装（默认 mode=commit：WIP 提交检查进展记录、范围护栏与 commit 级质量门禁）
python <godkey-skill路径>/scripts/godkey_gate.py install-hook --project-root .

# 多模块仓库可显式绑定对应文档目录
python <godkey-skill路径>/scripts/godkey_gate.py install-hook --project-root . --doc-root backend_doc

# 若团队要求每次提交都必须同步更新静态真相文档并执行 strict 级质量门禁，可改为 strict 模式
python <godkey-skill路径>/scripts/godkey_gate.py install-hook --project-root . --mode strict --force
```

如跨机器协作导致 `godkey-skill` 安装路径不同，可在环境变量中设置 `GODKEY_GATE_SCRIPT` 指向本机的 `godkey_gate.py`。

### `pre-commit` 与 `qualityGates` 分模式组合建议
- **快门禁放 `["commit", "archive", "strict", "hotfix"]`**：如快速 Lint、格式校验或单文件静态检查（配合 `whenChanged` 按后缀/目录过滤，通常数秒内完成），保证每次 `pre-commit` 即时止损且不拖慢迭代节奏；
- **重门禁放 `["archive", "strict"]`**：如全量类型检查、完整单测/集成测试或全量构建，避免在中间 WIP 提交时反复等待耗时检查，但在最终 `godkey_gate.py archive` 归档或 `strict` 提交时强制全绿把关；
- 纯文档改动在 `commit` / `strict` / `hotfix` 下会自动跳过 `qualityGates`，功能包 `archive` 时始终执行，独立 `--type review` 审查包归档自动跳过。

---

## 二、引擎级硬守卫：Antigravity & Claude Code 原生 Hook（防压缩失忆 + 防子 Agent 不看 Skill）

除 `pre-commit` 外，可通过 `godkey_gate.py install-harness-hooks` 一键为项目安装**引擎级生命周期硬守卫**（底层统一调用 `godkey_gate.py guard`，纯 Python 3.8+ 标准库，安全合并已有配置不覆盖你的其他自定义 Hook）：

```bash
# 同时安装 Antigravity（.agents/hooks.json）与 Claude Code（.claude/settings.json）
python <godkey-skill路径>/scripts/godkey_gate.py install-harness-hooks --harness all --project-root .

# 仅安装单个宿主（antigravity 或 claude-code）；团队共用提交入库时可加 --portable（前提：`python` 在各成员 `PATH` 中；自动生成仓内相对路径或主目录跨平台引导命令；若脚本不在仓内或主目录下可传 --script-path，支持 ~/、$HOME/、${HOME}/、%USERPROFILE%/ 或仓内相对路径）
python <godkey-skill路径>/scripts/godkey_gate.py install-harness-hooks --harness antigravity --project-root . --portable
python <godkey-skill路径>/scripts/godkey_gate.py install-harness-hooks --harness claude-code --project-root . --portable

# 多模块仓库显式绑定文档根目录
python <godkey-skill路径>/scripts/godkey_gate.py install-harness-hooks --harness all --project-root . --doc-root backend_doc
```

### 硬守卫解决的 4 个真实顽疾（仅对含 `.godkey.json` 的正式项目生效，纯读与改文档 0 干扰）

| 顽疾 | Antigravity（[antigravity-hooks.example.json](antigravity-hooks.example.json)） | Claude Code（[claude-code-settings.example.json](claude-code-settings.example.json)） | 物理效果 |
|---|---|---|---|
| **压缩后失忆不读 Skill** | `PreInvocation` 扫描 `transcript.jsonl` 中的 `CHECKPOINT` 压缩点，经 `injectSteps` 强注恢复铁律与活跃功能包路径 | `SessionStart`（`matcher: "compact"`）在压缩完成后即时输出恢复铁律注入上下文 | 刚压缩完即自动补回规范上下文（每次压缩只注一次不刷屏） |
| **跳过 Skill 或压缩后直接偷改源码** | `PreToolUse`（`edit_file\|write_file\|write_to_file\|replace_file_content\|multi_replace_file_content`）校验当前窗口（或最新 `CHECKPOINT` 后）是否已读 `SKILL.md` 与项目规范（施工 Worker 须两者皆读），否则返回 `decision: "deny"`；仓内/全局/Worktree/外部受保护守卫与门禁文件（`.agents/hooks.json` / `.gemini/**/hooks.json` / `.git/hooks/*` / 自定义 `core.hooksPath` / `.git/config` / Worktree `.git` 指针 / `.godkey.json` / 外部 `godkey-skill/scripts/*`）子 Agent 硬拒、主会话强制 `force_ask` 人工确认 | `PreToolUse`（`Edit\|Write\|MultiEdit\|NotebookEdit\|Agent\|Task`）优先读取子 Agent 独立轨迹（`agent_transcript_path` / `subagents/agent-<id>.jsonl` / 同级 `agent-<id>.jsonl`，首轮未落盘时 fail-closed 拦截，绝不混用父会话记录），未读直接 `exit 2` + `stderr` 弹回；同时禁止只读子 Agent 借 `Agent`/`Task` 派发可写子 Agent 越权绕过冻结锁；仓内/全局/Worktree/外部受保护配置与脚本同样拒绝子 Agent 篡改并要求 `ask` 确认 | 针对文件编辑工具物理拦截源码改写与静默自毁守卫（纯 Shell 重定向旁路由 Git `pre-commit` 门禁兜底；若本窗口未调用编辑工具且未派发 Worker，为免误拦只读问答回合，`Stop` Hook 不会介入） |
| **派子 Agent 不看 Skill** | `PreToolUse`（`invoke_subagent`）通过 `overwrite.Prompt` 在派单顶部硬焊本机 `SKILL.md`、规范路径与角色铁律（自动跳过 `browser`/`image-generator`，盲审角色隔离施工上下文与压缩包路径，防伪造角色头提权，只读角色无条件禁止改写任何文件） | `SubagentStart` 向子 Agent 注入 `additionalContext` 硬协议头（`general-purpose` 注入中性协议防盲审泄密，`Explore`/`Plan` 归入只读探索）；`PreToolUse` 结合 `agent_id`/`agent_type` 与子 Agent 独立轨迹首条派单识别只读盲审/摸底角色（如使用自定义只读代理类型如 `blind-reviewer` 可在首轮无轨迹时即直接锁死只读） | 就算总包漏提 Skill，子 Agent 首行也已被引擎焊死规范与红线 |
| **编排模式总包手痒写业务码 / 草率收工** | 活跃包 `01-方案.md` 独立一行声明 `<!-- godkey-execution-mode: orchestrator -->` 时 `PreToolUse` 拦总包改非 `godkey-lead-owned` 源码；`Stop` 仅在工作区存在未提交改动且本窗口写过文件或派发过施工 Worker 时复用 `check-sync --mode commit`（含 `fullyIdle` 后台任务避让与 `continuationActive` 防死循环守卫，绝不回退扫描 `HEAD~1..HEAD`） | 同上，`Stop` 检查 `stop_hook_active`、工作区未提交变动与本窗口写记录后复用 `check-sync --mode commit`（`exit 2` 阻断） | 总包稳守轻上下文，后台子 Agent 未结束不误打断，只读问答回合绝不被历史提交误拦 |

> **细粒度开关与识别边界**：可在项目 `.godkey.json` 的 `guard` 字段按需开关各项守卫（`requireSkillRead` / `injectSubagentProtocol` / `enforceCompactionRecovery` / `blockLeadSourceEdits`）；详见 [文档与变更体系](../references/文档与变更体系.md)。注意：在 Antigravity 下，子 Agent 依靠 `injectSubagentProtocol` 注入的 `[GODKEY-SUBAGENT-ROLE: ...]` 标记区分身份，若在启用 `orchestrator` 模式或 `blockLeadSourceEdits: true` 时关闭 `injectSubagentProtocol`，子 Agent 会被当作总包拦截；另角色判定优先认显式 `TypeName`、标准派单首行 `角色：...` / `Role: ...` 与身份名词，避免用含糊自由文案命名角色。
> **跨平台与超时说明**：
> - `--portable` 模式统一调用 `python`，要求团队成员环境中 `python` 位于 `PATH` 且指向 Python 3.8+（Claude Code 仓内相对路径会自动锚定 `"${CLAUDE_PROJECT_DIR:-.}/..."`，支持从子目录启动）；
> - Windows 下 Claude Code 默认经 Git Bash 执行 Hook，`install-harness-hooks --harness claude-code` 会自动输出双引号正斜杠路径以兼容 Git Bash；手写 `claude-code-settings.example.json` 时同样建议在 Linux / macOS / Windows Git Bash 中保持 `$HOME` 与正斜杠；
> - `Stop` Hook 默认超时 `60s`，建议仅把数秒内完成的快门禁放在 `commit` 模式，重型全量测试放在 `archive`/`strict` 模式。
> **副作用提示**：正式项目装上硬守卫后，哪怕临时想跳过规范硬改两行代码也会被拦一次（可按需临时将 `.agents/hooks.json` 中 `"godkey-guard"` 设为 `"enabled": false` 或调整 `.godkey.json` `guard` 字段）。

### 补充说明
- **多 Agent 协同场景**：由**总包/协调者**在回收全部 Worker 产物并完成代码冻结与无状态双视角终审后统一触发 `godkey_gate.py check-sync` / `archive`；`guard --event stop` 会自动识别带 `[GODKEY-SUBAGENT-ROLE: ...]` 标记（Antigravity）或带 `agent_id`/`agent_type`（Claude Code，含 `general-purpose`）的子 Agent 会话并直接放行，避免子 Agent 在半成品状态被误拦；同时若总包在当前窗口派发了施工 Worker，总包收尾时仍会触发 `Stop` 门禁防止漏更文档。
- **其他 Harness（Codex / OpenCode / Cursor）**：结合 Git `pre-commit` Hook、常驻 `AGENTS.md`/`GEMINI.md` 锚点规则，以及关卡 5 硬门禁（任务完成前必须实际运行 `godkey_gate.py check-sync` 或 `archive` 并贴出完整 `PASS` 输出）。
