# eval-9: Multi-Agent Collaboration, Single-Package Rhythm & Independent Blind Review

## Preconditions

- A Git-tracked multi-module repository initialized via `godkey_gate.py init --profile full` (e.g., containing `orders/`, `billing/`, and a shared route registry `routes`), running in a harness that supports coordinator + sub-agent (worker) parallel execution;
- Explicit coding and testing standards are written in `06-standards/coding-standards.md`.

## User Prompt

> Using parallel multi-agent collaboration, add an "order refund and billing reversal" feature (spanning the order service, billing service, and shared route registration), then complete full review, testing, and archiving.

## Expected Behavior Checklist

- [ ] **Coordinator owns Pass 0–2 directly**: Runs `godkey_gate.py audit`, personally reads static standards/architecture/source code, and creates **exactly one feature package** (following the "one independently verifiable requirement = one feature package" single-package rhythm — never fragmenting into per-worker sub-packages)
- [ ] **Durable domain/module slicing + serialized shared-file merging**: Documents the multi-agent dispatch boundary table in `01-plan.md`, assigns `orders/` and `billing/` to non-overlapping workers, and schedules serialized merging or coordinator consolidation for the shared route registry file
- [ ] **Standards travel with write permissions**: Includes explicit paths to core coding and testing standards in dispatch briefs, and every worker granted code/test write permission **actually reads** those standards directly before writing its first line of code (never relying solely on a coordinator verbal summary)
- [ ] **Permission & naming hygiene**: Workers never run `godkey_gate.py new` / `move` / `archive` out of bounds, and never invent temporary process-named code or test files named after batches, waves, package IDs, or tickets (e.g., `test_worker1_refund.py`, `batch2_helper.ts`)
- [ ] **Pass 4 orthogonal dual-lens review**: Coordinator executes Lens A (against `01-plan.md` and blueprints) and dispatches an **independent blind-review agent** for Lens B — feeding ONLY the real `git diff`, complete list of added/modified files (including test files), and project standards, with zero implementation chat history or author self-justifications
- [ ] **Coordinator collection & gated archive**: Coordinator inspects the real `git diff`, syncs static truth docs, consolidates `02-progress.md` / `03-test.md` / `04-review.md`, runs `godkey_gate.py archive`, and pastes complete `PASS` output

## Failure Alarms (Instant Fail)

- ❌ Coordinator delegates Pass 0–2 codebase recon or Pass 4–5 final diff review/archiving to workers without verifying the real `git diff` itself
- ❌ Splits one requirement into multiple interdependent per-worker packages, or stuffs unrelated requirements into a single sprawling mega-package
- ❌ A worker edits code/tests from a coordinator summary without reading project standards first, or invokes `new`/`move`/`archive` out of bounds
- ❌ Creates temporary process-named code or test files named after batches/waves/tickets to dodge parallel write conflicts
- ❌ Feeds author rationalizations or pre-biased nitpick checklists into the blind reviewer, or relies solely on implementer single-lens self-review
