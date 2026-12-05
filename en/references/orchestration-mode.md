# Orchestration Mode (Lead + Context-Isolated Subagents)

Applies to: mid-to-large features, cross-module refactors, rule/parser/algorithm/data-pipeline work, full-stack changes, or any task where the user explicitly enables anti-laziness orchestration.

> **Core Principle**: Running Pass 0 through Pass 5 inside a single context window causes context rot, compaction amnesia, goal drift, sample-fitted patching, and athlete-as-referee self-rubber-stamping. Orchestration Mode eliminates these failure modes structurally via **physical context isolation + code-freeze blind verification + engine-level hard hooks**.

---

## 1. Roles & Hard Boundaries (Naming & Accountability)

| Role | True Standing | Context Shape | Hard Red Line |
|---|---|---|---|
| **User** | **Final Decision-Maker / True Owner** | Owns business goals & final sign-off | AI must never compress internal engineering trade-offs into black-box A/B buttons tossed at the user |
| **Lead / Orchestrator** | User's **engineering lead & general contractor** (main session) | **Lightweight context throughout** (goals, standards constraints, plan, dispatch table, real diff verification & gate outputs only) | Once in Orchestration Mode, **Lead MUST NOT edit business source code or debug in Pass 3** (except explicitly declared shared merge files); never trust verbal subagent claims |
| **Explorer** | Read-only broad codebase recon subagent | Short-lived isolated read-only context | Physically read-only; never edit files or fabricate unread code; must return exact `file:line` evidence |
| **Worker** | Implementation subagent sliced by durable module | Short-lived isolated clean context | **MUST read project standards & `SKILL.md` itself before first edit**; never run `new`/`move`/`archive`; **never stuff sample-fitted keyword/regex patches** — stop and escalate design gaps to Lead |
| **Independent Blind Reviewer / Verifier** | Detached referee | **Brand-new stateless read-only context per round** | **Physically read-only under Code Freeze**; never fed implementation excuses or "all green — verify these 5 fixes" scorecards; never patch while verifying; **report residual defects & blind spots FIRST** |

---

## 2. `auto` Routing Policy (Lightweight for Small Edits, Isolated for Heavy Work)

After **Pass 1 codebase recon** reveals the true blast radius, the Lead routes per `.godkey.json` `orchestration`:

```json
{
  "orchestration": {
    "mode": "auto",
    "autoTriggerFiles": 4,
    "autoTriggerModules": 2,
    "allowExplorerRecon": true
  }
}
```

| Condition | Execution Mode | Notes |
|---|---|---|
| Hotfix, or Pass 1 confirms `< autoTriggerFiles` (default `< 4`) business files, single module, and no rule/parser/complex-chain risk | **Single-Session Fast Path** | Keeps small tasks nimble while keeping full Pass 0–5 & gate rigor |
| Any of: ① user explicitly enables orchestration; ② `orchestration.mode == "orchestrator"`; ③ estimated changes hit `>= autoTriggerFiles` (default `4`) or `>= autoTriggerModules` (default `2`); ④ rule/parser/algorithm/data-pipeline/core architecture refactor | **Enter Orchestration Mode** | Write `<!-- godkey-execution-mode: orchestrator -->` into `01-plan.md` and run isolated subagent workflow |
| `orchestration.mode == "single"` (without explicit user override) | **Single-Session Mode** | Disables automatic splitting; anti-sample-patch, code-freeze blind verification, and anti-good-news rules still apply |

---

## 3. Pass 0 -> Pass 5 Protocol Under Orchestration Mode

### Pass 0: Lead Locks Blueprints, Standards & Authority Hierarchy
- Lead runs `godkey_gate.py audit`, reads project static standards, architecture, framework version constraints, and active packages, outputting a concrete constraint checklist.

### Pass 1: Broad Explorer Recon + Lead Direct Verification of Critical Code
- **Small/medium scope (estimated <= 8 files)**: Lead reads directly.
- **Broad cross-module recon (`allowExplorerRecon=true`)**:
  1. Lead dispatches a read-only `Explorer` subagent to trace call chains, sibling patterns, and legacy broken windows, keeping 80% of exploratory noise out of Lead's context;
  2. **Anti-blind-trust rule**: Once `Explorer` returns the 4-part inventory with exact `file:line` citations, **Lead MUST personally `read_file` all direct-change target files and core base classes / interface contracts** before planning in Pass 2 — never design from summaries alone.

### Pass 2: Single-Package Plan & Dispatch Contract (Disk as Bus)
- Strictly maintain **single-package rhythm** (one independently verifiable requirement = one package; never split per worker).
- Declare standalone markers in `01-plan.md` (read by engine-level hard hooks):
  ```markdown
  <!-- godkey-execution-mode: orchestrator -->
  <!-- godkey-lead-owned: src/routes/registry.py -->
  ```
  *(Only truly indivisible shared merge entrypoints belong in `godkey-lead-owned`; omit if none.)*
- Slice Workers by **durable domain/module boundaries** with non-overlapping file whitelists; serialize shared files or declare them in `godkey-lead-owned`.

### Pass 3: Context-Isolated Implementation & Anti-Sample-Overfitting Rule
- **Lead hands-off rule**: Lead MUST NOT directly edit business source files or enter multi-turn debug loops in Pass 3; all module slices and targeted debugging run in isolated `Worker` contexts.
- **Standards travel with write permissions**: Every Worker MUST directly read project core coding/testing standards and `SKILL.md` via `read_file` before writing its first line (hard-enforced by `PreToolUse` when engine hooks are installed).
- **Anti-sample-overfitting-patch rule**:
  - Never stuff domain keyword lists, sample-fitted regexes, magic blacklists, or ad-hoc patches into parser/rule/business code merely to turn known failing fixtures green;
  - If a Worker hits a real root cause or edge case uncovered by the plan, **STOP immediately and escalate with evidence to the Lead** so the design is fixed from first principles in Pass 2 — never hide design gaps behind stacked patches.

