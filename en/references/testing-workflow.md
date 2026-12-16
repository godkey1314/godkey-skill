# Testing Workflow

Applies to: authoring tests, executing tests, validating functional behavior and regressions.

> **When to load**: Standalone testing tasks, or Pass 4 verification in [Development Workflow](development-workflow.md). Test tiers, real-chain rules, explicit constrained-environment degradation, and report format live exclusively here.

---

## Global Lock: Execute Pass 0 -> Pass 5 sequentially.

---

## Pass 0: Test Plan & Quality Gate Alignment (Design Before Writing Tests)

1. **Read project testing standards & `.godkey.json` `qualityGates` first**: Identify the project's authoritative lint, typecheck, unit test, and integration test commands (e.g., `ruff`/`eslint`/`golangci-lint`/`checkstyle`/`pytest`/`go test`) and which modes trigger each gate (`commit`/`archive`/`strict`/`hotfix`). In multi-agent workflows, every sub-agent writing tests MUST read the project's core coding and testing standards itself before starting.
2. **Standard feature package**: Fill Section 1 of **`03-test.md`** (in-scope, out-of-scope & reasons, environment/data isolation, core test cases) on disk before writing test code.
3. **Single-file hotfix**: Skip creating a separate plan file; write a minimal reproduction test first and log results in `hotfix-log.md`.
4. **`external` mode**: Present a concise test plan (scope, levels, edge cases) in chat before writing and executing tests.

---

## Pass 1: Scope & Minimum Coverage Bar

Match change types to minimum verification requirements:

| Change Type | Minimum Requirement |
|---|---|
| New / updated data query | At least one integration test verifying real SQL / storage execution |
| New / updated business orchestration | Happy path + key error paths + transaction/side-effect assertions |
| New / updated endpoint | Status codes, response schema, auth, and invalid inputs |
| Threshold / numeric / boundary logic | Zero, null/None, below-limit, exact-limit, and over-limit cases |
| Bug fix | **Write a failing reproduction test first**, then verify it passes after the fix |
| CLI / scripts / gate tools | End-to-end execution in an isolated temporary directory |
| Rules / parsers / algorithms / data pipelines | **Frozen-code independent blind verification on zero-overlap unseen samples or adversarial edge cases** (never rely solely on tuning fixtures) |

Explicitly list **what is not tested and why** (already covered / environment constrained / N/A).

---

## Pass 2: Author Tests (Real Chains First + Explicit Degradation)

### 1. Default Invariant: Verify Real Execution Chains
Pure-function unit tests are only the starting point — **never mock away core dependencies and declare the full chain verified**:

| Chain | Default Requirement |
|---|---|
| Database queries | Real test DB / isolated temp DB / test container — do not mock SQL execution |
| Business orchestration | Wire real collaborators to verify end-to-end call flow & state transitions |
| Background / cron jobs | Trigger execution and verify persisted side effects & idempotency |
| HTTP / CLI interfaces | Issue real HTTP requests or subprocess invocations; assert exit/status codes & output |

### 2. Explicit Constrained-Environment Degradation (No Deadlocks, No Silent Cheating)
When the current environment **objectively lacks external dependencies** (e.g., no DB instance in sandbox, no paid third-party sandbox credentials, no network):
1. Use a controlled test double (Fake / Stub / recorded fixture) at that external boundary to verify contract serialization, parameters, and error paths;
2. **Explicitly mark it in `03-test.md`'s chain matrix and Uncovered Items**: `Constrained Degradation (reason: ...; boundary verified: ...; pending real-chain run in staging)`;
3. Never represent degraded tests as full real-chain verification.

### 3. Anti-Goodhart & Test Purity Invariants (No Test Cheating)

- **Testability as a design signal**: If a target unit cannot be unit-tested via **normal public construction and minimal real collaborators** — requiring constructor bypassing, private-state mutation, type/lint suppression, or hand-rolled in-memory storage/framework fakes to pass — the design is overly coupled. **Never cheat on the test side** — choose one of two paths:
  1. **Extract a pure business logic unit**: Factor pure rules/calculations into a dependency-free, cleanly constructible unit and unit-test that;
  2. **Promote to the real integration test layer**: Verify through a real test DB, test container, or real integration chain.
