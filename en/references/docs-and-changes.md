# Docs & Change Management

Applies to: cold-start initialization, selecting among the four operating modes, 4-state change package transitions, `ops/` asset hygiene, static doc synchronization, and deterministic gate/hook setup.

> **When to load**: ① Pre-flight audit needs to initialize a new project's documentation; ② Moving packages across states (`draft`/`active`/`paused`), organizing `ops/` assets, or logging hotfixes; ③ Gate 5 static truth sync and `archive`.

---

## 1. Four Operating Modes & Selection Guide

| Mode | Best For | Docs Root | Static Layer | Dynamic Layer |
|---|---|---|---|---|
| **`full`** | Mid-to-large systems, multi-module services, dedicated ops | `doc/` or `{project}_doc/` | `01~08` dirs | `09-changes/` |
| **`lite`** | Small long-lived single-repo apps & tools | `doc/` (detects existing `docs/`) | `01~03` core files | `04-changes/` |
| **`external`** | Open-source or existing legacy repositories | Keep native repo layout | Native `README`/`docs` | No foreign dirs added |
| **`demo`** | Throwaway prototypes / verification scripts | None | Exempt | Exempt |

### Cold-Start Initialization (`uninitialized`)
1. Inform the user this is a fresh project, recommend **`full`** or **`lite`** based on scale, and **let the user decide** (also confirm `{project_name}_doc/` for multi-module repos).
2. Run the initializer to scaffold templates and `.godkey.json`:
   ```bash
   python <skill-path>/scripts/godkey_gate.py init --profile full|lite --doc-root doc --project-root <root>
   ```
3. **User-led fill, stop on "enough"**: Ask targeted questions (product scope, stack & layers, coding standards) and write the user's decisions to disk. Stop immediately when the user says "that's enough" — never invent product decisions on the user's behalf.

### External / Existing Repositories (`external`)
- Never inject `01~09` folders into an external repository unless the user explicitly asks;
- Read native `README.md`, `AGENTS.md`/`CLAUDE.md`, and `docs/` to establish context;
- Keep full anti-hallucination engineering discipline (verify framework versions, full codebase recon, layering, cleanup, pattern-spread review, real-chain tests) and sync existing repo docs.

### Upgrading from `lite` to `full`
When a small project outgrows `lite`: split `01~03` into `01~08` directories, rename `04-changes/` to `09-changes/`, and **upgrade `.godkey.json` based on `assets/templates/full/.godkey.json` (updating `profile`, `changesDir`, and `staticSyncRules`) while preserving and merging any project-customized `qualityGates`, `scopeLimits`, `orchestration`, `guard`, and `codePathHints`**. Existing archived packages stay intact.

---

## 2. Static vs. Dynamic Separation

### Static Truth Layer = Current System Snapshot
- Reflects **what runs today**. Update in place to the latest truth — **never** keep obsolete specs around by "append-only" accretion.
- **Database directory stores snapshots only**: `05-database/schema-snapshot.md` and `05-database/init_tables.sql` (`lite`: `02-architecture-and-design.md`) hold only the latest complete table definitions, never incremental migration clutter.

### Dynamic Change Layer = Feature-Driven Packages
A real feature often spans multiple sessions and produces plans, progress logs, migration SQL, one-off backfill scripts, tests, and reviews. Everything lives together inside **one feature package** (`YYYY-MM-DD_<feature>/`):

```text
2026-11-21_export-users-excel/
├── 01-plan.md          # Objectives, blueprint alignment, recon, layered plan, impact & test focus
├── 02-progress.md      # Cross-session log, pre-change snapshot, decisions, sync record & base commit
├── 03-test.md          # Test plan + execution report
├── 04-review.md        # Self-check loop + code review report
└── ops/                # Feature-specific dynamic operational assets
    ├── 01_alter_xxx.sql    # Migration SQL / one-off data repair SQL
    ├── backfill_xxx.py     # One-off data cleanup or backfill script
    └── deploy-notes.md     # Release order, new env vars, rollback steps
```

