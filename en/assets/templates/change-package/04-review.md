# Review & Self-Check: {{FEATURE_NAME}}

> Records the Pass 4 orthogonal dual-lens review (Lens A: correctness & contracts + Lens B: context-free blind diff hygiene) or standalone code review findings and closure trail.
> For doc-only/non-code changes, add an auditable waiver on its own line:
> `<!-- artifact-waiver: review | concrete reason (min 12 chars) -->`

## 1. Review Scope, Baseline & Lens Configuration

- **Referenced standards & authority hierarchy**: [TODO: Project coding standards & actual framework constraints; following `Explicit Standards > Actual Framework Constraints > Compliant Existing Patterns`]
- **Files reviewed & baseline**: [TODO: Baseline commit and full list of business files, config files, and test files]
- **Dual-lens setup**: [TODO: Lens A (coordinator / with plan context); Lens B (independent blind-review agent or context-free blind diff review)]

## 2. Readiness & Overall Verdict

- **Overall verdict**: [TODO: Pass / Pass after X fix rounds / Blocked]
- **P0 / P1 / P2 / P3 count**: P0 = 0, P1 = 0, P2 = 0, P3 = 0

## 3. Lens A: Implementation Correctness, Contracts & Security (Context-Aware)

- **Business rules & state machines**: [TODO: concrete finding]
- **Boundary conditions & value semantics** (`0`/`""`/`[]`/`None`, overflows & concurrency): [TODO: concrete finding]
- **External contracts & compatibility** (API / events / DB changes & `ops/`): [TODO: concrete finding]
- **Security & trust boundaries** (authn/authz / input validation / injection defense / secrets): [TODO: concrete finding]

## 4. Lens B: Context-Free Blind Diff Hygiene Review (5 Tracks, Detached from Implementation Context)

- **Track 1 — Architectural Compliance & Dependency Convergence** (layering / resource tunneling / generic component purity / anti-fake-split & complexity convergence): [TODO: concrete finding]
- **Track 2 — Code Quality, Localized Edit Hygiene & Broken-Window Prevention** (duplication & abstraction / dead code & magic values / minimal localized edits / anti-broken-window copying): [TODO: concrete finding]
- **Track 3 — Performance, Concurrency & Actual Framework Constraints** (N+1 / unbounded scans & concurrency / session lifecycle / hot-path caching): [TODO: concrete finding]
- **Track 4 — Test Purity & Anti-Cheating** (durable module placement / no constructor bypassing, check suppression, or fake storage engines / no production test backdoors / observable business behavior): [TODO: concrete finding]
- **Track 5 — Frontend Specifics** (if applicable: derived state stability / async race guard / duplicate request prevention / formatter reuse): [Write N/A if not applicable]

## 5. Pattern Spread Results (Current-Round Must-Fix vs. Legacy Debt)

- **Sweep scope**: [TODO: Sibling files/modules inspected]
- **Sibling defects introduced in this round (added to must-fix list)**: [Write "None" if none]
- **Pre-existing legacy broken windows (not copied, not mixed in, logged in `02-progress.md` Open Items)**: [Write "None" if none]

## 6. Issue List (P0 / P1 / P2 / P3)

### P0 Blocker
- [None / Source lens (A/B/Spread) + file:line + category + violated rule + before/after fix + re-check status]

### P1 High Priority
- [None / Source lens (A/B/Spread) + file:line + category + violated rule + before/after fix + re-check status]

### P2 / P3 Medium & Low
- [None / Source lens (A/B/Spread) + file:line + suggestion]

## 7. Compliant Highlights

- [TODO: Verified highlights/modules complying with layering, dependency convergence, real-chain tests, and security boundaries]

## 8. Fix Sequence, Multi-Round Closure & Acceptance Checklist

### Fix Sequence & Multi-Round Closure Log
- **Round 1**: [Record findings and fixes for this round; append rounds as needed]

### Acceptance Checklist
- [ ] All Lens A & Lens B P0/P1 issues and current-round pattern-spread defects resolved and re-verified to zero
- [ ] Zero fake splits, zero copied legacy broken windows, zero production test backdoors, and zero test cheating
- [ ] Dead code and compatibility junk completely deleted
- [ ] Static truth docs synchronized with latest design, and `godkey_gate.py` (static sync + `qualityGates` + `scopeLimits`) returns `PASS`
