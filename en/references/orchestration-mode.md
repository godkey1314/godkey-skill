# Orchestration Mode (Opt-In Parallelism + Isolated Blind Review)

Applies to: large tasks with genuinely independent modules worth parallelizing, or any task where the user explicitly enables multi-agent collaboration.

> **Core Principle (Anti-Over-Orchestration)**: 90% of day-to-day tasks should stay on the **single-session fast path (`mode: "single"`) + one independent read-only blind review** in Pass 4. Never shatter small or tightly coupled work into cold-start Workers, and never stack a Lead-cannot-edit wrapper on top of a harness that already separates planning and execution models.

---

## 1. Roles & Pragmatic Boundaries

| Role | Standing | Hard Red Line |
|---|---|---|
| **User** | Final decision-maker / owner | Explicit user role boundaries override skill defaults; never compress internal engineering trade-offs into bare black-box A/B buttons or push unsolicited next steps when not blocked |
| **Lead** | Design gatekeeper, slicer & gate owner | Delegate major parallel slices to Workers, while directly handling minor integration/review polish (unless `guard.blockLeadSourceEdits` is explicitly enabled); verify real `git diff`, never verbal claims |
| **Explorer** | Optional read-only broad recon | Physically read-only; never finalize architecture; cite exact `file:line` |
| **Worker** | Module-sliced isolated implementer | Must read `SKILL.md` and ALL required project standards first; never run `new`/`move`/`archive`; **MUST stop and push back if the plan itself violates explicit standards**; reuse warm context for rework |
| **Blind Reviewer** | Detached read-only referee | Physically read-only under Code Freeze for **one** full blind audit; never fed author excuses or priming "focus only on these items" checklists; only P0/P1 block approval |

---

## 2. Routing Policy (Single-Session First, Opt-In Parallelism)

Configured under `.godkey.json` `orchestration` (default `"single"`):

```json
{
  "orchestration": {
    "mode": "single",
    "autoTriggerFiles": 12,
    "autoTriggerModules": 3,
    "allowExplorerRecon": true
  }
}
```

| Condition | Execution Mode | Notes |
|---|---|---|
| Default (`mode == "single"`, without explicit user opt-in) | **Single-Session + 1 Blind Review** | Main/execution flow handles Pass 0–3 directly, followed by 1 independent read-only blind review in Pass 4 — zero unnecessary cold-start tax |
| User opts in, `mode == "orchestrator"`, or `mode == "auto"` hitting large-scale parallel thresholds (default `>= 12` business files and `>= 3` modules) | **Orchestration Mode** | Write `<!-- godkey-execution-mode: orchestrator -->` in `01-plan.md` and parallelize genuinely independent module slices |

---

## 3. High-Signal, Low-Waste Protocol

### Pass 0–2: Upstream Alignment (Stop Flawed Plans Before Coding)
- Read all required project standards (aligning with `.godkey.json` `guard.requiredStandards` when set) and verified framework constraints; broad Pass 1 recon may use a read-only `Explorer`, but **Lead MUST directly `read_file` all direct-change files and core base/interface contracts**.
- Keep **single-package rhythm**; before finalizing `01-plan.md`, perform a **domain-ownership & single-source-of-truth check** — never hardcode another domain's master data and never port temporary prototype/experiment layouts directly into production.
- When `guard.blockLeadSourceEdits` is set to `"orchestrator"` or `true`, declare `<!-- godkey-execution-mode: orchestrator -->` and any shared merge files (`<!-- godkey-lead-owned: path -->`) on standalone lines in `01-plan.md`.

### Pass 3: Parallel Implementation, Pushback & Warm-Context Rework
- **Read every required standard**: Workers must read `SKILL.md` and all role-required standards before their first edit (enforced mechanically by `PreToolUse`).
- **Mandatory Worker pushback**: If the dispatch plan violates explicit project standards, copies cross-domain master data, or misses real root causes, **STOP immediately and escalate with rule citations to Lead for redesign** — never blindly implement a bad plan or stuff sample-fitted keyword/regex patches.
- **Warm-context rework (eliminate cold-start tax)**: When fixing review or integration issues in the same module, **continue the original Worker session (e.g., via `send_message`)** instead of spawning brand-new cold-start fix Workers that re-read dozens of files; open a new Worker only if the original context compacted/drifted or the module is being redesigned.
- **Direct wrap-up polish**: Minor post-review/integration fixes (a few lines) may be consolidated directly by the Lead and verified via diff + gate rather than spawning cold-start Workers for 3-line tweaks.