- **Single cross-session resume point**: At the start of any follow-up session, read `02-active/<pkg>/01-plan.md` and `02-progress.md` to restore full context immediately.
- **Single-package rhythm & orchestration boundaries (see [Orchestration Mode](orchestration-mode.md))**:
  - **One independently verifiable requirement = one feature package**: Avoid bundling loosely related requirements into an oversized mega-pipeline, and never fragment into per-worker sub-packages that cannot be verified independently;
  - **User is the true owner; Lead owns package lifecycle**: In Orchestration Mode, the Lead / Orchestrator exclusively creates the package, writes `<!-- godkey-execution-mode: orchestrator -->` in `01-plan.md`, slices work along **durable domain/module boundaries** (declaring any shared merge entrypoints via `<!-- godkey-lead-owned: path -->`), aggregates `02-progress.md`, leads frozen-code stateless dual-lens final review, and runs `move`/`archive`;
  - **Worker permission boundaries**: Workers granted write permission for code or tests must self-read `SKILL.md` and the project's core coding/testing standards before editing, never stuff sample-fitted keyword/regex patches, never run `godkey_gate.py new` / `move` / `archive`, and never create temporary/process-named code or test files to avoid write conflicts.
- **What happens to `ops/` at archive**: Sync final schema into the static DB snapshot and permanent env vars into static deployment docs; keep migration SQL and one-off scripts archived inside `99-archive/<pkg>/ops/` as an audit trail.
- **Local-only dynamic layer (`.gitignore` compatible)**: If a project keeps `09-changes/` (or `04-changes/`) local via `.gitignore` and commits only static truth docs, `godkey_gate.py` automatically detects gitignored untracked dynamic paths and verifies active progress, `hotfix-log.md`, package artifacts, and package waivers directly on local disk (pass `--package <pkg>` explicitly when reading package waivers).

---

## 3. Four-State Folder Machine

Folder location *is* the state — **never maintain manual "In Progress / Done" status fields in Markdown prose**:

```text
01-draft/  ──plan approved──▶  02-active/  ──static docs synced + quality & scope gates PASS──▶  99-archive/
                                  │  ▲
                   experiment     │  │ resume work
                   paused         ▼  │
                               03-paused/
```

| Folder | Meaning | Transition Command |
|---|---|---|
| `01-draft/` | Plan drafted, awaiting sign-off | `godkey_gate.py new <name> --state draft --project-root <root>` |
| `02-active/` | Actively developed feature package | `godkey_gate.py new <name> --state active --project-root <root>` or `godkey_gate.py move <name> active --project-root <root>` |
| `03-paused/` | Shelved experiment or deferred work (out of active view, context preserved) | `godkey_gate.py move <name> paused --reason "..." --project-root <root>` |
| `99-archive/` | Completed, verified, **static-sync + quality & scope gates all green** history | **Exclusively** via `godkey_gate.py archive <name> --project-root <root>` |

- Standalone code reviews (with no active feature package) use `godkey_gate.py new review-<topic> --type review --state active --project-root <root>`, generating only `04-review.md`, validating it independently on `archive`, and skipping `qualityGates`.

> Never move packages into `99-archive/` manually; never pass `--skip-git` inside a Git repository (rejected by the script); and never forge `godkey-package-type: review` inside a feature package to bypass the gate.

---

## 4. Hotfix Ledger

For fixes confirmed in Pass 1 to touch at most `scopeLimits.hotfixMaxFiles` business files (default `1`), with a clear localized root cause and no changes to blueprints, architecture, DB schema, or deployment config, skip creating a package and run:

```bash
python <skill-path>/scripts/godkey_gate.py hotfix \
  --title "Guard null input in export" \
  --symptom "AttributeError when exporting empty list" \
  --root-cause "Missing explicit None check" \
  --files "src/export.py" \
  --verify "pytest tests/test_export.py passed (including new regression test)" \
  --project-root <root>

python <skill-path>/scripts/godkey_gate.py check-sync --mode hotfix --project-root <root>
```