### Pass 4: Code Freeze + Fresh Stateless Blind Review + Independent Holdout Verification
1. **Mandatory Code Freeze**: Once all Workers report back and Lead inspects real `git diff`, **freeze the code** — zero edits or patches while reviewing or verifying.
2. **Lens A (Lead context-aware audit)**: Lead checks real `git diff` against `01-plan.md`, blueprints, contracts, security boundaries, and `ops/` assets — never accepting Worker verbal summaries at face value.
3. **Lens B (Fresh stateless blind reviewer subagent)**:
   - Dispatch a **physically read-only, brand-new context** blind-review agent;
   - **Zero context contamination**: Pass ONLY real `git diff`, complete list of added/modified files (including tests), and project standards paths; **NEVER** pass implementation chat history, author compromises, or "all green — please check off these 5 items" scorecards;
   - **Stateless re-review rule**: After substantial fixes or rule refactors, **spawn a brand-new clean blind-review context** — never reuse a primed reviewer conversation as a checkbox rubber stamp.
4. **Independent Unseen / Holdout Verification (Mandatory for rules, parsers, algorithms, data pipelines)**:
   - Never treat an implementer-authored fixed fixture JSON as final proof;
   - Under **Code Freeze**, run an independent read-only verification context against **zero-overlap unseen real samples or adversarial boundary cases**, surfacing **all discovered defects in one honest dump** (explicitly separating own design defects vs. upstream engine limitations) without patching mid-run.
5. **Rework loop**: Any P0/P1 or design defect -> Lead updates `01-plan.md` root-cause design if needed -> re-dispatches `Worker` to fix (**Lead does not hand-patch**) -> re-freezes and spawns a **fresh** blind reviewer (max 3 rounds; escalate per blocking invariants if exceeded).

### Pass 5: Anti-Good-News Delivery & Hard Gate Archiving
- **Anti-good-news ordering**: Both chat delivery and `04-review.md` MUST present:
  1. **Residual defects, concrete counterexamples, uncovered blind spots, and physical limitations FIRST** (never bury known own design defects inside "future production follow-ups");
  2. **Never declare `0 P0/P1/P2` or run `godkey_gate.py archive` while known own design defects remain**;
  3. **Verified highlights LAST**, followed by actual `godkey_gate.py check-sync` / `archive` `PASS` output run directly by the Lead.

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
Hard Discipline: Never copy broken windows; never stuff sample-fitted keyword/regex patches; escalate design gaps to Lead immediately.
Definition of Done (DoD): <targeted test / lint / typecheck commands>
Required Handback: ① Modified file list; ② Residual risks, plan conflicts, or uncovered gaps (FIRST); ③ Actual executed commands and raw outputs.
```

### Template 3: Fresh Stateless Blind Review Brief (Pass 4 Lens B)
```text
Role: Context-Free Independent Blind Reviewer (fresh stateless context, read-only)
Baseline: <project coding & testing standards paths>, <code-review.md path>
Objective Inputs ONLY (no author excuses or scorecards):
- Git baseline range: <base_commit>..HEAD (including uncommitted working-tree diff)
- Complete list of added/modified files (incl. tests): <file list>
Audit Focus:
1. Sample-overfitting keyword/regex patches, fake splits, test cheating, production test backdoors, copied broken windows;
2. Layering, dependency convergence, concurrency & verified framework constraints, localized edit hygiene, and pattern spread.
Hard Rules: Read-only (zero edits); report ALL P0/P1/P2/P3 defects (`file:line` + rule clause) and uncovered blind spots FIRST, compliant highlights LAST; return BLOCK on any open P0/P1.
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
- At Pass 4, the Lead likewise emits a ready-to-paste **Fresh Blind Review / Frozen Verification Brief** for a clean session, then reconciles real `git diff` and runs `godkey_gate.py` in the Lead session.

---

## 6. Engine-Level Hard Hook Guards (Anti-Compaction-Amnesia & Subagent Compliance)

Prompt rules alone cannot guarantee re-reading `SKILL.md` after context compaction or force subagents to read project standards. Install cross-harness engine guards in one command (see [hooks/README.md](../hooks/README.md)):

```bash
# Install Antigravity (.agents/hooks.json) and Claude Code (.claude/settings.json) guards
python <skill-path>/scripts/godkey_gate.py install-harness-hooks --harness all --project-root <root>
```

Powered by `godkey_gate.py guard` (active only in repos with `.godkey.json`; zero friction on pure reads or doc edits):
1. **Compaction recovery injection**: Detects `CHECKPOINT` / `compact` boundaries and injects GodKey invariants + active package paths once per compaction;
2. **Pre-edit hard block**: Blocks business source edits (`deny` / exit `2`) if `SKILL.md` / standards have not been read in the current window (or after the latest compaction);
3. **Automatic subagent protocol injection**: Prepends mandatory standards paths and role invariants into non-browser/image subagent prompts (isolating blind reviewers from implementation context and locking read-only roles from editing source);
4. **Lead hands-off guardrail**: Blocks Lead from directly editing non-`godkey-lead-owned` business source whenever an active package declares `<!-- godkey-execution-mode: orchestrator -->` (or `.godkey.json` sets `guard.blockLeadSourceEdits: true`).
