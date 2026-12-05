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

## 2. Engine-Level Hard Guards: Antigravity & Claude Code Native Hooks (Anti-Compaction-Amnesia + Subagent Compliance)

Beyond Git `pre-commit`, install **engine-level lifecycle guards** in one command via `godkey_gate.py install-harness-hooks` (all handlers delegate to `godkey_gate.py guard`, pure Python 3.8+ standard library, non-destructively merging into existing hook configs without overwriting your other custom hooks):

```bash
# Install both Antigravity (.agents/hooks.json) and Claude Code (.claude/settings.json)
python <godkey-skill-path>/scripts/godkey_gate.py install-harness-hooks --harness all --project-root .

# Install a single harness; pass --portable to emit team-portable paths (requires `python` in `PATH`; generates repo-relative paths or cross-platform home runners; --script-path accepts `~/`, `$HOME/`, `${HOME}/`, `%USERPROFILE%/`, or repo-relative paths)
python <godkey-skill-path>/scripts/godkey_gate.py install-harness-hooks --harness antigravity --project-root . --portable
python <godkey-skill-path>/scripts/godkey_gate.py install-harness-hooks --harness claude-code --project-root . --portable

# Bind to a specific docs directory in multi-module repos
python <godkey-skill-path>/scripts/godkey_gate.py install-harness-hooks --harness all --project-root . --doc-root backend_doc
```

### Four Failure Modes Blocked Mechanically (Active Only in `.godkey.json` Projects; Zero Friction on Reads & Doc Edits)

| Failure Mode | Antigravity ([antigravity-hooks.example.json](antigravity-hooks.example.json)) | Claude Code ([claude-code-settings.example.json](claude-code-settings.example.json)) | Mechanical Guarantee |
|---|---|---|---|
| **Post-compaction amnesia (forgetting Skill)** | `PreInvocation` scans `transcript.jsonl` for `CHECKPOINT` boundaries and injects recovery mandate + active package paths via `injectSteps` | `SessionStart` (`matcher: "compact"`) prints recovery mandate directly into the post-compact session | Rules & active package context are forcibly restored right after compaction (once per checkpoint — zero spam) |
| **Editing source without reading/re-reading Skill** | `PreToolUse` (`edit_file\|write_file\|write_to_file\|replace_file_content\|multi_replace_file_content`) checks whether `SKILL.md` and project standards were read in the current window (or post-`CHECKPOINT`; Workers must read both when standards exist), otherwise returns `decision: "deny"`; repo, global, worktree & external protected guard/gate files (`.agents/hooks.json`, `.gemini/**/hooks.json`, `.git/hooks/*`, custom `core.hooksPath`, `.git/config`, worktree `.git` pointer, `.godkey.json`, external `godkey-skill/scripts/*`) are denied for subagents and require `force_ask` confirmation for the Lead | `PreToolUse` (`Edit\|Write\|MultiEdit\|NotebookEdit\|Agent\|Task`) inspects the subagent's own transcript (`agent_transcript_path` / `subagents/agent-<id>.jsonl` / sibling `agent-<id>.jsonl`, failing closed if not yet created and never reusing parent reads), exiting `2` + `stderr` when unread; also blocks read-only subagents from spawning writable subagents via `Agent`/`Task`; repo, global, worktree & external protected configs/scripts similarly deny subagents and require `ask` confirmation | Mechanically blocks file-editing tools from modifying source or silently disabling guards (pure shell redirections are covered at commit time by Git `pre-commit`; if no edit tool or Worker ran in the turn, `Stop` stays quiet so read-only Q&A turns are never interrupted) |
| **Subagents ignoring Skill & standards** | `PreToolUse` (`invoke_subagent`) uses `overwrite.Prompt` to prepend exact `SKILL.md`, standards paths, and role invariants (skips `browser`/`image-generator`; isolates blind reviewers from plans & compaction package paths; strips spoofed role headers; unconditionally blocks read-only roles from editing any file) | `SubagentStart` injects mandatory `additionalContext` (neutral protocol for `general-purpose` to avoid leaking plans to blind reviewers; `Explore`/`Plan` classified as read-only explorer); `PreToolUse` combines `agent_id`/`agent_type` with the first dispatch brief in the subagent's transcript to detect read-only `general-purpose` reviewers (custom read-only agent types such as `blind-reviewer` lock immediately even before a transcript exists) | Even if the Lead omits Skill details, the engine welds standards & red lines onto line 1 of the subagent brief |
| **Lead editing source in Orchestration Mode / premature stop** | When active `01-plan.md` declares `<!-- godkey-execution-mode: orchestrator -->` on its own line, `PreToolUse` blocks Lead edits outside `godkey-lead-owned`; `Stop` runs `check-sync --mode commit` only when the working tree has uncommitted changes and this window wrote files or dispatched a coding Worker (respects `fullyIdle` for async workers and `continuationActive` loop guard; never falls back to `HEAD~1..HEAD`) | Same `PreToolUse` guardrail; `Stop` checks `stop_hook_active`, uncommitted working-tree changes, and session writes before running `check-sync --mode commit` (`exit 2` on fail) | Lead stays lightweight, async workers are not interrupted early, and read-only Q&A turns are never falsely blocked by historical commits |

> **Per-project switches & role-detection boundary**: Fine-tune `requireSkillRead`, `injectSubagentProtocol`, `enforceCompactionRecovery`, and `blockLeadSourceEdits` inside `.godkey.json`'s `guard` object; see [Docs & Changes](../references/docs-and-changes.md). Note: under Antigravity, subagents receive their `[GODKEY-SUBAGENT-ROLE: ...]` badge from `injectSubagentProtocol`, so keep `injectSubagentProtocol: true` whenever `orchestrator` mode or `blockLeadSourceEdits: true` is active; prefer explicit `TypeName` or standard `Role: ...` / `角色：...` opening lines over ambiguous free-form titles.
> **Platform & timeout notes**:
> - `--portable` invokes `python` directly and assumes `python` is in `PATH` pointing to Python 3.8+ (Claude Code repo-relative paths automatically anchor to `"${CLAUDE_PROJECT_DIR:-.}/..."` so subdirectory launches stay valid);
> - On Windows, Claude Code runs hooks through Git Bash; `install-harness-hooks --harness claude-code` automatically emits quoted forward-slash paths for Git Bash compatibility (keep `$HOME` and forward slashes when editing `claude-code-settings.example.json` manually);
> - The `Stop` hook defaults to a `60s` timeout — keep fast checks in `commit` mode and heavy full test suites in `archive`/`strict` modes.
> **Trade-off note**: Once installed on a `.godkey.json` project, even ad-hoc quick edits to source files are gated once (set `"enabled": false` on `"godkey-guard"` in `.agents/hooks.json` or adjust `.godkey.json` `guard` if you ever want to temporarily bypass).

### Additional Notes
- **Multi-agent workflows**: The **Lead / Orchestrator** runs `godkey_gate.py check-sync` / `archive` after merging all Worker outputs and completing frozen-code stateless dual-lens final review; `guard --event stop` automatically recognizes subagents via `[GODKEY-SUBAGENT-ROLE: ...]` (Antigravity) or `agent_id`/`agent_type` (Claude Code, including `general-purpose`) so workers return cleanly without failing on partial unmerged state, while Leads that dispatched coding workers remain gated on `Stop`.
- **Other harnesses (Codex / OpenCode / Cursor)**: Combine the portable Git `pre-commit` hook, always-on `AGENTS.md`/`GEMINI.md` anchor rules, and Gate 5 (`godkey_gate.py check-sync` / `archive` `PASS` output).
