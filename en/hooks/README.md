# Cross-Harness Hooks & Deterministic Gate Setup

Pure prompt rules cannot reliably stop models from forgetting static documentation updates at the end of a long context window.
GodKey Skill moves all enforcement into the harness-agnostic `scripts/godkey_gate.py` CLI (zero external dependencies, pure Python 3.8+ standard library) with two layers of enforcement:

---

## 1. Recommended Default: Git `pre-commit` Hook (Works Across Every Harness)

Works identically across Antigravity, Claude Code, Codex, Cursor, OpenCode, and human commits (supports standard repos, Git worktrees, submodules, and probes for a working Python 3 interpreter to avoid Windows Store empty `python3` stubs). The hook uniformly runs **static doc sync + `scopeLimits` guardrails + matching `qualityGates`** per `.godkey.json`.

```bash
# Install in target repo (default mode=commit: checks progress log, scope guardrails, and commit-level qualityGates)
python <godkey-skill-path>/scripts/godkey_gate.py install-hook --project-root .

# Bind to a specific docs root in multi-module repos
python <godkey-skill-path>/scripts/godkey_gate.py install-hook --project-root . --doc-root backend_doc

# Enforce full static doc sync and strict-level qualityGates on every commit
python <godkey-skill-path>/scripts/godkey_gate.py install-hook --project-root . --mode strict --force
```

When collaborating across machines with different install paths, set `GODKEY_GATE_SCRIPT` in your environment to point to your local `godkey_gate.py`.

### Combining `pre-commit` with Per-Mode `qualityGates`
- **Fast gates in `["commit", "archive", "strict", "hotfix"]`**: Put fast linters, format checks, or single-file static checks here (paired with `whenChanged` path/extension globs — usually finishing in a few seconds) so `pre-commit` catches defects immediately without slowing iteration;
- **Heavy gates in `["archive", "strict"]`**: Put full typechecking, complete unit/integration test suites, or full builds here so intermediate WIP commits stay snappy while final `godkey_gate.py archive` or `strict` commits enforce an all-green bar;
- Pure doc edits automatically skip `qualityGates` in `commit` / `strict` / `hotfix` modes; feature `archive` always runs them; standalone `--type review` archives automatically skip them.

---

## 2. Optional Enhancement: Harness-Native Hooks

If your harness supports session-stop hooks (such as Claude Code's `Stop` hook), invoke the same `godkey_gate.py` to prevent agents that edit files without committing from skipping progress logs, static doc sync, or quality gates:

- **Three mandatory pitfalls to avoid**:
  1. **Redirect output to `stderr` (`1>&2`)**: Claude Code's `Stop` hook feeds `stderr` back to the model for repair only when exiting with code **`2`**; without merging `stdout` into `stderr`, the model cannot see diagnostic failure details;
  2. **Check `stop_hook_active` in stdin JSON to prevent infinite loops**: When a gate blocks stopping once (e.g., due to an external environment blocker), Claude Code passes `"stop_hook_active": true` in stdin JSON on the retry; the hook must detect this flag and `exit 0` immediately to avoid an infinite block loop;
  3. **Pass `--doc-root` in multi-module repos**: When a repo contains multiple `*_doc/` directories or a custom docs root, explicitly append `--doc-root <docs-dir>` (e.g., `--doc-root backend_doc`) at the end of the command.

- **Cross-Platform Default (Linux / macOS / Windows Git Bash)**: On Windows, Claude Code runs hooks in Git Bash by default, so you can **reuse [claude-code-settings.example.json](claude-code-settings.example.json) directly** (uses `$HOME` instead of unexpanded `~` inside double quotes, auto-probes `python3` / `python` / `py -3`, exits `0` gracefully if none is available, and includes both the `stop_hook_active` guard and `1>&2` redirect; append `--doc-root <dir>` after `--project-root .` in multi-module repos).
- **Native PowerShell / Non-Bash Windows Hosts (compatible with both built-in `powershell` 5.1 and cross-platform `pwsh` 7+)**: Avoid cramming `$var`-heavy logic into a double-quoted one-liner where outer shell quoting can corrupt variable expansion; save it as a standalone script (e.g., `.claude/hooks/godkey-stop.ps1`) and invoke it via `-File` (`powershell -NoProfile -ExecutionPolicy Bypass -File ".claude/hooks/godkey-stop.ps1"` or `pwsh -NoProfile -File ".claude/hooks/godkey-stop.ps1"`):
  ```powershell
  # .claude/hooks/godkey-stop.ps1
  [Console]::OutputEncoding = [Text.Encoding]::UTF8
  $OutputEncoding = [Text.Encoding]::UTF8

  # 1. Check stop_hook_active in stdin JSON to prevent infinite block loops
  if ([Console]::IsInputRedirected) {
      $raw = [Console]::In.ReadToEnd()
      if ($raw) {
          try {
              $payload = $raw | ConvertFrom-Json
              if ($payload.stop_hook_active) { exit 0 }
          } catch {}
      }
  }

  # 2. Locate godkey_gate.py (exit 0 gracefully if missing)
  $script = if ($env:GODKEY_GATE_SCRIPT) {
      $env:GODKEY_GATE_SCRIPT
  } else {
      Join-Path $HOME '.claude\skills\godkey-skill\scripts\godkey_gate.py'
  }
  if (-not (Test-Path -LiteralPath $script)) { exit 0 }

  # 3. Probe a working Python 3 interpreter (avoids Windows Store stubs; exit 0 gracefully if none found)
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

  # 4. Run gate check (for multi-module repos, append '--doc-root', '<docs-dir>' to $gateArgs)
  $gateArgs = @($script, 'check-sync', '--mode', 'commit', '--project-root', '.')
  $out = & $pyExe @pyArgs @gateArgs 2>&1
  if ($LASTEXITCODE -ne 0) {
      [Console]::Error.WriteLine(($out -join [Environment]::NewLine))
      exit 2
  }
  ```
- **Scope note**: A `Stop` hook inspects the working tree at the end of every session; if you leave dirty uncommitted code around while running pure Q&A chats, stash/clean the working tree or prefer the Git `pre-commit` hook.
- **Multi-agent workflows**: The **coordinator** runs `godkey_gate.py check-sync` / `archive` once after merging all worker outputs and completing the orthogonal dual-lens final review (workers edit only within their assigned durable modules and run fast targeted checks locally — never running `archive` prematurely on unmerged partial states).
- **Other harnesses (Antigravity / Codex / OpenCode / Cursor)**: Rely directly on Gate 5 — before claiming completion, the coordinator must actually run `godkey_gate.py check-sync` or `godkey_gate.py archive` and paste the complete `PASS` output to the user.
