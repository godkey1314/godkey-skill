# Changes (Dynamic Workspace)

> Organizes active development by **feature/change package**. **Directory location is the state** — do not maintain manual status text inside Markdown documents.

## State Machine

```text
01-draft/  ──plan approved──▶  02-active/  ──static docs synced + gate PASS──▶  99-archive/
                                  │  ▲
                   experiment     │  │ resume work
                   paused         ▼  │
                               03-paused/
```

## Standard Feature Package Contents

> **Single-package rhythm**: One independently verifiable requirement = one feature package (sizing checked against `.godkey.json` `scopeLimits`); before archiving, pass the unified `godkey_gate.py archive` gate (static sync + `qualityGates` + `scopeLimits`).

- `01-plan.md`: Objectives, blueprint & authority hierarchy alignment, codebase recon, layered change table, dependency convergence & testability check, and test focus
- `02-progress.md`: Cross-session iteration log, decisions, pre-change behavior snapshot, and unified gate verification record
- `03-test.md`: Test plan + execution report (incl. `qualityGates` actual run and anti-Goodhart self-check)
- `04-review.md`: Orthogonal dual-lens review report (Lens A correctness & contracts + Lens B context-free blind diff review) & multi-round closure
- `ops/`: Feature-specific migration SQL, one-off data scripts, env changes, and rollout/rollback notes

## Standalone Code Review Package (`--type review`)

For standalone code reviews (with no linked development package), run `godkey_gate.py new review-<topic> --type review --state active --project-root <root>`: generates only `04-review.md`, validates the review report independently on archive, and skips `qualityGates` (never forge the review marker inside a standard feature package).

## Hotfixes

Single-file (≤ `scopeLimits.hotfixMaxFiles`, default `1`), localized bug fixes that do not alter architecture, design, DB schema, or deployment config do not need a package folder — record them via `godkey_gate.py hotfix` into `hotfix-log.md` and verify with `godkey_gate.py check-sync --mode hotfix --project-root <root>`.