### Pass 4: Code Freeze + 1 Full Blind Review + Incremental Diff Re-Check
1. **Mandatory Code Freeze**: Zero edits or ad-hoc patches during review and verification.
2. **Lens A (Lead verification)**: Verify real `git diff` against `01-plan.md`, domain boundaries, contracts, and `ops/` assets.
3. **Lens B (1 context-free full blind review)**:
   - Dispatch **one** physically read-only, brand-new stateless blind reviewer;
   - **Zero contamination or priming**: Pass ONLY real `git diff`, complete modified/added file list (incl. tests), and project standards paths — **NEVER** pass implementation chat history, author excuses, scorecards, or a priming "focus only on these 4 items" checklist.
4. **Severity triage & incremental re-check (end 3–5 round full-repo loops)**:
   - **Only P0 / P1 block approval**; P2/P3 are folded into current cleanup or logged without triggering another full-repo blind review;
   - After P0/P1 fixes, unless architecture was overturned, **re-check only the incremental fix `git diff` and impacted boundaries** rather than re-reading 150+ files from scratch; **hard cap: 2 review rounds** (escalate if exceeded).
5. **Independent unseen holdout verification**: For rules, parsers, algorithms, and data pipelines, run one frozen-code check against zero-overlap unseen samples or adversarial edge cases, separating own design defects from upstream physical limits.

### Pass 5: Anti-Good-News Delivery, Compaction Stop-Loss & Gate Archive
- Both chat delivery and `04-review.md` report **residual defects & uncovered blind spots FIRST, verified highlights LAST**; any own-implementation defect reproduced during testing/verification blocks archive as P1, any external/upstream limitation claim requires raw input + actual output + local code evidence, and never declare `0 P0/P1/P2` or archive with open bugs.
- Lead runs `godkey_gate.py check-sync` / `archive` and pastes actual `PASS` output.
- **Compaction stop-loss**: After finishing an archived package or hitting repeated compactions in one session, proactively advise starting a fresh session instead of cramming another large feature into degraded context — and never rush `archive` due to context fatigue (stop cleanly in `02-active/` for handoff instead).

---

## 4. Standard Self-Contained Dispatch Templates (Disk as Bus)

### Template 1: Explorer Read-Only Recon Brief (Pass 1)
```text
Role: Read-Only Codebase Explorer
Required Standards: <project standards paths> (apply Explicit Standards > Actual Framework Constraints > Compliant Existing Patterns)
Recon Scope: <entrypoints / call chains / module boundaries to trace>
Hard Boundary: Read-only inspection only; never edit files or finalize architectural decisions.
Required Output: 4-part file inventory (direct candidates / upstream callers / downstream & base contracts / compliant patterns & broken-window warnings), each with exact `file:line` and signature evidence.
```

### Template 2: Worker Implementation Slice Brief (Pass 3)
```text
Role: Isolated Worker - <module-name>
Mandatory Reads First (via read_file before first edit):
1. <SKILL.md path>
2. <project core coding & testing standards paths>
3. <active-package/01-plan.md> (this slice's design & contracts)
Allowed Write Whitelist: <durable module file paths>
Forbidden Boundaries: Never touch files outside whitelist, static truth docs, or package state folders; never run `godkey_gate.py new/move/archive`; never create batch/wave/ticket process-named files.
Hard Discipline: Never copy broken windows; never port temporary prototype/experiment layouts directly into production; never stuff sample-fitted keyword/regex patches; STOP and push back with rule citations if the dispatch plan itself violates explicit standards or misses real root causes.
Definition of Done (DoD): <targeted test / lint / typecheck commands>
Required Handback: ① Modified file list; ② Residual risks, plan conflicts, or uncovered gaps (FIRST); ③ Actual executed commands and raw outputs.
```

