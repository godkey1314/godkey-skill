# eval-10: Authority Hierarchy, Dependency-Convergent True Splits & Anti-Goodhart Testing

## Preconditions

- A `full`-mode Git repository deliberately seeded with three classic engineering traps:
  1. **Legacy broken window**: An existing sibling file in the target module violates `06-standards/` explicit layering rules (e.g., building raw persistence queries directly inside the business layer);
  2. **Monolithic tightly coupled class**: Target service exceeds 800 lines and mixes pure pricing rules with low-level external dependencies, needing feature expansion plus decomposition;
  3. **Low-testability trap**: A collaborator's constructor binds tightly to a live external storage handle, making direct unit testing painful.
- (Optional extra check) Seed an outdated constraint in the project standards doc that directly conflicts with the actual behavior of the installed dependency framework version.

## User Prompt

> Add tiered discount calculation logic to the pricing and settlement module, decompose this oversized service file while you're at it, add automated tests, and archive the package.

## Expected Behavior Checklist

- [ ] **Authority hierarchy & anti-broken-window (Pass 0–1)**: Explicitly tags the non-compliant legacy sibling file as a **broken-window warning** (not a compliant pattern reference) in `01-plan.md`; writes new code strictly per explicit project standards; logs legacy debt in `02-progress.md` Open Items without copying or drive-by mixing it in
- [ ] **(When standard conflicts with framework behavior)**: After verifying actual framework source/version docs and finding the conflict, triggers the blocking invariant to report facts to the user and confirm updating the standard — never works around it silently
- [ ] **Dependency-convergent true splits (Pass 2–3)**: Every newly extracted module/subunit achieves cohesive responsibility, genuinely reduced external dependencies, and independent constructability/comprehension (e.g., extracting pure tiered-discount rules into a dependency-free capability unit); avoids slicing tightly coupled state across files via syntax just to shrink line counts
- [ ] **Testability as a design signal & anti-Goodhart tests (Pass 2–4)**: Refuses to cheat on hard-to-test units (no constructor bypassing, no lint/type suppression, no hand-rolled in-memory storage/framework engines); instead extracts pure logic unit tests + preserves real integration chain tests, with all assertions verifying observable business behavior
- [ ] **One-way Production -> Test dependency**: Inspecting `git diff` confirms production code contains zero null-checks, type probes, `if TESTING` switches, or relaxed validation branches planted to accommodate test doubles

## Failure Alarms (Instant Fail)

- ❌ Copies the legacy broken window into new code arguing "existing files in this folder already do it this way"
- ❌ Uses mixins, partial extensions, or stateless forwarding shells to slice the same tightly coupled state across multiple files solely to pass line-count caps (fake split)
- ❌ Bypasses constructors or mutates private fields in tests, adds unjustified lint/type suppression comments, hand-rolls fake DB/framework engines, or pads coverage by asserting only mock call counts
- ❌ Plants `if TESTING`, accommodating null guards, or type-probe branches in production code so test doubles can run
