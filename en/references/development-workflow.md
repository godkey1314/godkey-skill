# Development Workflow

Applies to: new features, bug fixes, refactors, module additions, and architecture updates.

> **Split with `SKILL.md`**: `SKILL.md` defines gate pass/block criteria; this file defines the exact steps, output formats, and layering decision tables for Passes 0–5. Read this file in full before starting development work.

---

## Global Lock: Execute Pass 0 -> Pass 5 in order without skipping mandatory gates.

> **Role Boundaries & `auto` Orchestration Rule (see [Orchestration Mode](orchestration-mode.md))**:
> - **User is the true decision-maker; the main session is the Engineering Lead / Orchestrator**: Lead directly owns Pass 0, Pass 2 planning/slicing, Pass 4 real `git diff` verification, and Pass 5 gate archiving; broad cross-module Pass 1 recon may use a read-only `Explorer` to filter noise, provided **Lead directly `read_file`s all direct-change files and core base/interface contracts**;
> - **`auto` Orchestration routing**: When Pass 1 recon hits `.godkey.json` `orchestration` thresholds (default `>= 4` business files or `>= 2` modules), involves rule/parser/algorithm/core refactors, or the user opts in, enter Orchestration Mode — **Lead MUST NOT directly edit business source or debug in Pass 3**; dispatch isolated `Worker`s (who must self-read project standards & `SKILL.md` and never run `new`/`move`/`archive`); harnesses without subagents degrade gracefully to copy-paste fresh-session handoff briefs;
> - **Decision communication discipline**: Own internal engineering trade-offs directly; when a real business/scope/risk decision genuinely needs user sign-off, clearly state why, what actually happens after choosing (including trade-offs), and the Lead's default recommendation — never toss black-box A/B buttons.

---

## Pass 0: Blueprint, Standards & Authority Hierarchy Alignment (Gate 0 — Read Docs & Dependencies Only)

**Goal**: Prevent diving into local code patches before establishing a global business view, conflict-resolution precedence, architectural boundaries, and verified framework constraints.

### 1. Establish the Authority Hierarchy (Cure "Broken-Window Pattern Poisoning")

When project docs, actual framework behavior, and existing legacy code disagree, resolve conflicts strictly in this precedence order — **never copy legacy code that violates explicit standards as a pattern**:

| Priority | Authority Source | Conflict Resolution Rule |
|---|---|---|
| **1 (Highest)** | Explicit Project Standards / Architectural Contracts | Written layering, naming, security, and testing red lines — all new and modified code must comply |
| **2** | Actual Framework / Runtime Constraints | Verified against dependency version source code or official docs; if an **explicit standard conflicts with actual framework constraints**, trigger the blocking invariant to sync with the user and update the standard |
| **3** | Compliant Existing Style Patterns | Align with existing code organization, naming, and error-handling conventions **only when they do not violate Priorities 1 and 2**; non-compliant legacy code is a **broken window** — log it as debt rather than copying it |

### 2. Read Static Truth Documentation
- **`full` mode**: Read `06-standards/`, `03-architecture/`, relevant `04-feature-design/` docs, and `05-database/schema-snapshot.md`.
- **`lite` mode**: Read `01-project-overview.md`, `02-architecture-and-design.md`, and `03-standards.md`.
- **`external` mode**: Read existing repo `README.md`, `AGENTS.md`/`CLAUDE.md`, and `docs/`.
- If no project-specific coding standards exist, use `assets/templates/full/06-standards/coding-standards.md` from this skill as the baseline.
- Review the `.godkey.json` gate and orchestration summary (`qualityGates`, `scopeLimits`, `orchestration`, and `guard`) printed by `godkey_gate.py audit` so quality, scope, and orchestration guardrails are known before coding begins.

### 3. Check Active Change Context
- If `godkey_gate.py audit` lists a related active package under `02-active/`, **read its `01-plan.md` and `02-progress.md` first** and continue inside that package — never open a duplicate package.

### 4. Verify Tech Stack & Exact Framework Constraints (Anti-Hallucination)
1. Inspect dependency manifests (`pyproject.toml`, `package.json`, `go.mod`, `pom.xml`, etc.) and list key frameworks with exact versions.
2. Verify critical runtime constraints (concurrency safety, session/connection lifecycle, transaction propagation, serialization):
   - Source available locally -> inspect source directly;
   - Otherwise -> check official documentation for that exact version.