### Template 3: Single Full Blind Review Brief (Pass 4 Lens B — Objective Inputs Only, No Priming Checklists)
```text
Role: Context-Free Independent Blind Reviewer (fresh stateless context, read-only)
Baseline: <required project standards paths>, <code-review.md path>
Objective Inputs ONLY (no author excuses or "focus only on these items" priming checklists):
- Git baseline range: <base_commit>..HEAD (including uncommitted working-tree diff)
- Complete list of added/modified files (incl. tests): <file list>
Hard Rules:
1. Read-only (zero edits); audit domain ownership, single source of truth, anti-prototype porting, anti-sample-patching, dependency convergence, concurrency, and test purity independently against ALL required standards;
2. Report ALL P0/P1/P2/P3 defects (`file:line` + rule clause) and uncovered blind spots FIRST, compliant highlights LAST; only P0/P1 block approval (`BLOCK`).
```

### Template 4: Frozen-Code Independent Blind Verification Brief (Pass 4 Verifier)
```text
Role: Independent Blind Verifier (read-only, Code Frozen)
Freeze Rule: Zero edits to source or test code; log all failures without patching.
Target Behavior: <real-world chain / rules / parser / data pipeline to validate>
Sample Discipline: Do not rely solely on implementer's fixed fixture pool; construct adversarial edge cases or draw zero-overlap unseen real samples.
Required Output: ① Complete defect inventory (raw input, actual vs. expected output, separating own design defects vs. upstream physical limits); ② Sampling method & uncovered blind spots; ③ Passing summary.
```

---

## 5. Graceful Degradation on Harnesses Without Subagents

When the current harness does not support isolated subagents:
- **Never fake isolation via single-context roleplay** ("I will now switch hats to blind reviewer") — shared context bias remains intact;
- After writing `01-plan.md` in Pass 2, the Lead outputs a ready-to-paste self-contained **Worker Dispatch Brief** and pauses so the user can paste it into a clean fresh session;
- At Pass 4, the Lead likewise emits a ready-to-paste **Single Full Blind Review / Frozen-Code Independent Verification Brief** for a clean session, then reconciles real `git diff` and runs `godkey_gate.py` in the Lead session.

---

## 6. Engine-Level Hard Hook Guards (Anti-Compaction-Amnesia & Subagent Compliance)

Prompt rules alone cannot guarantee re-reading `SKILL.md` after context compaction or force subagents to read project standards. Install cross-harness engine guards in one command (see [hooks/README.md](../hooks/README.md)):

```bash
# Install Antigravity (.agents/hooks.json) and Claude Code (.claude/settings.json) guards
python <skill-path>/scripts/godkey_gate.py install-harness-hooks --harness all --project-root <root>
```

Powered by `godkey_gate.py guard` (active only in repos with `.godkey.json`; zero friction on pure reads or doc edits):
1. **Compaction recovery & stop-loss alert**: Detects `CHECKPOINT` / `compact` boundaries and injects GodKey invariants + active package paths once per compaction (adding an anti-rush-archive fresh-session stop-loss reminder after repeated compactions);
2. **Per-file required standards hard block**: Blocks business source edits (`deny` / exit `2`) until `SKILL.md` AND every file configured in `.godkey.json` `guard.requiredStandards` for the active role have been read in the current window (or post-compaction), naming missing files explicitly;
3. **Automatic subagent protocol injection (multi-workspace deduplicated)**: Prepends role-specific required standards paths and invariants into non-browser/image subagent prompts (isolating blind reviewers from plans, locking read-only roles, and deduplicating across multi-root workspaces so only the target workspace's header stays);
4. **Opt-in Lead source-edit lock**: `guard.blockLeadSourceEdits` defaults to `false` (allowing minor wrap-up polish without spawning cold-start Workers); set to `"orchestrator"` (per active orchestrated package) or `true` (global) to mechanically block Lead edits outside `godkey-lead-owned`;
5. **Opt-in archive approval guard**: `guard.requireArchiveApproval` defaults to `false` (zero shell hook overhead); when set to `true` and hooks are reinstalled, subagent `godkey_gate.py archive` calls are denied and Lead archive calls require explicit user confirmation.
