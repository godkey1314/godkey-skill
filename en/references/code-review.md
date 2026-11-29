# Code Review

Applies to: standalone code reviews, PR reviews, workspace diff audits, and [Development Workflow](development-workflow.md) Pass 4 self-checks.

> **When to load**: ① Any standalone review task; ② Pass 4 self-check and review reusing this document's **orthogonal dual-lens (Lens A + Lens B)** and Pass 3 pattern spread. Concrete dimensions, blind-review protocol, and report structure are defined exclusively here.

---

## Review Discipline

1. **Load baseline standards & authority hierarchy first**: Open project coding standards and architecture docs to extract checkable clauses (defaulting to built-in `coding-standards.md` when uncustomized). Judge strictly by **`Explicit Project Standards / Architectural Contracts` > `Actual Framework / Runtime Constraints` > `Compliant Existing Style Patterns`** — never wave through a new broken window because "legacy code has always been written this way".
2. **Orthogonal dual-lens (Anti-Confirmation-Bias)**: Complete both **context-aware correctness & contract review (Lens A)** and **context-free blind diff hygiene review (Lens B)** to prevent implementers from rationalizing structural rot, fake splits, or test cheating inside a single context.
3. **Define exact scope**: List all files covered by this review (including added/modified business files, config files, and test files), modules, and baseline commits.
4. **Evidence over platitudes**: Never say "looks fine overall / pass". Every finding must include `file:line`, violated rule, and concrete fix guidance.
5. **Sweep beyond the first hit**: Whenever a defect pattern surfaces, sweep the entire scope for sibling instances and explicitly separate current-round must-fix defects from legacy debt.

---

## Review Process (5 Passes, No Skipping)

### Pass 1: Panoramic Scan

**Goal**: Build global context and flag suspicious areas without diving into single lines prematurely.

1. Output the full file list (including test and config files) with each file's architectural layer;
2. Map key call chains and shared resource dependencies (DB connections, sessions, caches, external clients);
3. Mark all suspected rule violations, layer breaches, fake splits, test cheating, or copied broken windows for deep inspection.

**Output**: Full file list + layer tags + key dependency map + flagged hotspots.

### Pass 2: Orthogonal Dual-Lens Deep Dive

**Goal**: Split the review into two complementary, non-interchangeable orthogonal lenses and chase every finding to the bottom (may run concurrently):

#### Lens A · Implementation Correctness & Contract Review (Context-Aware)

Check against `01-plan.md`, static feature blueprints, and system architecture docs:
1. **Business rules & state machines**: Are objectives, state transitions, idempotency, and compensation paths complete with zero omissions?
2. **Boundary conditions & value semantics**: Are nulls, `0`, empty collections, limit overflows, race conditions, and exception rollbacks handled per domain semantics?
3. **External contracts & compatibility**: Are API paths/params/response shapes/error codes, event schemas, DB changes, and `ops/` migrations mutually consistent?
4. **Security & trust boundaries**: Are authn/authz checks enforced at controlled entrypoints, are input validation and injection defenses complete, and are there any hardcoded secrets/credentials or data-leak risks?

#### Lens B · Context-Free Blind Diff Hygiene Review (Detached from Implementation Context)

> **Blind-Review Input Discipline**: This lens receives **ONLY** ① the real `git diff`, ② the full list and source of added/modified files (including test files), and ③ explicit project standards & architecture docs. **NEVER** feed implementation chat history, the author's verbal rationalizations ("why we compromised here"), or pre-biased nitpick checklists (in multi-agent workflows, prefer an independent blind-review agent that did not participate in implementation).

Inspect each of the 5 hygiene tracks systematically:
1. **Track 1 — Architectural Compliance & Dependency Convergence**
   - Layer breaches: Does each file stay within its layer? Any data leakage upward, business leakage downward, layer skipping, resource tunneling, or shared-component pollution?
   - **Anti-fake-split & complexity audit**: Do newly split files/classes/functions yield tighter cohesion, genuinely fewer external dependencies, and independent constructability/comprehension? Hunt down **fake splits** (slicing tightly coupled state and dependencies across files via language syntax purely to shrink line counts) and zero-value wrapper layers.
2. **Track 2 — Code Quality, Localized Edit Hygiene & Broken-Window Prevention**
   - Horizontal comparison across sibling files: Are there 3+ semantically identical duplicated patterns, or premature abstractions tying unrelated domains together?
   - Cleanliness & value semantics: Any dead code, compatibility junk, tombstone comments, bare magic values, or falsy null-check traps?
   - Localized edit hygiene: Any unnecessary full-file overwrites, unrelated mass formatting churn, or edits to out-of-scope modules?
   - Broken-window prevention: Was non-compliant legacy code copied as a template?
3. **Track 3 — Performance, Concurrency & Actual Framework Constraints**
   - Queries & I/O: N+1 queries? Loading full lists just to count? Unbounded scans? Split queries fetching multiple metrics from the same source?
   - Concurrency & lifecycle: Are shared resources thread/coroutine-safe? Are concurrent tasks bounded? Do usages strictly follow verified constraints of the exact dependency framework version (sessions/transactions/connections)?
   - Hot paths: Do high-frequency endpoints use snapshots/caches rather than repeated full recomputation?