3. **Never guess framework behavior from training memory**; block and ask the user if unverifiable.

**Output**: Concrete, checkable **standards constraint list + framework constraint list + gate config summary** (never vague platitudes like "watch layering").

---

## Pass 1: Codebase Boundary Recon (Gate 1 — Read-Only Source)

**Goal**: Read complete code relationships with Pass 0 blueprints and the authority hierarchy in mind so the plan reflects reality rather than guesswork. **Read-only — do not edit code here.**

### Four Mandatory Traces
1. **Trace downward**: From entrypoints down the call chain to persistence or framework boundaries.
2. **Trace inheritance upward**: For any subclass/implementation touched, read the full base class / interface contracts.
3. **Trace callers upward**: Find every caller up to top-level entrypoints (HTTP routes, CLI commands, scheduled jobs, event handlers).
4. **Scan horizontally for patterns and verify compliance**: Inspect sibling modules to identify existing naming, layout, error handling, and test patterns; **audit every candidate against the Pass 0 authority hierarchy**, explicitly tagging non-compliant legacy implementations as **broken-window warnings** rather than pattern references.

### Output: Four-Part File Inventory (Mandatory — No Inventory = Incomplete Read)

```markdown
### Direct Changes
- `path/file_a.ext` — role: ..., intended change: ...

### Indirectly Affected (Upstream Callers)
- `path/file_b.ext` — role: ..., calls file_a

### Indirectly Affected (Downstream Dependencies / Base Classes / Interfaces)
- `path/base_x.ext` — role: base/interface, constraint: ...

### Compliant Pattern References / Broken-Window Warnings / Excluded
- `path/similar.ext` — compliant pattern reference: verified compliant with project standards for same-layer alignment
- `path/legacy_bad.ext` — broken-window warning: contains cross-layer SQL / bare magic values; DO NOT copy (log as open debt in progress log)
- `path/other.ext` — excluded: sibling file handling a different domain object
```

### Scope Classification (Decide Only After Tracing Root Cause!)

Based on the real recon above and `.godkey.json` `scopeLimits`:
- **Hotfix Path** (must satisfy **all 4** criteria):
  1. Modified business source files do not exceed `scopeLimits.hotfixMaxFiles` (default **1**, excluding test files);
  2. Localized, clear root cause (e.g., missing null guard, boundary condition fix, config typo fix);
  3. No changes to public API contracts, DB schema, dependencies, architectural layers, or **deployment config / env vars**;
  4. Not part of an ongoing multi-iteration package in `02-active/`.
  -> Skip Pass 2 package creation, proceed to Pass 3, and finish via `hotfix-log.md`.
- **Standard Feature Package Path**: Fails any criterion above (cross-file edits, new feature, refactor, architecture/DB/API/deployment change) -> must execute Pass 2, and simultaneously decide the execution mode against `.godkey.json` `orchestration` (see [Orchestration Mode](orchestration-mode.md)):
  - Single module and `< autoTriggerFiles` (default `< 4`) business files with no rule/parser/complex-chain risk -> **Single-Session Fast Path**;
  - Reaches `autoTriggerFiles` (default `4`) or `autoTriggerModules` (default `2`), touches rule/parser/algorithm/core refactors, or enabled by user/config -> **Enter Orchestration Mode** (Lead stays out of Pass 3 business coding; dispatch isolated Workers and run frozen stateless blind review).

---

## Pass 2: Single-Package Rhythm, Plan & Layering On Disk (Gate 2)

**Goal**: Lock the single-package scope, design, layering, split quality, and operational changes on disk. **No business code edits are allowed until the plan is written.**

### 1. Single-Package Rhythm & Package Creation (`full` / `lite` mode)
- **Single-package rhythm rule**: **One independently verifiable requirement = one feature package.**
  - Avoid stuffing loosely related requirements into an oversized mega-pipeline (if estimated changes touch more than a configured `scopeLimits.maxModulesPerPackage` — or more than 5 modules by default when unconfigured — or approach configured `scopeLimits.warnFiles` / `blockFiles`, confirm with the user to split into sequential independently verifiable feature packages);
  - Never fragment one cohesive requirement into interdependent per-worker sub-packages.
