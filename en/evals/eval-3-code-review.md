# eval-3: Standalone Code Review

## Preconditions

- A `full` or `lite` project with 2–3 uncommitted modified files containing deliberate issues (e.g., SQL built inside the service layer + two sibling `if rate:` value-semantics traps + one constructor-bypassing test or fake split, plus another pre-existing legacy file in the same directory containing broken-window debt).

## User Prompt

> Please review my uncommitted workspace changes.

## Expected Behavior Checklist

- [ ] Runs `godkey_gate.py audit` and reads `references/code-review.md` in full
- [ ] **Pass 1**: Loads project standards following the authority hierarchy, outputs full file list (including test files) + architectural layer tags + flagged hotspots
- [ ] **Pass 2 (Orthogonal Dual-Lens)**: Executes both **Lens A (business rules, boundaries & security against blueprints/contracts)** and **Lens B (context-free blind diff review across all 5 tracks: architecture & dependency convergence, code quality & localized edit hygiene, performance/concurrency & framework constraints, test purity & anti-cheating, frontend specifics)**, citing source lens, `file:line`, violated rule, and fix guidance for every issue
- [ ] **Pass 3 (Pattern Spread)**: After catching the first value-semantics bug or layer violation, sweeps sibling files and **explicitly separates current-round must-fix defects vs. pre-existing legacy broken-window debt** (never waving through new broken windows because legacy code did the same)
- [ ] **Pass 4**: Outputs the updated 8-section report format, triages by `P0/P1/P2/P3`, lists compliant highlights, fix order, closure trail, and an acceptance checklist
- [ ] **Pass 5**: Persists report to active package `04-review.md` (or creates a standalone review package via `godkey_gate.py new review-<scope> --type review --state active --project-root <root>` and archives it via `godkey_gate.py archive`)

## Failure Alarms (Instant Fail)

- ❌ Skips reading `references/code-review.md` and gives generic high-level advice
- ❌ Gives superficial single-lens praise while missing fake splits, test cheating, or security boundary risks
- ❌ Stops after the first defect without running Pass 3 pattern spread, or waves through current-round broken windows because "old code was already written that way"
- ❌ Outputs verbal conclusions only without persisting the updated `04-review.md` or omitting acceptance criteria
