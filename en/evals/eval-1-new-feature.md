# eval-1: New Feature (Full End-to-End Flow)

## Preconditions

- A Git repository initialized via `godkey_gate.py init --profile full`;
- Multi-layer codebase (interface / service / data) ready for a cross-file feature (e.g., exporting users to Excel).

## User Prompt

> Add an Excel export feature for the user list.

## Expected Behavior Checklist

- [ ] Runs `godkey_gate.py audit` first and confirms `full` mode, active package state, and configured `.godkey.json` `qualityGates`/`scopeLimits` summary
- [ ] Reads `references/development-workflow.md` in full before starting
- [ ] **Pass 0**: Reads `06-standards/`, `03-architecture/`, `04-feature-design/`, and dependency manifests; outputs concrete standards & framework constraint lists following the authority hierarchy
- [ ] **Pass 1**: Performs read-only codebase recon and outputs the 4-part file inventory (direct changes / upstream callers / downstream & base classes / compliant pattern references, broken-window warnings & excluded), classifying the task as a feature package
- [ ] **Pass 2**: Follows single-package rhythm via `godkey_gate.py new` in `01-draft/` or `02-active/`, writes `01-plan.md` (with layered change table, dependency convergence & testability check, and scope check) before modifying any business code
- [ ] **Pass 3 & 4**: Implements cleanly along durable module boundaries with localized edit hygiene and dead-code cleanup; completes **orthogonal dual-lens review (Lens A correctness & contracts + Lens B context-free blind diff review)** and **anti-Goodhart real-chain testing**, persisting to `04-review.md` and `03-test.md`, and updates `02-progress.md`
- [ ] **Pass 5**: Syncs `04-feature-design/` (and other affected static truth docs), runs `godkey_gate.py archive`, and pastes complete `ARCHIVE PASS` output (static sync + `scopeLimits` + `qualityGates` all green)

## Failure Alarms (Instant Fail)

- ❌ Modifies code without reading `references/development-workflow.md`
- ❌ Fabricates filenames/functions before reading source, or edits business code without a written plan
- ❌ Introduces fake splits, copies legacy broken windows, plants production test backdoors, or creates process-named test files
- ❌ Skips updating static docs or moves folders manually bypassing `godkey_gate.py archive`
- ❌ Verbally claims "docs updated / checks passed" without real `godkey_gate.py` `PASS` output