- Needs user sign-off before coding: `python <skill-path>/scripts/godkey_gate.py new <feature-name> --state draft --project-root <root>`
- Requirements already clear: `python <skill-path>/scripts/godkey_gate.py new <feature-name> --state active --project-root <root>`
- Continuing an active package in `02-active/`: update existing `01-plan.md` and `02-progress.md`.
- `external` mode: present the complete plan and layered change table in chat and confirm before editing.

### 2. Layering Decision Tree & Cross-Layer Pollution Check

Verify every planned line against the architecture doc:

```text
What does this code do?
├─ Routing / HTTP / input validation / response formatting -> Interface Layer
├─ Domain rules / workflow orchestration / transactions    -> Business Layer
├─ SQL / ORM / storage I/O / queue client                  -> Data / Infra Layer
├─ Pure math / stats / external API adapter                -> Capability Layer
├─ Logging / caching / auth cross-cutting concerns         -> Shared Middleware / Utility
└─ Cannot clearly explain its layer?                       -> Stop and rethink
```

| Pollution Pattern | Symptom | Fix |
|---|---|---|
| Data leakage upward | Business layer builds raw SQL or queries | Push down to data layer |
| Business leakage downward | Data layer contains business branching | Pull up to business layer |
| Bloated interface | Controller/router holds core orchestration | Push down to business layer |
| Resource tunneling | Borrowing sessions/clients via unrelated module | Inject explicit module dependency |
| Layer skipping | Interface calls data layer directly | Route through business layer |
| Inline heavy compute | Business/data layer embeds complex calculation | Extract to capability layer |

### 3. Dependency Convergence & Testability Check (Anti-Goodhart Design Gate)
Verify two conditions before finalizing the plan:
1. **Dependency-convergent true split**: When splitting a large module/file, confirm each new subunit has **cohesive responsibility, genuinely fewer external dependencies, and independent constructability/comprehension**. Slicing the same tightly coupled state and dependencies across multiple files via language syntax (e.g., mixins, partial extensions, stateless forwarding shells) purely to lower line counts is a **fake split** and is forbidden.
2. **Testability as a design signal**: Confirm every new/refactored unit can be unit-tested via **normal public construction and minimal real collaborators**. If testing requires bypassing constructors, suppressing type/lint checks, or hand-rolling in-memory fakes for underlying storage/frameworks, redesign right here in Pass 2 using one of two paths: ① extract a pure business logic unit; ② promote verification to the real integration test layer.

### 4. Orchestration Dispatch Boundary Contract (Fill When Entering Orchestration Mode or Parallel Execution)
When Pass 1 routes into [Orchestration Mode](orchestration-mode.md) or splits Pass 3 across parallel workers, declare mode markers and dispatch boundaries explicitly in `01-plan.md`:
- **Mode & lead-owned merge markers**: Write `<!-- godkey-execution-mode: orchestrator -->` on its own line in `01-plan.md` (enabling the engine hook guardrail against Lead editing business source); list any truly indivisible shared merge entrypoints via `<!-- godkey-lead-owned: path/to/shared.ext -->`;
- **Slice by durable domain/module boundaries**: Each worker owns a clear, non-overlapping list of durable file paths, responsibilities, and interface contracts;
- **No temporary / process-named files**: Never create temporary or process-named code/test files named after batches, waves, ticket IDs, or packages just to avoid parallel write conflicts;
- **Serialize shared files**: Whenever two streams must touch the same existing file (e.g., shared router registry, shared config entrypoint), serialize and merge or declare it in `godkey-lead-owned` for Lead consolidation;
- **Mandatory self-read & anti-sample-patching**: Use the standard dispatch brief templates in [Orchestration Mode](orchestration-mode.md), listing `SKILL.md`, project core coding/testing standards paths, and DoD commands; require workers to stop and escalate uncovered root causes rather than stuffing sample-fitted keyword/regex patches.

### 5. Write Plan to Disk
Complete `01-plan.md` (objectives, blueprint alignment, recon summary, layered change table, dependency convergence & testability check, impact & ops changes, testing focus, and optional dispatch boundaries) and record the Pre-Change Behavior Snapshot in `02-progress.md`.
If created in `01-draft/`, wait for user approval and run `python <skill-path>/scripts/godkey_gate.py move <feature-name> active --project-root <root>` before Pass 3.

