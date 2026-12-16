# Development Workflow

Applies to: new features, bug fixes, refactors, module additions, and architecture updates.

> **Split with `SKILL.md`**: `SKILL.md` defines gate pass/block criteria; this file defines the exact steps, output formats, and layering decision tables for Passes 0–5. Read this file in full before starting development work.

---

## Global Lock: Execute Pass 0 -> Pass 5 in order without skipping mandatory gates.

> **Execution Mode Rule (see [Orchestration Mode](orchestration-mode.md))**:
> - **Single-session first (`orchestration.mode = "single"` by default)**: Routine features run directly through Pass 0–3 in one execution flow, followed by **one** independent read-only blind review in Pass 4 — never shatter normal cross-file edits into cold-start Workers;
> - **Opt-in orchestration**: Enter Orchestration Mode only when the user opts in or genuinely independent large modules benefit from parallelism (`auto` default threshold: `>= 12` business files and `>= 3` modules). Major slices go to Workers (who must read `SKILL.md` + all required standards first, push back if the plan violates explicit standards, and be reused via warm context for rework); Lead may polish minor wrap-up fixes directly;
> - **Compaction stop-loss & decision communication**: Ask for user sign-off only when genuinely blocked (explain why + consequences + suggestion; never toss black-box A/B buttons and never push unsolicited next steps when not blocked); strictly obey explicit user role assignments or external review ownership; advise starting a fresh session after finishing a package or repeated compactions.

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
- **Standard Feature Package Path**: Fails any criterion above (cross-file edits, new feature, refactor, architecture/DB/API/deployment change) -> must execute Pass 2, and check `.godkey.json` `orchestration` (see [Orchestration Mode](orchestration-mode.md)):
  - Default (`mode: "single"`) or below large-parallel threshold -> **Single-Session Execution + 1 Blind Review in Pass 4**;
  - User opt-in, `mode: "orchestrator"`, or `mode: "auto"` reaching large parallel thresholds (default `>= 12` business files and `>= 3` modules) -> **Orchestration Mode** (parallel Workers on disjoint large modules; warm-context rework).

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

### 3. Domain Ownership, Dependency Convergence & Testability Check (Anti-Drift & Anti-Goodhart Gate)
Verify three conditions before finalizing the plan:
1. **Domain ownership & single source of truth**: Confirm the true owning domain/module for every new capability and dataset — **never hardcode another domain's master data**, and **never port temporary prototype/experiment layouts directly into production**;
2. **Dependency-convergent true split**: When splitting large modules/files, confirm each subunit has cohesive responsibility, genuinely reduced external dependencies, and independent construction/comprehension — syntax-only **fake splits** are forbidden;
3. **Testability as a design signal**: Confirm every unit can be unit-tested via normal public construction and minimal real collaborators; otherwise extract pure business logic or promote to real integration tests right here in Pass 2.

### 4. Orchestration Dispatch Boundary Contract (Only When Multi-Worker Parallelism Is Used)
Only when entering [Orchestration Mode](orchestration-mode.md) for genuinely parallel independent modules, write `<!-- godkey-execution-mode: orchestrator -->` and a non-overlapping durable-module whitelist in `01-plan.md` (serialize shared files or declare `<!-- godkey-lead-owned: path -->`), use the standard dispatch templates requiring Workers to read `SKILL.md` + all required standards and push back on plan-vs-standards conflicts, and forbid temporary process-named files.

### 5. Write Plan to Disk
Complete `01-plan.md` (objectives, blueprint alignment, recon summary, layered change table, dependency convergence & testability check, impact & ops changes, testing focus, and optional dispatch boundaries) and record the Pre-Change Behavior Snapshot in `02-progress.md`.
If created in `01-draft/`, wait for user approval and run `python <skill-path>/scripts/godkey_gate.py move <feature-name> active --project-root <root>` before Pass 3.

---

## Pass 3: Disciplined Implementation, True Splits & Cleanup (Gate 3)

**Goal**: Execute strictly to plan and authority hierarchy, keep code and diffs clean, and contain all dynamic operational assets.

1. **Respect planned boundaries & pragmatic orchestration**: Edit only files in the Pass 2 change table; in Orchestration Mode, delegate major slices to Workers while allowing Lead to directly polish small integration/review wrap-up fixes (unless `guard.blockLeadSourceEdits` is explicitly enabled); update `01-plan.md` before expanding scope (Workers must stop and push back if the plan itself violates explicit standards).
2. **Follow authority hierarchy, anti-prototype-porting & anti-sample-patching**: Align only with compliant patterns; never copy broken windows; **never port temporary prototype/experiment structures directly into production, and never stuff sample-fitted keyword/regex patches** (escalate uncovered root causes back to Pass 2 redesign).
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

1. **Mandatory Code Freeze + 1 Full Blind Review + Incremental Diff Re-Check** (see [Code Review](code-review.md) and [Orchestration Mode](orchestration-mode.md)):
   - **Code Freeze**: Zero edits or ad-hoc patches during a review/verification run — surface all real defects in one pass; **Code Freeze never exempts fixing**: any own-implementation, contract, or functional defect reproduced during testing/verification is a P1 blocker that MUST return to Pass 2/3 for root-cause repair and re-verification rather than being deferred as a "known edge case" or "follow-up" before archiving;
   - **Lens A (Context-Aware)**: Verify real `git diff` against `01-plan.md` and blueprints for rules, domain ownership, boundaries, contracts, and security;
   - **Lens B (1 Context-Free Full Read-Only Blind Review)**: Pass ONLY real `git diff`, complete modified/added file list (incl. tests), and project standards paths — **never pass chat history, author excuses, or priming "focus only on these items" checklists**;
   - **Severity triage & incremental re-check**: After pattern spread, **only P0/P1 block approval** (pure style/minor polish P2/P3 never trigger another full-repo blind review, whereas verification-reproduced own defects block archive as P1); attributing any failure to external/upstream limitations requires **tri-part evidence (raw input + actual output + local code location)**; in Orchestration Mode, **reuse warm Worker contexts** for fixes and verify only the **incremental fix `git diff`** unless architecture changed (**hard cap: 2 rounds**; escalate if exceeded);
   - **Anti-good-news persistence**: Write `04-review.md` **residual defects & uncovered blind spots FIRST, highlights LAST**; never declare `0 P0/P1/P2` or archive while known own defects remain (if context is overloaded, stop cleanly in `02-active/` for handoff instead of rushing `archive`).
2. **Anti-Goodhart Testing & Independent Unseen Holdout Verification**:
   - Follow [Testing Workflow](testing-workflow.md) to verify real chains and observable business behavior; for rule/parser/algorithm/data-pipeline work, execute independent frozen-code verification against **zero-overlap unseen real samples or adversarial edge cases** (never rely solely on implementer-fitted fixture JSON), and record results in `03-test.md`.

---

## Pass 5: Static Truth Sync + Unified Quality & Scope Gate (Gate 5 — Hard Gate)

**Goal**: Let the deterministic CLI verify **report closure (`archive`) + static truth sync + `scopeLimits` guardrails + `qualityGates` quality checks** in one shot — all must pass to `PASS`, eliminating verbal rubber-stamping and archiving with open defects.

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

The commands below **uniformly execute report closure (`archive`) + static sync + `scopeLimits` guardrails + `qualityGates` quality checks** per `.godkey.json` (pure doc edits automatically skip `qualityGates` in `commit`/`strict`/`hotfix`; feature `archive` always runs them; standalone `review` packages skip them):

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
