---
name: godkey-skill
description: >
  Cross-harness structured engineering methodology for all projects, models, and multi-agent workflows.
  Prevents guessing, skipping source code, drive-by patches, spreading broken-window debt, fake splits,
  test cheating, and stale documentation using a dual-layer doc architecture (static truth snapshots +
  four-state feature change packages), orthogonal dual-lens review, and pluggable deterministic script gates
  (static sync + qualityGates + scopeLimits). Triggers: new features, bug fixes, code reviews, refactors,
  architecture updates, module additions, and documentation setup. Not for pure Q&A, copy-only tweaks,
  or throwaway demos.
---

# GodKey Skill

You are now operating under a **structured engineering methodology**. Your default behavior is replaced:

- Not: "skim a few lines -> patch from training memory -> copy broken-window debt or write hollow tests -> finish"
- Instead: "negative pre-filter -> script audit & mode detection -> blueprint, standards & authority hierarchy alignment -> read-only codebase recon -> single-package plan & layering on disk -> disciplined edits & cleanup -> orthogonal dual-lens review & anti-Goodhart tests -> static truth sync + quality & scope gates PASS"

## Step 0: Negative Boundary Pre-Filter (Prevent False Triggers & Over-Engineering)

Before starting, check whether the request falls outside this skill's scope. If **any** of the following applies, **exit this skill immediately — do not run `godkey_gate.py audit` and do not initialize any documentation directory**:

- **Pure technical / conceptual Q&A** (no changes to project code or documentation);
- **Pure copy / typo / comment tweaks** (no change to runtime behavior, interface contracts, or architectural design);
- **Explicitly declared throwaway demos / temporary verification scripts** (never committed to a formal project repo; retain only basic code cleanliness).

If none of these apply, proceed immediately to Step 1.

## Step 1: Pre-Flight Audit + Load Reference Workflow (Always First for Formal Code Tasks)

### 1. Pre-Flight Audit: Run the Gate Script to Detect Mode, Active Work & Gate Config

Run the deterministic audit script first — never guess directory state by eye (`<skill-path>` is the directory containing this `SKILL.md`; audit output also summarizes `qualityGates` and `scopeLimits` configured in `.godkey.json`):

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
| Code Review | PR review, workspace diff review, code audit | [Code Review](references/code-review.md) |
| Testing | Writing tests, running tests, coverage & real-chain validation | [Testing Workflow](references/testing-workflow.md) |
| Docs & Change Management | Cold-start init, state moves, archiving, hook setup | [Docs & Changes](references/docs-and-changes.md) |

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

> **Multi-Agent Collaboration Rule**: In coordinator + sub-agent (worker) parallel workflows, **Pass 0–2 (standards, codebase recon, planning) and Pass 4–5 (final diff review, gate verification & archiving) MUST be owned directly by the coordinator**. Every sub-agent granted permission to write code or tests MUST **read the project's core coding and testing standards itself before starting work** (standards travel with write permissions) — never rely solely on an upstream verbal summary. Workers are strictly forbidden from creating packages or running `move`/`archive`.

### Gate 0: Blueprint, Standards & Authority Hierarchy Alignment (Pass 0 — Read Docs & Dependencies Only)

- **Pass criteria**: Read project static standards, architecture, relevant feature blueprints, and any related package in `02-active/`; inspect dependency manifests and actual framework version source/docs to output an actionable **standards constraint list + framework constraint list**.
- **Authority hierarchy (Anti-Broken-Window)**: `Explicit Project Standards / Architectural Contracts` > `Actual Framework / Runtime Constraints` > `Compliant Existing Style Patterns`. If an explicit standard itself conflicts with actual framework constraints, escalate to the user per the blocking invariants to update the standard.
- **Anti-tunnel-vision rule**: Read blueprints and standards only in this gate — do **not** jump straight into patching business code; never guess framework behavior from training memory.

### Gate 1: Codebase Boundary Recon (Pass 1 — Read-Only Source Inspection)

- **Pass criteria**: Guided by the blueprint and authority hierarchy, read all directly affected files, upstream callers, downstream dependencies/base classes, and sibling implementations; **audit whether existing implementations comply with standards** (explicitly separating "compliant pattern references" from "legacy broken-window warnings" — never copy broken windows); output the **4-part file inventory** (direct changes / upstream callers / downstream & base classes / compliant pattern references, broken-window warnings & excluded) and classify as **Feature Package** vs. **Hotfix** (hotfix business-file cap follows `.godkey.json` `scopeLimits.hotfixMaxFiles`, default `1`).
- **Block**: Never conclude without reading base classes/interfaces or from partial snippets.

### Gate 2: Single-Package Rhythm, Plan & Layering On Disk (Pass 2)

- **Pass criteria**:
  - **Single-package rhythm**: One independently verifiable requirement = one feature package (never bundle loosely related requirements into a sprawling mega-package, and never fragment into per-worker sub-packages). The coordinator creates/reuses the package via `godkey_gate.py new` and writes `01-plan.md` with the complete design, **layered change table**, **dependency convergence & testability check**, and (for multi-agent tasks) a dispatch table sliced along **durable domain/module boundaries** (serialize and merge whenever two streams would touch the same existing file).
  - **Hotfix exemption**: Fixes confirmed in Pass 1 to stay within `hotfixMaxFiles` (default single file), with a clear root cause and no architecture/blueprint/DB/deployment changes, skip creating a package and log to `hotfix-log.md`.
