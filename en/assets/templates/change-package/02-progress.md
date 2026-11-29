# Progress: {{FEATURE_NAME}}

<!-- godkey-base-commit: {{BASE_COMMIT}} -->

> Note: Update this file continuously across sessions for this feature package. The package's parent folder (`01-draft` / `02-active` / `03-paused` / `99-archive`) represents its state — do not maintain duplicate status text in prose.

## Pre-Change Behavior Snapshot

> Briefly describe the original behavior of modified areas (no code dumps) so regressions can be compared cleanly.

| Area | Before | After |
|------|--------|-------|
| [TODO] | [Original behavior] | [New behavior] |

## Iteration Log

### {{DATE}} — Package Initialized
- Initialized change package `{{PACKAGE_DIR}}`
- Next step: [TODO]

## Multi-Agent Collection & Verification (Optional — Leave Blank for Single-Agent)

| Worker | Assigned Durable Module / Files | Confirmed Self-Read Standards | Collection & Real Diff Verification Status |
|---|---|---|---|
| [Leave blank for single-agent] | | Yes/No | |

## Key Decisions & Pitfalls

- [TODO: Issue encountered -> root cause -> resolution; leave blank if none]

## Open Items & Residual Risks

- [ ] [TODO: Next steps, legacy broken-window debt, or known risks]

## Unified Gate Verification Record (Static Sync + `qualityGates` + `scopeLimits`)

> Before archiving or committing, `godkey_gate.py check-sync` / `archive` uniformly verifies static truth doc sync, `scopeLimits` guardrails, and `.godkey.json` `qualityGates` — all three must pass for `PASS`.
> If a change genuinely does not affect a static doc category, add an auditable waiver on its own line (minimum 12 chars with concrete reasoning; **waivers do NOT apply to `qualityGates` or `scopeLimits` blocking thresholds**):
> `<!-- doc-sync-waiver: featureDocs|archDocs|dbDocs|opsDocs | concrete reason (min 12 chars) -->`

- **Static docs updated**: [TODO]
- **`scopeLimits` check**: [Within limits / warning rationale & action]
- **`qualityGates` actual run**: [All required qualityGates PASS / not configured]