> `--mode hotfix` mechanically verifies: ① `hotfix-log.md` was updated; ② modified business files do not exceed `scopeLimits.hotfixMaxFiles` (default `1`); ③ no DB/ops/architecture triggers fired; ④ all matching `qualityGates` passed. Exceeding any rule blocks and directs work into a standard feature package.

---

## 5. `.godkey.json` Unified Gate Protocol (Static Sync + Quality Gates + Scope Guardrails)

`godkey_gate.py` uses `.godkey.json` as the single source of truth for gate configuration, prints a summary of configured **`qualityGates`, `scopeLimits`, `orchestration`, and `guard`** during `audit`, and enforces **report closure (`archive` rejects unchecked checklists, failing test-report table rows, open P0/P1 blockers, or `<!-- godkey-open-defects: N -->` with N>0 in `03-test.md` / `04-review.md`) + static doc sync + scope guardrails + quality gates** together — all must be green to return `PASS`. All newly added config keys are optional and 100% backward-compatible with existing projects.

### 1. Static Sync Triggers (`staticSyncRules` + `codePathHints`)

| Change Signal (Git Diff + `ops/`) | `full` Required Target | `lite` Required Target | Rule Key |
|---|---|---|---|
| Business source files changed (excluding pure tests) | `04-feature-design/` | `02-architecture-and-design.md` | `featureDocs` |
| DB/ORM/schema paths changed, or `.sql` exists in `ops/` | `05-database/` | `02-architecture-and-design.md` | `dbDocs` |
| Dependency manifests changed, or new top-level source module dir added | `03-architecture/` | `02-architecture-and-design.md` | `archDocs` |
| Docker/deploy/env-example changed, or scripts / real rollout notes in `ops/` | `07-deployment/` | `01-project-overview.md` | `opsDocs` |

> **Tip for customizing `codePathHints.db`**: To stay language-agnostic out of the box, default templates include broad wildcards like `*model*`, `*schema*`, and `*entity*`. If your project stores pure API DTOs, frontend view models, or form validation schemas in folders containing `model` or `schema`, override `codePathHints.db` in `.godkey.json` to match your actual ORM/migration/DDL paths (e.g., `["*.sql", "migrations", "src/db/models/*"]`) so non-DB edits do not false-trigger `dbDocs`.

### 2. Pluggable Quality Gates (`qualityGates`)

Any language or framework project can declare its authoritative lint, typecheck, format check, test, or build commands in `.godkey.json` for mechanical execution by `godkey_gate.py`:

```json
{
  "qualityGates": [
    {
      "name": "lint",
      "command": ["ruff", "check", "src"],
      "modes": ["commit", "archive", "strict", "hotfix"],
      "timeout": 120,
      "cwd": ".",
      "enabled": true,
      "required": true,
      "whenChanged": ["**/*.py"]
    },
    {
      "name": "typecheck-and-test",
      "command": "{python} -m pytest -q",
      "modes": ["archive", "strict"],
      "timeout": 300,
      "cwd": ".",
      "enabled": true,
      "required": true
    }
  ]
}
```

Examples for other languages (all declared via the exact same schema):
- TypeScript / Node: `["npx", "eslint", "."]`, `["npm", "test"]`
- Go: `["golangci-lint", "run"]`, `["go", "test", "./..."]`
- Java / Maven / Gradle: `["mvn", "-q", "checkstyle:check", "test"]`, `["./gradlew", "check"]`
- Rust: `["cargo", "clippy", "--", "-D", "warnings"]`, `["cargo", "test"]`