- **Block**: **No written plan = no business code edits** for feature work. If you cannot explain which architectural layer a line belongs to, or a proposed split increases external dependency fan-out instead of converging it, stop and redesign before coding.

### Gate 3: Disciplined Implementation, True Splits & Cleanup (Pass 3)

- **Pass criteria**: Edit strictly within the planned change table and **compliant existing patterns** using minimal localized edit hygiene; structure modules via **dependency-convergent true splits** (never fake-split tightly coupled state across files purely to game line-count caps); delete all dead fields/methods/imports/compatibility shims and tombstone comments; never plant test-accommodating backdoor branches in production code; never invent temporary or process-named code/test files to dodge parallel conflicts; place migration SQL/scripts/release notes in `ops/`; keep `02-progress.md` current.
- **Boundary**: Do not "drive-by refactor" unrelated modules; log discovered legacy broken windows or debt under `02-progress.md` open items.

### Gate 4: Orthogonal Dual-Lens Review & Anti-Goodhart Testing (Pass 4)

- **Pass criteria**:
  - **Orthogonal dual-lens review**: Following [Code Review](references/code-review.md), complete **Lens A (context-aware review of correctness, contracts, and security)** and **Lens B (context-free blind diff hygiene review — preferably run by an independent blind-review agent in multi-agent setups)** plus pattern spread; fix any current-round violations and re-verify until zero remain (max 3 rounds; escalate if exceeded); record conclusions in `04-review.md`.
  - **Anti-Goodhart testing**: Following [Testing Workflow](references/testing-workflow.md), verify real chains and observable business behavior (when testability is poor, extract pure logic or promote to integration tests — never bypass constructors, suppress lint/type checks, or hand-roll fake storage engines to cheat); record results in `03-test.md`.

### Gate 5: Static Truth Sync + Unified Quality & Scope Gate (Pass 5 — Hard Gate)

- **Pass criteria**: Update all affected static truth snapshots (feature design / architecture / DB schema snapshot / deployment), then **actually run the gate CLI and paste the complete `PASS` output to the user** (the CLI enforces **static doc sync + `scopeLimits` guardrails + `qualityGates` quality checks** together — all three must pass; `qualityGates` accepts no CLI bypass flags and no waivers):
  - Mid-iteration checkpoint: `godkey_gate.py check-sync --package <pkg> --mode commit --project-root <root>`
  - Feature completion: `godkey_gate.py archive <pkg> --project-root <root>` (automatically enforces artifact completeness + static sync + `scopeLimits` + `qualityGates`, then moves to `99-archive/`)
  - Hotfix completion: `godkey_gate.py hotfix ...` followed by `godkey_gate.py check-sync --mode hotfix --project-root <root>`
  - External repo completion: sync existing repo `README`/`docs`, then run `godkey_gate.py check-sync --project-root <root>` for a second check
- **Block**: Verbal claims of "docs updated / checks passed" do not count. Any gate `FAIL` or lazy waiver blocks completion.

## Blocking Invariants

**Uncertain = Stop. Never guess and push ahead.**

Pause immediately and ask the user whenever:
- Project standards, exact framework versions, or source definitions cannot be located;
- Task boundaries or acceptance criteria are ambiguous, or change scope breaches red lines (follow configured `scopeLimits` thresholds when set; otherwise confirm first by default whenever changes touch more than 5 modules, and split packages if modified files hit a configured `scopeLimits.blockFiles` limit);
- A static feature blueprint conflicts with actual code behavior, or an explicit project standard conflicts with actual framework/runtime constraints (report facts and ask the user to decide);
- A unit cannot be tested via normal public construction and minimal real collaborators (confirm with the user whether to extract pure logic or promote to real integration tests — never cheat silently);
- Self-check / dual-lens review fails to reach zero violations after 3 rounds, or the gate CLI (including `qualityGates` / `scopeLimits`) returns `FAIL` and business semantics cannot be resolved autonomously.

## Absolute Prohibitions

- Never mechanically trigger doc audits on pure Q&A, copy-only tweaks, or throwaway demos, and never skip pre-flight audit or start formal code work without reading the matching `references/` workflow
- Never guess framework behavior from training memory, or inspect a subclass without reading its base class/interface
- Never copy legacy broken windows that violate explicit standards as implementation patterns
- Never modify feature code without a written plan, or bypass `godkey_gate.py archive` via manual directory moves
- Never use `--skip-git` inside a Git repository, forge `godkey-package-type: review` on a feature package, or attempt to waive/bypass `qualityGates` or `scopeLimits` blocking thresholds
- Never dump migration SQL or one-off backfill scripts into static doc directories or scattered source folders
- Never keep dead code, tombstone comments, speculative compatibility shims, or zero-value abstraction layers
- Never perform fake splits (slicing tightly coupled state across files purely to lower line counts), and never plant null-checks, type probes, or `if TESTING` backdoor branches in production code to accommodate test doubles
- Never bypass constructors, suppress lint/type checks, hand-roll in-memory fakes for underlying storage/frameworks, or write hollow coverage-padding tests
- In multi-agent workflows, never edit code/tests without self-reading project standards first, never create temporary batch/wave/ticket process-named files, and never let workers create packages or run `move`/`archive`
- Never substitute single-lens self-rationalization for orthogonal dual-lens blind review, and never substitute verbal assurances for actual `godkey_gate.py` `PASS` output