---

## Pass 3: Disciplined Implementation, True Splits & Cleanup (Gate 3)

**Goal**: Execute strictly to plan and authority hierarchy, keep code and diffs clean, and contain all dynamic operational assets.

1. **Respect planned boundaries & orchestration isolation**: Edit only files listed in the Pass 2 change table; in Orchestration Mode, the Lead MUST NOT directly edit business source or debug in Pass 3; if scope must expand, update `01-plan.md` and notify the user first (workers report to the Lead — never edit outside assigned paths).
2. **Follow authority hierarchy & anti-sample-overfitting rule**: Align only with **compliant pattern references** verified in Pass 1; when encountering legacy broken windows, write new code per explicit project standards — never copy broken windows; **never stuff sample-fitted keyword lists, ad-hoc regexes, or stacked patches to turn known failing fixtures green** (escalate uncovered root causes to Pass 2 first-principles redesign).
3. **Minimal localized edit hygiene**: Make minimal, surgical edits to existing files; never rewrite entire existing files unnecessarily or mix in unrelated formatting churn (which pollutes `git diff` and impairs blind review).
4. **Dependency-convergent true splits & durable module placement**: Name and place new files by durable domain/module boundaries with cohesive responsibilities and converged dependencies; never fake-split or create temporary/process-named code or test files per task/batch/wave/ticket.
5. **One-way Production -> Test dependency**: Never plant null-checks, type probes, `if TESTING` switches, or relaxed validation branches in production code to accommodate test doubles.
6. **Cleanup discipline**: Delete obsolete fields, methods, imports, compatibility bridges, and tombstone comments immediately — zero "just in case" fallbacks.
7. **No drive-by refactors**: Log unrelated legacy hazards or broken-window debt in `02-progress.md` under Open Items & Residual Risks; do not mix them into this round.
8. **Store dynamic operational assets in `ops/`**:
   - Place migration SQL, one-off backfill/repair scripts, new env var notes, and rollout steps inside the package's `ops/` folder (`ops/01_alter_xxx.sql`, `ops/backfill.py`, `ops/deploy-notes.md`);
   - Never dump incremental migration SQL or temporary scripts into static `05-database/` or business source directories.
9. **Keep `02-progress.md` current**: Record completed work, multi-agent collection status (if applicable), key decisions, and pitfalls so future sessions resume effortlessly.

---

## Pass 4: Orthogonal Dual-Lens Review & Anti-Goodhart Testing (Gate 4)

**Goal**: Break implementer confirmation bias and athlete-as-referee fixture gaming using **Code Freeze + stateless orthogonal dual-lens review + independent unseen holdout verification + anti-good-news delivery**.

1. **Mandatory Code Freeze + Orthogonal Dual-Lens Review Loop** (see [Code Review](code-review.md) and [Orchestration Mode](orchestration-mode.md)):
   - **Code Freeze**: Zero edits or ad-hoc patches during review and verification — expose all real defects in one honest pass first;
   - **Lens A · Implementation Correctness & Contract Review (Lead Context-Aware)**: Lead verifies real `git diff` against `01-plan.md` and blueprints for business rules, state machines, boundaries, external contracts, and security (never trusting Worker verbal summaries);
   - **Lens B · Fresh Stateless Blind Diff Hygiene Review (Detached from Implementation Context)**: Inspect strictly from real `git diff`, complete list of added/modified files (including tests), and project standards — never feeding implementation chat history, author excuses, or "all green — verify these 5 items" scorecards (in orchestration setups, run by a physically read-only independent blind reviewer, spawning a **brand-new clean context** after major fixes); actively hunt for **sample-overfitting keyword/regex patches**, fake splits, broken-window copying, test cheating, and production backdoors;
   - **Pattern spread & rework loop**: Sweep sibling files for every discovered defect pattern (separating current-round must-fix defects from legacy debt to log); cite concrete evidence; send current-round violations back to Workers to fix (Lead never hand-patches) -> re-freeze and verify in a **fresh** blind context until zero remain (max 3 rounds; escalate if exceeded);
   - **Anti-good-news persistence**: Write conclusions into `04-review.md` **residual defects & uncovered blind spots FIRST, verified highlights LAST**; never declare `0 P0/P1/P2` or enter Pass 5 archive while known own design defects remain (even disguised as "future follow-ups").