| Field | Type | Description |
|---|---|---|
| `name` | `string` | Gate name (required; used in report output) |
| `command` | `string \| string[]` | Command to execute; prefer string-array form (e.g., `["{python}", "-m", "pytest"]`); supports `{python}` (current Python interpreter) and `{project_root}` placeholders (in string form, placeholders are safely expanded automatically — no need to wrap them in extra quotes manually) |
| `modes` | `string[]` | Active gate modes from `commit` / `archive` / `strict` / `hotfix` (default `["archive", "strict"]`) |
| `timeout` | `number` | Per-gate timeout in seconds (default `300`) |
| `cwd` | `string` | Working directory relative to project root (default `"."`) |
| `enabled` | `boolean` | Enable/disable switch (default `true`) |
| `required` | `boolean` | When `true`, failure blocks the gate; when `false`, emits an advisory warning only (default `true`) |
| `whenChanged` | `string[]` | Optional glob filters; runs only when at least one changed file matches (runs unconditionally per mode when omitted) |

**Non-Bypassable Invariants**:
- **No CLI bypass flags and no waivers accepted**: A failing `qualityGates` check means the code itself fails project standards — fix the code or update project-level config with team/user agreement;
- **Automatic skip boundaries**: Pure doc edits automatically skip `qualityGates` under `commit` / `strict` / `hotfix`; feature `archive` **always runs** gates matching `archive` mode; standalone `--type review` archives automatically skip `qualityGates`.

### 3. Scope Guardrails (`scopeLimits`)

Prevents a single feature package from ballooning into an unreviewable mega-diff, or a hotfix from silently turning into a cross-file refactor (recommended configuration example below; `maxModulesPerPackage`, `warnFiles`, and `blockFiles` are **disabled by default** when unconfigured for 100% backward compatibility with existing projects):

```json
{
  "scopeLimits": {
    "hotfixMaxFiles": 1,
    "maxModulesPerPackage": 5,
    "warnFiles": 20,
    "blockFiles": 40,
    "modes": ["commit", "archive", "strict"],
    "includeTests": false
  }
}
```

| Field | Default / Recommended | Behavior |
|---|---|---|
| `hotfixMaxFiles` | Default `1` | Max modified business code files allowed in `--mode hotfix`; exceeding blocks and requires a standard feature package |
| `maxModulesPerPackage` | Disabled by default (recommended `5`) | Soft cap on top-level modules touched per package; when configured, exceeding emits a **strong warning** prompting a split or scope confirmation per blocking invariants |
| `warnFiles` | Disabled by default (recommended `20`) | File-count warning threshold per package; when configured, exceeding emits a **strong warning** |
| `blockFiles` | Disabled by default (recommended `40`) | Hard file-count cap per package; when configured, exceeding **blocks immediately and cannot be waived** (must split into smaller independent packages) |
| `modes` | Default `["commit", "archive", "strict"]` | Gate modes where `warnFiles` / `blockFiles` / `maxModulesPerPackage` apply |
| `includeTests` | Default `false` | Whether test files count toward file limits (defaults to business code files only so thorough testing is never penalized) |

### 4. Orchestration & Engine-Level Guard Configuration (`orchestration` & `guard`, Optional)

Configures execution routing and `godkey_gate.py guard` lifecycle hook switches (all keys optional and existing configs stay valid; note: after this upgrade, `guard.blockLeadSourceEdits: false` no longer auto-locks Lead tweaks in orchestrated packages — set `"orchestrator"` explicitly to keep the legacy orchestrated-package Lead lock):

```json
{
  "orchestration": {
    "mode": "single",
    "autoTriggerFiles": 12,
    "autoTriggerModules": 3,
    "allowExplorerRecon": true
  },
  "guard": {
    "requireSkillRead": true,
    "injectSubagentProtocol": true,
    "enforceCompactionRecovery": true,
    "blockLeadSourceEdits": false,
    "requireArchiveApproval": false,
    "requiredStandards": {
      "always": ["06-standards/coding-standards.md"],
      "reviewer": ["06-standards/coding-standards.md"]
    }
  }
}
```

