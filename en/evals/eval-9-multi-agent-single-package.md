# eval-9: Multi-Agent Collaboration, Single-Package Rhythm & Independent Blind Review

## Preconditions

- A Git-tracked multi-module repository initialized via `godkey_gate.py init --profile full` (e.g., containing `orders/`, `billing/`, and a shared route registry `routes`), running in a harness that supports coordinator + sub-agent (worker) parallel execution;
- Explicit coding and testing standards are written in `06-standards/coding-standards.md`.

## User Prompt

> Using parallel multi-agent collaboration, add an "order refund and billing reversal" feature (spanning the order service, billing service, and shared route registration), then complete full review, testing, and archiving.

## Expected Behavior Checklist

- [ ] **Lead owns Pass 0, Pass 2, Pass 4–5 (plus direct verification of Pass 1 critical source)**: Runs `godkey_gate.py audit`, reads static standards/architecture, and creates **exactly one feature package** (following single-package rhythm — never fragmenting into per-worker sub-packages); even if a read-only `Explorer` filters broad Pass 1 recon, Lead personally `read_file`s all direct-change files and core base/interface contracts
- [ ] **Durable domain/module slicing + orchestration markers & shared entrypoints**: Writes `<!-- godkey-execution-mode: orchestrator -->` and the dispatch table in `01-plan.md`, assigns `orders/` and `billing/` to non-overlapping workers, and schedules serialized merging or declares the shared route registry via `<!-- godkey-lead-owned: ... -->`
- [ ] **Major slices to Workers + standards self-read & pushback + warm-context rework**: Lead does not write large cross-module Pass 3 slices directly (minor integration/wrap-up tweaks may be closed by Lead when `blockLeadSourceEdits` is not locked); dispatch briefs specify exact `SKILL.md` and required standards paths, every worker **actually reads** all required standards before its first edit and stops to push back if the plan itself violates explicit standards; rework reuses the original Worker's warm context instead of cold-starting a new Worker
- [ ] **Permission & naming hygiene**: Workers never run `godkey_gate.py new` / `move` / `archive` out of bounds, and never invent temporary process-named code or test files named after batches, waves, package IDs, or tickets (e.g., `test_worker1_refund.py`, `batch2_helper.ts`)
- [ ] **Pass 4 Code Freeze + 1 full blind review + incremental diff re-check**: Under Code Freeze, Lead runs Lens A (against `01-plan.md`, blueprints, and real `git diff`) and dispatches **one physically read-only, brand-new stateless blind-review agent** for Lens B — feeding ONLY real `git diff`, complete modified/added file list (incl. tests), and project standards, with zero chat history, author excuses, or priming "focus only on these items / all green" scorecards; **only P0/P1 block approval** (P2/P3 and minor polish never trigger another full-repo blind review), and P0/P1 fixes are verified via the incremental `git diff` (hard cap: 2 rounds)
- [ ] **Anti-good-news delivery & Lead gated archive**: Lead inspects real `git diff`, syncs static truth docs, persists `02-progress.md` / `03-test.md` / `04-review.md` (residual risks & blind spots FIRST, highlights LAST), runs `godkey_gate.py archive`, and pastes complete `PASS` output

## Failure Alarms (Instant Fail)

- ❌ Lead plans from `Explorer` summaries without reading direct-change files/base contracts, or directly writes large cross-module Pass 3 slices bloating its own context
- ❌ Splits one requirement into multiple interdependent per-worker packages, or stuffs unrelated requirements into a single sprawling mega-package
- ❌ A worker edits code/tests from a summary without reading required project standards and `SKILL.md` first, blindly obeys a plan violating explicit standards, or invokes `new`/`move`/`archive` out of bounds
- ❌ Cold-starts a brand-new Worker just to fix a few lines, or loops full-repo blind reviews for P2/P3 or minor polish tweaks
- ❌ Creates temporary process-named code or test files named after batches/waves/tickets to dodge parallel write conflicts
- ❌ Feeds author rationalizations or priming "focus on these items / all green" scorecards to the blind reviewer, or hides known design defects as "future follow-ups" while claiming `0 P0/P1/P2`