2. **Anti-Goodhart Testing & Independent Unseen Holdout Verification**:
   - Follow [Testing Workflow](testing-workflow.md) to verify real chains and observable business behavior; for rule/parser/algorithm/data-pipeline work, execute independent frozen-code verification against **zero-overlap unseen real samples or adversarial edge cases** (never rely solely on implementer-fitted fixture JSON), and record results in `03-test.md`.

---

## Pass 5: Static Truth Sync + Unified Quality & Scope Gate (Gate 5 — Hard Gate)

**Goal**: Let the deterministic CLI verify **static truth sync + `scopeLimits` guardrails + `qualityGates` quality checks** in one shot — all three must pass to `PASS`, eliminating verbal rubber-stamping.

### 1. Synchronize Affected Static Truth Snapshots
- Feature/API/business rules changed -> update `04-feature-design/` (`lite`: `02-architecture-and-design.md`)
- Layers/module boundaries/stack changed -> update `03-architecture/` (`lite`: `02-architecture-and-design.md`)
- Schema changed or `ops/` contains DDL `.sql` -> update `05-database/schema-snapshot.md` & `init_tables.sql` (`lite`: `02-architecture-and-design.md`)
- Env vars / deployment changed -> update `07-deployment/` (`lite`: `01-project-overview.md`)
- `external` mode -> update affected existing repo `README.md` / `docs/`

> If a change genuinely does not affect a static doc category (e.g., pure internal cleanup), add an auditable waiver on its own line in `02-progress.md`:
> `<!-- doc-sync-waiver: featureDocs|archDocs|dbDocs|opsDocs | concrete reason (min 12 chars) -->`
> **Note**: Waivers apply **only to static doc sync and doc artifacts**. Configured **`qualityGates` and `scopeLimits` blocking thresholds in `.godkey.json` can never be waived and have no CLI bypass flags**.

### 2. Run the Deterministic Gate CLI & Show Actual `PASS` Output

The commands below **uniformly execute static sync + `scopeLimits` guardrails + `qualityGates` quality checks** per `.godkey.json` (pure doc edits automatically skip `qualityGates` in `commit`/`strict`/`hotfix`; feature `archive` always runs them; standalone `review` packages skip them):

- **Mid-iteration checkpoint (feature spans more sessions)**:
  ```bash
  python <skill-path>/scripts/godkey_gate.py check-sync --package <pkg> --mode commit --project-root <root>
  ```
- **Feature complete (mandatory archive gate)**:
  ```bash
  python <skill-path>/scripts/godkey_gate.py archive <pkg> --project-root <root>
  ```
- **Hotfix complete (enforces business files ≤ `hotfixMaxFiles` + hotfix log + matching quality gates)**:
  ```bash
  python <skill-path>/scripts/godkey_gate.py hotfix --title "..." --symptom "..." --root-cause "..." --files "..." --verify "..." --project-root <root>
  python <skill-path>/scripts/godkey_gate.py check-sync --mode hotfix --project-root <root>
  ```
- **External repo complete**:
  ```bash
  python <skill-path>/scripts/godkey_gate.py check-sync --project-root <root>
  ```
- **Pause / shelve an experiment**:
  ```bash
  python <skill-path>/scripts/godkey_gate.py move <pkg> paused --reason "<why paused>" --project-root <root>
  ```

Task completion is permitted **only** after the CLI outputs **`PASS`** (with zero `scopeLimits` blocks and all required `qualityGates` passing) and you show the real output to the user.

---

## Refactoring Rules

1. **Understand the existing design first**: Know why it was built that way and map every downstream dependent before editing.
2. **Clean cut, no transition shims**: Do not leave dual-track legacy compatibility paths inside a refactor package.
3. **Sync architecture docs before archiving**: Update static architecture snapshots whenever module boundaries or dependency directions change.
4. **Dependency convergence verification (Anti-Fake-Split)**: Upon completion, verify every newly split module/subunit has cohesive responsibility, genuinely reduced external dependencies, and independent public construction/testing — never pass off syntax-only file slicing to hit line-count targets.
