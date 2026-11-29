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

## 二、可选增强：Harness 原生 Hook

如果宿主支持会话结束钩子（例如 Claude Code 的 `Stop` Hook），可直接调用同一个 `godkey_gate.py`，防止 AI 在“不提交 Git、直接改完文件就收工”的场景下跳过进度、静态同步或质量门禁校验：

- **必须遵守的三条防坑铁律**：
  1. **将输出重定向至 `stderr`（`1>&2`）**：Claude Code `Stop` Hook 仅在返回退出码 **`2`** 时把 `stderr` 内容回传给模型修复；若不合并 `stdout` 到 `stderr`，模型将看不到门禁诊断详情；
  2. **检查 stdin JSON 中的 `stop_hook_active` 防死循环**：当门禁因外部环境原因首次拦截后，二次尝试停止时 Claude Code 会在 stdin JSON 中传入 `"stop_hook_active": true`；Hook 必须检测该字段并直接 `exit 0` 放行，否则会陷入无限拦截死循环；
  3. **多模块仓库传 `--doc-root`**：若项目存在多个 `*_doc/` 目录或自定义文档根目录，在命令末尾显式追加 `--doc-root <文档目录>`（如 `--doc-root backend_doc`）。

- **跨平台默认（Linux / macOS / Windows Git Bash）**：Claude Code 在 Windows 下默认使用 Git Bash 执行 Hook，**可直接复用** [claude-code-settings.example.json](claude-code-settings.example.json)（双引号内使用 `$HOME` 而非 `~`，已内置 `python3` / `python` / `py -3` 自动探测、解释器缺失时优雅 `exit 0`、`stop_hook_active` 守卫与 `1>&2` 重定向；多模块仓可在 `--project-root .` 后追加 `--doc-root <目录>`）。
- **原生 PowerShell / Windows 非 Bash 宿主（兼容自带 `powershell` 5.1 与跨平台 `pwsh` 7+）**：避免将含 `$var` 的多语句塞入易被外层双引号破坏变量展开的一行命令；建议保存为独立脚本（如 `.claude/hooks/godkey-stop.ps1`），再由宿主配置通过 `-File` 调用（`powershell -NoProfile -ExecutionPolicy Bypass -File ".claude/hooks/godkey-stop.ps1"` 或 `pwsh -NoProfile -File ".claude/hooks/godkey-stop.ps1"`）：
  ```powershell
  # .claude/hooks/godkey-stop.ps1
  [Console]::OutputEncoding = [Text.Encoding]::UTF8
  $OutputEncoding = [Text.Encoding]::UTF8

  # 1. 检查 stdin JSON 中的 stop_hook_active 防止无限拦截死循环
  if ([Console]::IsInputRedirected) {
      $raw = [Console]::In.ReadToEnd()
      if ($raw) {
          try {
              $payload = $raw | ConvertFrom-Json
              if ($payload.stop_hook_active) { exit 0 }
          } catch {}
      }
  }

  # 2. 定位 godkey_gate.py（不存在则优雅放行）
  $script = if ($env:GODKEY_GATE_SCRIPT) {
      $env:GODKEY_GATE_SCRIPT
  } else {
      Join-Path $HOME '.claude\skills\godkey-skill\scripts\godkey_gate.py'
  }
  if (-not (Test-Path -LiteralPath $script)) { exit 0 }

  # 3. 探测可用 Python 3 解释器（避开 Windows Store 空壳；全部缺失时优雅 exit 0 而非 exit 2）
  $pyExe = $null
  $pyArgs = @()
  foreach ($cand in @(
      @{ Cmd = 'python3'; Args = @() },
      @{ Cmd = 'python';  Args = @() },
      @{ Cmd = 'py';      Args = @('-3') }
  )) {
      if (Get-Command $cand.Cmd -ErrorAction SilentlyContinue) {
          $probeArgs = $cand.Args
          & $cand.Cmd @probeArgs -c "import sys; sys.exit(0 if sys.version_info[0] >= 3 else 1)" *> $null
          if ($LASTEXITCODE -eq 0) {
              $pyExe = $cand.Cmd
              $pyArgs = $cand.Args
              break
          }
      }
  }
  if (-not $pyExe) { exit 0 }

  # 4. 执行门禁检查（多模块仓可在数组末尾追加 '--doc-root', '<文档目录>'）
  $gateArgs = @($script, 'check-sync', '--mode', 'commit', '--project-root', '.')
  $out = & $pyExe @pyArgs @gateArgs 2>&1
  if ($LASTEXITCODE -ne 0) {
      [Console]::Error.WriteLine(($out -join [Environment]::NewLine))
      exit 2
  }
  ```
- **触发边界提示**：`Stop` Hook 会在每次会话结束时检查当前工作区；如果工作区本就残留了未处理的临时代码改动而你在跑纯问答会话，建议先暂存/清理工作区或只用 Git `pre-commit` Hook。
- **多 Agent 协同场景**：由**主控/协调者**在合并全部 Worker 产物并完成正交双视角终审后统一触发 `godkey_gate.py check-sync` / `archive`（Worker 只在各自被切分的长期模块内施工并跑局部快验，不在未合并的半成品状态越权跑 `archive` 或提前归档）。
- **其他 Harness（Antigravity / Codex / OpenCode / Cursor）**：直接依赖 Skill 的**关卡 5 铁律**——任务宣称完成前，必须由主控实际运行 `godkey_gate.py check-sync` 或 `godkey_gate.py archive` 并将完整 `PASS` 输出贴给用户。