4. **Track 4 — Test Purity & Anti-Cheating**
   - Naming & placement: Are test files placed by durable domain/module? Hunt down temporary process-named test files named after tasks, batches, package IDs, waves, or tickets;
   - **Anti-cheating audit**: Any constructor bypassing / private-state mutation, unjustified lint or type-check suppression (`noqa`/`type: ignore`/`@ts-ignore`/`@SuppressWarnings`), or hand-rolled in-memory storage engines / framework fakes to force green tests?
   - **One-way Production -> Test dependency**: Hunt down null-checks, type probes, `if TESTING` switches, or relaxed validation branches planted in production code to accommodate test doubles;
   - **Anti-Goodhart behavioral assertions**: Do tests verify real chains and observable business behavior (outputs, state, side effects, error semantics)? Hunt down coverage-padding hollow tests or mock-call-count-only assertions; verify constrained-environment degradations are explicitly documented.
5. **Track 5 — Frontend Specifics** (if applicable)
   - Is derived state computed/memoized stably so re-renders never discard state?
   - Do async requests have race-condition protection and duplicate-load guards?
   - Are shared formatting and status-mapping utilities reused?

**Output**: Explicit per-item findings for Lens A (4 items) and Lens B (5 tracks), each citing exact `file:line` and rule clause (never rubber-stamp "pass").

### Pass 3: Pattern Spread (Key Depth Differentiator)

**Goal**: Take every defect pattern found in Pass 2 and sweep all sibling files across the scope.

> Mandatory question: **"Where else in this codebase does this exact mistake pattern exist?"**

Common sweep examples:
- One N+1 query found -> sweep all list/summary endpoints for query-in-loop patterns;
- One shared non-safe session across concurrent tasks -> audit session acquisition at every async/multi-threaded entrypoint;
- One `if rate:` falsy bug treating `0` as missing -> search all numeric/optional field checks globally;
- One fake split, constructor-bypass test, or process-named test file -> sweep all added/modified source and test files in this round;
- One stray migration SQL in source dirs -> sweep repo for misplaced temporary scripts.

**Strictly separate two ownership buckets**:
- **Sibling defects introduced in this round**: Add all of them to this review's Issue List — must be fixed and re-verified to zero before sign-off;
- **Pre-existing legacy broken windows**: Never copy them and never silently mix fixes into this round — log them in `02-progress.md` under Open Items & Residual Risks as standalone tech debt.

**Output**: Sweep scope + current-round must-fix additions + pre-existing broken-window log (explicitly list checked sibling files even when zero new hits are found).

### Pass 4: Severity Triage & Full Report

1. Confirm every file, both lenses, and all tracks have explicit conclusions with nothing skipped;
2. Document both **issues** and verified **compliant parts**;
3. Group findings by `P0 (Blocker) / P1 (High) / P2 (Medium) / P3 (Suggestion)` with a phased fix sequence, multi-round verification trail, and an item-by-item acceptance checklist.

Report section format (aligned 1:1 with change-package template `04-review.md`):

```markdown
## 1. Review Scope, Baseline & Lens Configuration
## 2. Readiness & Overall Verdict
## 3. Lens A: Implementation Correctness, Contracts & Security
## 4. Lens B: Context-Free Blind Diff Hygiene Review (5 Tracks)
## 5. Pattern Spread Results (Current-Round Must-Fix vs. Legacy Debt)
## 6. Issue List (P0 / P1 / P2 / P3)
   Each item: Source Lens (A/B/Spread) / Location (file:line) / Issue Category / Violated Rule / Fix Suggestion (before & after) / Re-check Status
## 7. Compliant Highlights
## 8. Fix Sequence, Multi-Round Closure & Acceptance Checklist
```

### Pass 5: Persist Report & Multi-Agent Blind Review Execution (Verbal Conclusions Do Not Count)

Determine persistence target by operating mode:
- **Linked to an active feature package (`full` / `lite`)**: Write into that package's **`04-review.md`** (preserve round headings and closure trail across multiple rounds);
- **Standalone review (`full` / `lite`, no active feature package)**: Create a dedicated review package via `python <skill-path>/scripts/godkey_gate.py new review-<scope> --type review --state active --project-root <root>`, write the report into **`04-review.md`**, and archive it via `godkey_gate.py archive review-<scope> --project-root <root>` (standalone review packages validate substantive content in `04-review.md` only, without colliding with uncommitted code being reviewed, and skip `qualityGates`; open a standard feature package later if fixes are scheduled);
- **`external` mode**: Output the complete report in chat and persist to a user-specified path if requested.

#### Multi-Agent Blind Review Execution
- While the coordinator runs Lens A (against plan & blueprints), spawn an **independent blind-review agent** for Lens B: pass ONLY the `git diff` (or baseline diff range), the full list of added/modified files (including tests), and project standards paths — **omit implementation chat context, author excuses, and pre-judged conclusions**;
- Any fake split, broken-window spread, test cheating, or production backdoor caught by the blind-review agent is reported directly to the coordinator as `P0/P1`; the coordinator merges Lens A + Lens B into the complete `04-review.md`, drives fixes, and verifies closure against the real `git diff`.

> Never wave through real-chain risks based solely on passing pure-function unit tests; never substitute single-lens author self-review for context-free blind review; never deliver a review report without concrete acceptance criteria.
