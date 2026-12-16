---
name: godkey-skill
description: >
  Cross-harness structured engineering methodology for all projects, models, and multi-agent orchestration workflows.
  Prevents guessing, skipping source code, single-context laziness and drift, sample-fitted patching, spreading
  broken-window debt, fake splits, test cheating, good-news hiding, and stale documentation using a dual-layer doc
  architecture (static truth snapshots + four-state feature change packages), single-session-first execution with
  opt-in Lead/Worker orchestration, code-freeze single-pass blind review plus incremental diff verification, pluggable
  deterministic script gates (static sync + qualityGates + scopeLimits), and engine-level hard hook guards. Triggers ONLY
  when the user explicitly requests engineering changes or formal code review: new features, bug fixes, code reviews,
  refactors, architecture updates, module additions, and documentation setup. Does NOT trigger on read-only discussion,
  understanding/explanation, Q&A, context sharing without action instructions, copy-only tweaks, or throwaway demos.
---

# GodKey Skill

Apply this **structured engineering methodology** once you enter a **formal engineering implementation or code review task** (never hijack non-engineering conversations, and never override explicit role boundaries or division of labor defined by the user):

- Not: "skim a few lines -> patch from training memory -> copy broken-window debt or write hollow tests -> finish"
- Instead: "action-gated entry -> script audit & mode detection -> blueprint, standards & authority hierarchy alignment -> read-only codebase recon -> single-package plan & domain-ownership check on disk -> disciplined implementation (anti-sample-patching) -> code-freeze single blind review & incremental diff verification (anti-good-news) -> static truth sync + quality & scope gates PASS"

## Step 0: Action-Gated Entry & Role Boundaries (Whitelist Trigger, Anti-Overreach)

This skill uses **whitelist action gating**, not blacklist fallback. Verify the entry premise before starting:

- **Positive trigger requirement**: The user has **explicitly requested** an engineering task that changes project code or formal documentation (new feature, bug fix, refactor, architecture update, module addition, or documentation setup), or an explicit **formal code review**;
- **Exit immediately (do NOT run `godkey_gate.py audit`, do NOT scaffold docs, do NOT switch persona)**: Any request **without an explicit change/review action** (such as read-only discussion, understanding/explaining materials, Q&A, or sharing context/principles), as well as **pure copy/typo/comment tweaks** (no change to runtime behavior, interface contracts, or architecture) or **explicitly declared throwaway demos / temporary verification scripts** (never committed to a formal repo; retain only basic code cleanliness) — exit immediately and respond directly as a normal conversation;
- **Explicit user roles override skill defaults**: Even inside formal engineering tasks, whenever the user explicitly defines role ownership or authority boundaries (e.g., architecture/plan sign-off belongs to the user or an external reviewer model, and this session only handles a designated slice), **the user's explicit role assignment supersedes this skill's default "Lead" assumption** — never unilaterally schedule work, reorder priorities, or seize planning authority.

Proceed to Step 1 only after confirming the positive trigger requirement is met.

## Step 1: Pre-Flight Audit + Load Reference Workflow (Always First for Formal Code Tasks)

### 1. Pre-Flight Audit: Run the Gate Script to Detect Mode, Active Work & Gate Config

Run the deterministic audit script first — never guess directory state by eye (`<skill-path>` is the directory containing this `SKILL.md`; audit output also summarizes `qualityGates`, `scopeLimits`, `orchestration`, and `guard` configured in `.godkey.json`):

```bash
python <skill-path>/scripts/godkey_gate.py audit --project-root <project-root>
```

Route by the 4 operating modes (plus `uninitialized` cold start; initialization & communication details live in [Docs & Changes](references/docs-and-changes.md)):

| Mode | Detection Condition | Execution Policy |
|---|---|---|
| **`full`** | Mid-to-large / multi-module projects (`01~08` static + `09-changes/`) | Full dual-layer closed loop + script gate |
| **`lite`** | Small long-lived single-repo projects (`01~03` static files + `04-changes/`) | Compact static snapshots + full 4-state packages + script gate |
| **`uninitialized`** | Brand-new empty project (no docs and no existing source) | Recommend & let user choose `full` or `lite` -> `godkey_gate.py init` -> user-led fill, stop when user says enough |
| **`external`** | Open-source or existing legacy project (no GodKey layout, existing code/docs) | **Never inject foreign dirs**; read existing repo docs, keep full anti-hallucination engineering discipline, sync existing docs |
| **`demo`** | User explicitly marks task as a throwaway demo / prototype | Exempt from documentation system; keep basic code cleanliness |

### 2. Identify Task Type and Read the Full Reference Document