- **One-way Production -> Test dependency**: Never plant null-checks, type probes, `if TESTING` switches, or relaxed validation branches in production code to accommodate test doubles; tests adapt to genuine production contracts, never the reverse.
- **Test observable business behavior (Anti-Goodhart)**: Assert externally observable outputs, persisted state changes, side effects, and error semantics; never write coverage-padding hollow tests that invoke code without verifying behavior, or brittle tests that assert only mock call counts.
- **Place tests by durable module (No process-named test files)**: Follow the repository's durable domain/module layout and naming conventions (defaulting to `tests/<module>/test_<feature>.<ext>` mirroring source). **Never** create temporary or process-named test files named after tasks, batches, package IDs, waves, or tickets (e.g., `test_batch2_fix.py`, `test_wave3_xxx.spec.ts`) to avoid parallel conflicts or tag tickets.
- **Code freeze & independent holdout verification (Anti-Fixture-Gaming, zero archiving with open bugs)**: For rules, parsers, cleaners, extractors, classifiers, or complex data pipelines, **freeze the code during each verification run**; have a detached read-only verifier run against **zero-overlap unseen real samples or adversarial boundary cases** never touched during tuning, **logging every failure without patching mid-run** (strictly separating own-implementation defects from external/upstream limitations; any external-limitation claim requires **raw input + actual output + local code location** evidence). **Any reproducible own-implementation defect blocks archiving and MUST return to design/implementation for root-cause repair and re-verification** — never log it as a "follow-up" and rush `archive`, and never package a `0 errors` JSON tuned on known failing fixtures as proof of generalization.
- **Edge cases first & data isolation**: Cover `None`/`null`, `0`, empty collections/strings, max/extreme limits, timeouts, and concurrency races; never pollute production environments, and clean up temp fixtures automatically.

---

## Pass 3: Tiered Execution & Root-Cause Analysis

1. **Fast targeted verification during development**: Run **new tests + directly affected regression tests** first for fast feedback, confirming the changes work and adjacent modules remain intact.
2. **Full gate verification (`qualityGates`)**: Before committing or archiving, run `godkey_gate.py check-sync` / `archive` to execute all applicable `qualityGates` configured in `.godkey.json` (lint, typecheck, regression tests, build checks, etc.). **`qualityGates` can never be skipped, and accept no CLI bypass flags or waivers.**
3. **Root-cause every failure first**: **Never comment out, `skip`, suppress checks, or weaken assertions to force green.** Diagnose root cause first:
   - Production code bug -> fix code;
   - Faulty test expectation -> fix test;
   - Fixture/environment issue -> fix test environment and document it.

---

## Pass 4: Coverage Audit & Anti-Cheating Gap Closing

Cross-check against Pass 1 scope and anti-Goodhart discipline (7 mandatory checks):
1. Does every directly modified behavior have automated business-behavior verification?
2. Has every critical chain and core error path been exercised at least once?
3. Are zero, null, and boundary thresholds covered?
4. Were any core dependencies silently mocked without explicit degradation notes?
5. Are there any test-cheating or Goodhart smells (bypassing constructors, suppressing lint/type checks, hand-rolling fake storage engines, coverage-padding hollow tests, mock-call-count-only assertions, process-named test files)?
6. Were any null-checks, type probes, `if TESTING` switches, or backdoor branches planted in production code to accommodate test doubles?
7. (For rules/parsers/algorithms/data pipelines) Was **frozen-code independent verification against zero-overlap unseen samples / adversarial boundaries** executed instead of presenting a tuned fixed-pool JSON?

Any gap or violation found -> return to Pass 2, fix it, and re-run Pass 3.

---

## Pass 5: Persist Test Report

Record **uncovered items & known limitations FIRST**, followed by targeted run commands, actual `qualityGates` gate outputs, pass/total counts, chain verification matrix (including degradation & holdout verification notes), and test hygiene / anti-Goodhart self-check:
- **`full` / `lite` feature package**: Fill Section 2 ("Test Report") of **`03-test.md`**;
- **Hotfix**: Record via `godkey_gate.py hotfix --verify "..."` into `hotfix-log.md`;
- **`external` mode**: Output the full test report with actual executed commands and output summaries in chat.

Never claim "tests passed" verbally without exact commands and real execution results.