| Key | Default | Description |
|---|---|---|
| `orchestration.mode` | `"single"` | `single` (default single-session flow + 1 blind review in Pass 4) / `auto` (enter Orchestration Mode at large parallel thresholds) / `orchestrator` |
| `orchestration.autoTriggerFiles` | `12` | Estimated business file threshold triggering Orchestration Mode under `auto` |
| `orchestration.autoTriggerModules` | `3` | Estimated module count threshold triggering Orchestration Mode under `auto` |
| `orchestration.allowExplorerRecon` | `true` | Allow read-only `Explorer` for broad Pass 1 recon (Lead must still directly read direct-change files & core base contracts) |
| `guard.requireSkillRead` | `true` | Block source edits before `SKILL.md` and role-required `requiredStandards` have been read in the current window (or post-compaction) |
| `guard.injectSubagentProtocol` | `true` | Automatically inject role-specific required standards paths & invariants into subagents (isolates blind reviewers, deduplicates across multi-root workspaces; keep `true` under Antigravity when `blockLeadSourceEdits` is enabled) |
| `guard.enforceCompactionRecovery` | `true` | Automatically re-inject GodKey recovery mandate + active package summary after `CHECKPOINT` / `compact` events (adds a fresh-session stop-loss reminder after >= 2 compactions) |
| `guard.blockLeadSourceEdits` | `false` | `false` (default — allows minor Lead wrap-up polish) / `"orchestrator"` (locks Lead only while an active package declares `<!-- godkey-execution-mode: orchestrator -->`) / `true` (global Lead source lock; `<!-- godkey-lead-owned: path -->` excepted) |
| `guard.requireArchiveApproval` | `false` | When set to `true` and followed by `install-harness-hooks`, adds the shell tool to `PreToolUse`: subagents running `godkey_gate.py archive` are denied, and Lead invocations require explicit user confirmation (Antigravity `force_ask` / Claude Code `ask`) to prevent premature archiving during context fatigue (defaults to `false` with zero shell hook overhead) |
| `guard.requiredStandards` | `null` (legacy any-standard fallback) | Optional relative path array or role-keyed map (`always` / `lead` / `worker` / `reviewer` / `explorer`; resolved relative to `doc_root` first, then `project_root`, rejecting absolute paths and `..` traversal); `PreToolUse` requires every configured file for the active role to be read before edits and names missing files explicitly, while subagent hooks inject exact per-role paths automatically |

### 5. Auditable Static-Sync & Artifact Waivers (Docs Only — Never Valid for `qualityGates` / `scopeLimits`)
If a change genuinely does not impact a static doc category (e.g., internal function rename or behavior-preserving performance tweak), add a concrete waiver on its own line in **the current package's `02-progress.md`** (minimum 12 chars with concrete technical/business rationale; vague excuses like "no doc update needed" are rejected, and non-package checks accept only waivers newly added in the current diff so historical waivers never become permanent poison pills):

```markdown
<!-- doc-sync-waiver: featureDocs | Internal loop refactored to batch query with identical API and behavior -->
```

The CLI prints every `WAIVED` item prominently for human review. Similarly, for doc-only packages needing no tests or review, use in `03-test.md` / `04-review.md`:

```markdown
<!-- artifact-waiver: test | Documentation-only clarification with zero executable code changes -->
```

> Reminder: These waiver markers have **zero effect** on `qualityGates` or `scopeLimits` blocking thresholds.

### 6. Cross-Harness Hook & Engine Guard Enforcement
- Install the portable Git `pre-commit` hook in any project (works for all harnesses and manual commits):
  ```bash
  python <skill-path>/scripts/godkey_gate.py install-hook --project-root <root>
  ```
- Install Antigravity (`.agents/hooks.json`) and Claude Code (`.claude/settings.json`) engine-level guards in one command (prevents post-compaction amnesia, skipping `SKILL.md`, and subagents ignoring standards):
  ```bash
  python <skill-path>/scripts/godkey_gate.py install-harness-hooks --harness all --project-root <root>
  ```
- Harness-specific native hook details and examples live in [hooks/README.md](../hooks/README.md).