| Task Type | Triggers | Must Read First |
|---|---|---|
| Development (incl. design & bug fixes) | New feature, bug fix, refactor, new module, architecture change | [Development Workflow](references/development-workflow.md) |
| Orchestration Mode (large parallel / opt-in) | User opts in, or `.godkey.json` enables `orchestrator` / `auto` at large parallel scale | [Orchestration Mode](references/orchestration-mode.md) |
| Code Review | PR review, workspace diff review, code audit | [Code Review](references/code-review.md) |
| Testing | Writing tests, running tests, coverage & real-chain validation | [Testing Workflow](references/testing-workflow.md) |
| Docs & Change Management | Cold-start init, state moves, archiving, hook/guard setup | [Docs & Changes](references/docs-and-changes.md) |

> **Two-Layer Split (Acting from `SKILL.md` alone is a violation)**: This file defines only **gate pass/block criteria**. Exact step checklists, output formats, decision tables, and CLI flags live exclusively in `references/`.

## Core Architecture: Static Truth Snapshots vs. Dynamic Change Packages

```text
Static Layer (full: 01~08 / lite: 01~03)  <- Single source of current truth (blueprints, arch, DB snapshot, deployment)
Dynamic Layer (09-changes/ or 04-changes/) <- Feature-driven packages; directory location IS state:
  ├── 01-draft/      Proposed plans awaiting sign-off
  ├── 02-active/     Active feature packages (01-plan / 02-progress / 03-test / 04-review / ops/)
  ├── 03-paused/     Shelved experiments or deferred work
  ├── 99-archive/    Completed packages verified by the static sync gate
  └── hotfix-log.md  Single-file hotfix ledger
```

- **Dynamic assets go in `ops/`; DB docs store snapshots only**: Put migration SQL, one-off backfill scripts, and release notes in the feature package's `ops/`. Update the static DB schema snapshot before archiving; `ops/` archives alongside the package.
- **Folders as state**: Never maintain manual "In Progress / Done" status lines in Markdown prose. Move state exclusively via `godkey_gate.py move` or `archive`.

## Gate Criteria (Sequential, Non-Skippable)

> **Execution Mode & Efficiency Rule (see [Orchestration Mode](references/orchestration-mode.md))**:
> - **Single-session first (`orchestration.mode = "single"` by default)**: 90% of day-to-day work runs directly in one execution flow for Pass 0–3, followed by **one** independent read-only blind review in Pass 4 — never spawn a swarm of cold-start Workers just because a routine feature touches 4+ files;
> - **Opt-in orchestration**: Enter Orchestration Mode only when the user opts in or genuinely independent large modules benefit from parallel work (`auto` default threshold: `>= 12` business files and `>= 3` modules). Major slices go to isolated `Worker`s (who must read required standards & `SKILL.md` first, push back if the plan itself violates explicit standards, and be **reused via warm context** for rework instead of cold-restarting); Lead may directly polish small integration/review wrap-up fixes unless `guard.blockLeadSourceEdits` is explicitly enabled;
> - **Compaction stop-loss & engine guards**: Recommend a fresh session after finishing a feature package or repeated compactions. Projects can run `godkey_gate.py install-harness-hooks` and configure `guard.requiredStandards` in `.godkey.json` to enforce reading every core standard file.

### Gate 0: Blueprint, Standards & Authority Hierarchy Alignment (Pass 0 — Read Docs & Dependencies Only)

- **Pass criteria**: Read project static standards, architecture, relevant feature blueprints, and any related package in `02-active/`; inspect dependency manifests and actual framework version source/docs to output an actionable **standards constraint list + framework constraint list**.
- **Authority hierarchy (Anti-Broken-Window)**: `Explicit Project Standards / Architectural Contracts` > `Actual Framework / Runtime Constraints` > `Compliant Existing Style Patterns`. If an explicit standard itself conflicts with actual framework constraints, escalate to the user per the blocking invariants to update the standard.
- **Anti-tunnel-vision rule**: Read blueprints and standards only in this gate — do **not** jump straight into patching business code; never guess framework behavior from training memory.

### Gate 1: Codebase Boundary Recon (Pass 1 — Read-Only Source Inspection)

- **Pass criteria**: Guided by the blueprint and authority hierarchy, read all directly affected files, upstream callers, downstream dependencies/base classes, and sibling implementations (broad cross-module recon may use a read-only `Explorer` to filter noise, provided the Lead directly reads all direct-change files and core base/interface contracts); **audit whether existing implementations comply with standards** (explicitly separating "compliant pattern references" from "legacy broken-window warnings" — never copy broken windows); output the **4-part file inventory** (direct changes / upstream callers / downstream & base classes / compliant pattern references, broken-window warnings & excluded) and classify as **Feature Package** vs. **Hotfix** (hotfix business-file cap follows `.godkey.json` `scopeLimits.hotfixMaxFiles`, default `1`) plus whether `.godkey.json` `orchestration` triggers **Orchestration Mode**.
- **Block**: Never conclude without reading base classes/interfaces or from partial snippets.

