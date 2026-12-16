# Review & Self-Check: {{FEATURE_NAME}}

> Records the Pass 4 orthogonal dual-lens review (Lens A: correctness & contracts + Lens B: context-free blind diff hygiene) or standalone code review findings and closure trail.
> For doc-only/non-code changes, add an auditable waiver on its own line:
> `<!-- artifact-waiver: review | concrete reason (min 12 chars) -->`

## 1. Review Scope, Baseline & Lens Configuration

- **Referenced standards & authority hierarchy**: [TODO: Project coding standards & actual framework constraints; following `Explicit Standards > Actual Framework Constraints > Compliant Existing Patterns`]
- **Files reviewed & baseline**: [TODO: Baseline commit and full list of business files, config files, and test files]
- **Dual-lens & frozen verification setup**: [TODO: Lens A (Lead / with plan context); Lens B (1 context-free read-only full blind review; incremental diff re-check for P0/P1 fixes); whether frozen-code unseen holdout verification was executed]

## 2. Residual Risks, Uncovered Blind Spots & Overall Verdict (Anti-Good-News First)

- **Residual defects & known physical limitations**: [TODO: List ALL unresolved defects, counterexamples, and external/upstream limitations FIRST (any attribution to external/upstream limitations MUST include raw input, actual output, and local code-location evidence); never downgrade reproducible own-implementation defects into "future follow-ups" and archive with open bugs; if none, state verified scope explicitly]
- **Uncovered blind spots**: [TODO: Uncovered environments, scenarios, or data boundaries]
- **Overall verdict**: [TODO: BLOCK pending fixes / PASS (1 full blind review + incremental re-check with zero open P0/P1 or verification-reproduced defects)]
- **Open P0 / P1 count**: P0 = 0, P1 = 0 (must both be 0 to archive; log resolved items in Sections 3 & 8; P2 = 0, P3 = 0)

## 3. Issue List (P0 / P1 / P2 / P3)

### P0 Blocker
- [None / Source lens (A/B/Spread/Holdout) + file:line + category + violated rule + before/after fix + re-check status]

### P1 High Priority
- [None / Source lens (A/B/Spread/Holdout) + file:line + category + violated rule + before/after fix + re-check status]

### P2 / P3 Medium & Low
- [None / Source lens (A/B/Spread/Holdout) + file:line + suggestion]

## 4. Lens A: Implementation Correctness, Contracts & Security (Context-Aware)

- **Business rules & state machines**: [TODO: concrete finding]
- **Boundary conditions & value semantics** (`0`/`""`/`[]`/`None`, overflows & concurrency): [TODO: concrete finding]
- **External contracts & compatibility** (API / events / DB changes & `ops/`): [TODO: concrete finding]
- **Security & trust boundaries** (authn/authz / input validation / injection defense / secrets): [TODO: concrete finding]

## 5. Lens B: Context-Free Blind Diff Hygiene Review (5 Tracks, Fresh Stateless Context)

- **Track 1 — Architectural Compliance, Domain Ownership & Dependency Convergence** (layering / domain ownership & single source of truth / resource tunneling / generic component purity / anti-fake-split & complexity convergence): [TODO: concrete finding]
- **Track 2 — Code Quality, Localized Edit Hygiene & Anti-Patch-Pollution** (anti-prototype-porting & anti-sample-overfitting keyword/regex patches / duplication & abstraction / dead code & magic values / minimal localized edits / anti-broken-window copying): [TODO: concrete finding]
- **Track 3 — Performance, Concurrency & Actual Framework Constraints** (N+1 / unbounded scans & concurrency / session lifecycle / hot-path caching): [TODO: concrete finding]
- **Track 4 — Test Purity, Anti-Cheating & Independent Holdout Verification** (durable module placement / no constructor bypassing, check suppression, or fake storage engines / no production test backdoors / observable business behavior / frozen-code unseen sample verification): [TODO: concrete finding]
- **Track 5 — Frontend Specifics** (if applicable: derived state stability / async race guard / duplicate request prevention / formatter reuse): [Write N/A if not applicable]

## 6. Pattern Spread Results (Current-Round Must-Fix vs. Legacy Debt)

- **Sweep scope**: [TODO: Sibling files/modules inspected]
- **Sibling defects introduced in this round (added to must-fix list)**: [Write "None" if none]
- **Pre-existing legacy broken windows (not copied, not mixed in, logged in `02-progress.md` Open Items)**: [Write "None" if none]

## 7. Compliant Highlights

- [TODO: Verified highlights/modules complying with layering, dependency convergence, real-chain tests, and security boundaries]

## 8. Fix Sequence, Incremental Re-Check Closure & Acceptance Checklist

### Fix Sequence & Re-Check Closure Log
- **Round 1 (Full Blind Review)**: [Record frozen-code findings; only P0/P1 block approval (reuse warm Worker context for rework in Orchestration Mode; minor wrap-up polish may be handled by Lead)]
- **Incremental Re-Check (if P0/P1 reworked)**: [Verify only the incremental fix `git diff` and affected boundary; P2/P3 and minor polish never trigger another full-repo blind review; hard cap: 2 rounds]

### Acceptance Checklist
- [ ] All Lens A, context-free Lens B, pattern-spread, and verification-reproduced P0/P1 or own-implementation defects resolved and verified via incremental re-check
- [ ] Zero cross-domain master-data copying, zero prototype layout porting, zero sample-overfitting keyword/regex patches, zero fake splits, zero copied legacy broken windows, zero production test backdoors, and zero test cheating
- [ ] Frozen-code zero-overlap unseen sample / adversarial verification completed for rules/parsers/algorithms/data pipelines (mark N/A if not applicable)
- [ ] Dead code and compatibility junk completely deleted; no known own design/implementation defects downgraded to "future follow-ups" (any external/upstream limitations backed by input + output + local code evidence)
- [ ] Static truth docs synchronized with latest design, and `godkey_gate.py` (artifact closure + static sync + `qualityGates` + `scopeLimits`) returns `PASS`
