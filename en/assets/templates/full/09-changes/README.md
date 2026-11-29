# Changes (Dynamic Workspace)

> Central **dynamic workspace** organized by **feature/change package**, using **directories themselves as the state machine**.

## Four-State Machine

```text
01-draft/  ──plan approved──▶  02-active/  ──static docs synced + gate PASS──▶  99-archive/
                                  │  ▲
                   experiment     │  │ resume work
                   paused         ▼  │
                               03-paused/
```

- **`01-draft/`**: Drafted plan awaiting sign-off before major implementation;
- **`02-active/`**: Currently active iterations — open a new session and scan this folder to recover full context;
- **`03-paused/`**: Shelved experiments or deferred work, kept out of active view with preserved state and pause rationale;
- **`99-archive/`**: Completed, tested, dual-lens reviewed, and **verified by the unified static-sync + `qualityGates` + `scopeLimits` gate** (must move via `godkey_gate.py archive`).

## Feature Package Layout (`YYYY-MM-DD_<feature>/`)

> **Single-package rhythm**: One independently verifiable requirement = one feature package (sizing checked against `.godkey.json` `scopeLimits`) — avoid bundling loosely related requirements, and never fragment into per-worker sub-packages.

- `01-plan.md`: Objectives, blueprint & authority hierarchy alignment, codebase recon, layered change table, dependency convergence & testability check, impact analysis, and test focus
- `02-progress.md`: Cross-session iteration log, decisions, pre-change behavior snapshot, and unified gate verification record
- `03-test.md`: Test plan + execution report (incl. `qualityGates` actual run and anti-Goodhart self-check)
- `04-review.md`: Orthogonal dual-lens review report (Lens A correctness & contracts + Lens B context-free blind diff review) & multi-round closure
- `ops/`: Feature-specific migration SQL, one-off data scripts, env changes, and rollout/rollback notes

## Standalone Code Review Package (`--type review`)

When running a standalone review on existing code or a PR with no linked active feature package, create a package via `godkey_gate.py new review-<topic> --type review --state active --project-root <root>`: generates only `04-review.md`, validates substantive report content independently on archive, and skips code `qualityGates` (never forge the review marker inside a standard feature package).

## Hotfixes

Single-file (≤ `scopeLimits.hotfixMaxFiles`, default `1`), localized bug fixes that do not alter blueprints, architecture, DB schema, or deployment config skip creating a package folder and append directly to `hotfix-log.md` (recommended: run `godkey_gate.py hotfix` followed by `godkey_gate.py check-sync --mode hotfix`).