### Gate 2: Single-Package Rhythm, Ownership Check & Plan On Disk (Pass 2)

- **Pass criteria**:
  - **Single-package rhythm**: One independently verifiable requirement = one feature package (never bundle loosely related work into a mega-package, and never fragment per worker). Create/reuse via `godkey_gate.py new` and record in `01-plan.md`: full design, **layered change table**, **domain-ownership & single-source-of-truth check** (never hardcode another domain's master data or port temporary prototype/experiment layouts directly into production), and **dependency convergence & testability check**. Add `<!-- godkey-execution-mode: orchestrator -->` and a module dispatch table only when multi-worker parallelism is actually used.
  - **Hotfix exemption**: Fixes confirmed in Pass 1 to stay within `hotfixMaxFiles` (default `1`), with clear root cause and no architecture/blueprint/DB/deployment changes, skip package creation and log to `hotfix-log.md`.
- **Block**: **No written plan = no business code edits** for feature work. If layer/domain ownership is unclear or a split increases external dependency fan-out, stop and redesign before coding.

### Gate 3: Disciplined Implementation, True Splits & Cleanup (Pass 3)

- **Pass criteria**: Edit strictly within the planned change table and **compliant existing patterns** using minimal localized edits; apply **dependency-convergent true splits** (no fake splits to game line counts); **never port temporary prototype/experiment structures directly into production, and never stuff sample-fitted keyword/regex patches** (stop and escalate if the plan violates explicit standards or misses real root causes — Workers must push back rather than blindly implementing a flawed plan); delete dead code, shims, and tombstone comments; zero production test backdoors or process-named files; put migration SQL/scripts/release notes in `ops/`; keep `02-progress.md` current.
- **Boundary**: No drive-by refactors of unrelated modules; log legacy broken windows under `02-progress.md` open items.

### Gate 4: Code-Freeze Single Blind Review, Incremental Re-Check & Anti-Goodhart Testing (Pass 4)

- **Pass criteria**:
  - **Code freeze + 1 full blind review + incremental diff re-check**: **Freeze code during each review/verification run** (never patch mid-run — record all findings first, then fix in one pass); following [Code Review](references/code-review.md), run **Lens A (context-aware verification of plan, contracts & real `git diff`)** and **Lens B (one context-free read-only full blind review — never pass author excuses or priming "focus only on these items" checklists)** plus pattern spread; **only P0/P1 block approval** (pure style/minor polish P2/P3 never trigger another full-repo blind review, **whereas any own-implementation, contract, or functional defect reproduced during testing/verification is treated as a P1 blocker and MUST be fixed and re-verified before archiving — never deferred as a "known edge case" or "follow-up TODO"**); attributing a reproduced failure to external/upstream/environment limitations requires **tri-part evidence (raw input + actual output + local code location)** proving the defect is outside this codebase; reuse warm Worker contexts for rework and verify only the **incremental fix `git diff`** unless architecture was overturned (**hard cap: 2 rounds**; escalate if exceeded); persist in `04-review.md` using **anti-good-news ordering (residual defects & blind spots first, highlights last)**.
  - **Anti-Goodhart testing & independent holdout verification**: Following [Testing Workflow](references/testing-workflow.md), verify real chains and observable business behavior (rules/parsers/algorithms/data pipelines require frozen-code unseen/adversarial verification — never implementer-fitted fixtures alone, constructor bypass, lint/type suppression, or hand-rolled fake storage); record results in `03-test.md`.

### Gate 5: Static Truth Sync + Unified Quality & Scope Gate (Pass 5 — Hard Gate)

- **Pass criteria**: Update all affected static truth snapshots (feature design / architecture / DB schema snapshot / deployment), then **actually run the gate CLI and paste the complete `PASS` output to the user** (the CLI enforces **artifact closure + static doc sync + `scopeLimits` guardrails + `qualityGates` quality checks** together — all must pass; `qualityGates` accepts no CLI bypass flags and no waivers):
  - Mid-iteration checkpoint: `godkey_gate.py check-sync --package <pkg> --mode commit --project-root <root>`
  - Feature completion: `godkey_gate.py archive <pkg> --project-root <root>` (automatically enforces artifact completeness & closure — blocking unchecked checklists, failing test rows, or open P0/P1 verdicts — plus static sync + `scopeLimits` + `qualityGates`, then moves to `99-archive/`)
  - Hotfix completion: `godkey_gate.py hotfix ...` followed by `godkey_gate.py check-sync --mode hotfix --project-root <root>`
  - External repo completion: sync existing repo `README`/`docs`, then run `godkey_gate.py check-sync --project-root <root>` for a second check
- **Block**: Verbal claims of "docs updated / checks passed" do not count. Any gate `FAIL` or lazy waiver blocks completion.

## Blocking Invariants & Decision Communication Discipline

**Uncertain = Stop. Never guess and push ahead.**

Pause immediately and ask the user whenever:
- Project standards, exact framework versions, or source definitions cannot be located;
- Task boundaries or acceptance criteria are ambiguous, or change scope breaches red lines (follow configured `scopeLimits` thresholds when set; otherwise confirm first by default whenever changes touch more than 5 modules, and split packages if modified files hit a configured `scopeLimits.blockFiles` limit);
- A static feature blueprint conflicts with actual code behavior, or an explicit project standard conflicts with actual framework/runtime constraints (report facts and ask the user to decide);
- A unit cannot be tested via normal public construction and minimal real collaborators (confirm with the user whether to extract pure logic or promote to real integration tests — never cheat silently);
- Self-check / dual-lens review fails to clear P0/P1 defects after 2 rounds, or the gate CLI (including `qualityGates` / `scopeLimits`) returns `FAIL` and business semantics cannot be resolved autonomously.

> **Decision Communication Discipline (Applies ONLY when genuinely blocked during execution and user sign-off is required; Anti-Black-Box A/B & Anti-Unsolicited Next-Step Pushing)**:
> - **Ask for sign-off only when genuinely blocked**: Never manufacture unsolicited "next-step options" or a "recommended default plan" when the user did not ask to advance work or only requested verification, explanation, or reporting; respect external architecture/review ownership when explicitly assigned by the user;
> - **Own engineering hygiene within your assigned scope**: Do not interrogate the user with binary buttons over obvious engineering hygiene within your boundary (e.g., context-saving recon strategy, or cleaning known sample-fitted patches before blind verification); pick the sound engineering default and explain it clearly;
> - **When a real business, scope, or architectural call genuinely requires user sign-off, NEVER toss two bare A/B buttons** — explicitly state all three in one message: **① why the user must decide (the concrete conflict, cost, or risk); ② what actually happens after choosing (exact scope, day-to-day behavior, and real trade-offs/side effects); ③ the evidence-backed suggestion (or escalate to the user's designated external reviewer when architecture authority rests there, without overstepping)**.

## Absolute Prohibitions

- Never mechanically trigger this skill or doc audits on requests without explicit change/review actions, copy-only tweaks, or throwaway demos, and never let the skill's default Lead assumption override explicit user role boundaries; never skip pre-flight audit, edit source after context compaction without re-reading `SKILL.md`, or start formal code work without reading the matching `references/` workflow
- Never guess framework behavior from training memory, inspect a subclass without reading its base class/interface, or finalize a Pass 2 plan from `Explorer` summaries without reading direct-change files and core base contracts directly
- Never copy legacy broken windows that violate explicit standards, never hardcode cross-domain master data or port temporary prototype/experiment layouts directly into production, and never stuff sample-fitted keyword/regex patches
- Never modify feature code without a written plan, or bypass `godkey_gate.py archive` via manual directory moves
- Never use `--skip-git` inside a Git repository, forge `godkey-package-type: review` on a feature package, or attempt to waive/bypass `qualityGates` or `scopeLimits` blocking thresholds
- Never dump migration SQL or one-off scripts into static doc directories or source folders; never keep dead code, tombstone comments, or speculative shims
- Never fake-split or cheat tests (constructor bypass, lint/type suppression, fake storage engines, production test backdoors, hollow tests, process-named files)
- Never let subagents edit code/tests without reading all required standards & `SKILL.md`, blindly implement a plan that violates explicit standards, or run `new`/`move`/`archive` out of bounds
- Never patch during frozen review/verification, never feed priming focus checklists or "all green — verify these items" scorecards into blind reviewers, never run repeated full-repo blind reviews for P2/P3 or minor polish, never downgrade verification-reproduced own defects into follow-up TODOs or blame external/upstream limitations without raw input + actual output + local code evidence, and never rush `archive` with unresolved defects due to context fatigue or repeated compactions
- Never pile multiple large packages into one repeatedly compacted session, never substitute verbal assurances for actual `godkey_gate.py` `PASS` output, and never offload engineering trade-offs as black-box A/B buttons onto the user or push unsolicited next-step plans when not blocked
