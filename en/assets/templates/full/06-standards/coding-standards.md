# Coding Standards

> Language-agnostic engineering baseline. When a project defines its own standards, project standards take precedence; otherwise this document serves as the default baseline.
> Priority split: **Sections 1–12 are universal hard discipline**; **Section 13 lists default style suggestions when a project has no established convention yet** (compliant existing project patterns take precedence over Section 13).

---

## 1. Authority Hierarchy & Compliant Patterns (Anti-Broken-Window)

Before writing any code in a project, verify the authority hierarchy — never copy legacy code that violates explicit standards as a pattern:

1. **Authority precedence**: `Explicit Project Standards / Architectural Contracts` > `Actual Framework / Runtime Constraints` > `Compliant Existing Style Patterns`;
   - If an explicit project standard conflicts with actual constraints of the dependency framework, stop immediately to sync with the user and update the standard — never work around it silently or guess from memory.
2. **Pattern compliance audit**: Locate an existing module solving a similar problem and verify first whether it complies with layering, security, cleanliness, and testing red lines:
   - **Compliant existing implementation**: Use as a pattern reference — align file layout, naming, method signatures, error handling, and tooling choices;
   - **Non-compliant legacy implementation**: Treat as a **broken window** — never copy it; write new code strictly per explicit standards and log the legacy debt under package open items.
3. If no compliant precedent exists, prefer the simplest, most cohesive, direct solution — never invent style from personal habit or training-data inertia.

---

## 2. Layering Discipline

Every line of code belongs to a clear architectural layer. Dependencies flow strictly downward — never upward or across skipped layers.

| Layer | Responsibilities | Prohibited |
|---|---|---|
| **Interface Layer** | Request/event intake, input validation, business invocation, response formatting | Complex business branching, direct persistence access |
| **Business Layer** | Domain rules, workflow orchestration, transaction boundaries, cross-module coordination | Raw query building or low-level storage connection handling |
| **Data / Infra Layer** | Persistence I/O, external storage/queue clients | Business branching, borrowing unrelated modules' resources |
| **Capability Layer** (optional) | Pure math/stats, external API adapters, AI inference | Hardcoding upstream business decisions |

---

## 3. Module Boundaries, Dependency Convergence & Localized Edits

- **Create a new module when**: it owns a distinct domain, owns its own data model, or is shared by multiple modules. Files MUST be named and placed by **durable domain/module** — never create temporary/process-named files named after tasks, batches, package IDs, waves, or tickets.
- **Extend an existing module when**: it operates on the same domain entity, shares data models, or extends existing behavior.
- **Dependency-convergent true splits (Anti-Fake-Split)**: The test of a valid split for a large module or file is whether each subunit achieves **cohesive responsibility, genuinely fewer external dependencies, and independent constructability/comprehension**. Slicing the same tightly coupled state and dependencies across multiple files via language syntax purely to lower line counts is a **fake split** and is forbidden.
- **Minimal localized edit hygiene**: Make minimal, surgical edits to existing files; never unnecessarily rewrite entire existing files or bundle unrelated mass formatting changes so `git diff` stays clean and reviewable.
- **Anti-overengineering**:
  - Do not implement unrequested features or "drive-by" refactors of unrelated modules;
  - Do not create zero-value abstraction or wrapper layers for single-use scenarios or hypothetical future needs;
  - Three similar code blocks > one premature abstraction; direct calls > pointless multi-layer delegation.

---

## 4. Code Cleanliness (Deletion Beats Retention)

- Delete unused fields, methods, imports, and obsolete compatibility bridges immediately;
- Never leave tombstone comments ("removed", "temporary workaround", "just in case"), commented-out code blocks, or speculative fallback shims;
- Comments explain **why** (domain invariants, non-obvious trade-offs, framework pitfalls), never obvious **what**;
- Never hardcode credentials (API keys, passwords, tokens); never substitute `print` / `console.log` for structured logging.

---

## 5. Dependency Direction & Resource Ownership

- Dependencies remain acyclic and unidirectional;
- **No resource tunneling**: never borrow database sessions, connections, or clients indirectly through unrelated modules — inject dependencies explicitly.

---

## 6. Data & I/O Performance Invariants

| Prohibited | Required Alternative |
|---|---|
| Loading full entity lists just to count them | Run a `COUNT` query |
| Per-item queries inside loops (N+1) | Batch queries or join once |
| Splitting multi-metric aggregates on the same table into separate queries | Combine into a single aggregate query |
| Unbounded table scans (no pagination / time window) | Always bound by pagination, window, or limit |
| Unbounded concurrency (launching N tasks with no cap) | Bound concurrency with a semaphore / worker pool |
| Sharing non-thread/coroutine-safe sessions across concurrent tasks | Acquire isolated sessions or run sequentially |

Hot paths (dashboards, landing endpoints, high-QPS summaries) should read precomputed snapshots or caches instead of recomputing from scratch per request.

---

## 7. Duplication & Abstraction Threshold

Compare sibling files horizontally (same directory, base class, or interface), **provided they share identical domain semantics and future evolution direction** (never force structurally similar code belonging to independent business rules into one shared abstraction):

| Occurrences | Action |
|---|---|
| 1–2 | Keep inline; do not abstract prematurely |
| 3–5 | After confirming aligned domain semantics and evolution, extract a shared module helper |
| 5+ | After confirming aligned domain semantics and evolution, extract a base class, helper module, or shared utility |

---

## 8. Value Semantics Traps

`0`, `""`, `[]`, and `False` are **valid values**, distinct from "missing" (`None` / `null` / `undefined`). Never substitute truthy/falsy checks for null checks:

```python
# Wrong: rate=0 is silently treated as missing!
value = result.get("rate")
rate = to_number(value) if value else None

# Correct: distinguish None from 0 explicitly
rate = to_number(value) if value is not None else None
```

| Language | Proper Missing Check |
|---|---|
| Python | `x is not None` (not `if x`) |
| JavaScript / TS | `x != null` or `x !== undefined && x !== null` (not `!x`) |
| Go | Distinguish pointer `nil` from zero values explicitly |
| Java / Kotlin | `Optional` or explicit `!= null` |
| Rust | `Option<T>` pattern matching |
| C# | `x is not null` / `Nullable<T>.HasValue` |

---

## 9. Generic Component Purity

Generic infrastructure components (executors, middleware, utilities) **must not embed domain-specific branching**. Keep generic protocols domain-agnostic and handle business semantics in business modules.

---

## 10. Testing Discipline (Anti-Goodhart & Testability First)

- **Real chains first**: Pure-function unit tests are only the starting point — **never hide real-chain defects behind mocked core dependencies** (explicitly document constrained-environment degradations per Testing Workflow);
- **Testability as a design signal**: If a unit cannot be unit-tested via **normal public construction and minimal real collaborators** — requiring constructor bypassing, private-state mutation, lint/type suppression, or hand-rolled in-memory storage/framework fakes — **never cheat on the test side**; choose one of two paths: ① extract a pure business logic unit; ② promote to the real integration test layer;
- **One-way Production -> Test dependency**: Never plant null-checks, type probes, `if TESTING` switches, or relaxed validation branches in production code to accommodate test doubles;
- **Anti-Goodhart assertions & durable placement**: Tests must assert observable business behavior (outputs, persisted state, side effects, error semantics) — never write coverage-padding hollow tests or mock-call-count-only assertions; place test files by durable domain/module and never create process-named test files per batch/wave/ticket;
- New data queries, core business orchestration, new endpoints, boundary thresholds, and bug fixes require automated verification; never comment out or `skip` failing tests without fixing the root cause; keep test data isolated from production and clean up after runs.

---

## 11. Security & Trust Boundaries

- **Untrusted input principle**: Validate type, range, and domain legality at the entrypoint for all data from external requests, message queues, webhooks, CLI arguments, or third-party callbacks;
- **Injection defense & path safety**: Use parameterized queries for all DB access, never concatenate unescaped user input into shell commands, and validate target paths against path traversal on file I/O;
- **Centralized authn/authz**: Enforce authentication and data-authorization checks at controlled boundaries; never trust identity or permission claims passed directly by frontend/clients;
- **Sensitive data protection**: Never hardcode or log secrets, tokens, passwords, private keys, or plaintext PII in code, logs, stack traces, or test fixtures.

---

## 12. Frontend Standards (If Applicable)

- **Stable derived state**: use `computed` / `useMemo` / `$derived`; never rebuild stateful objects inside render paths;
- **Async race protection**: guard overlapping/rapid async requests with monotonic request tokens or `AbortController` to discard stale responses;
- **Duplicate request guards**: prevent concurrent double-submits/fetches while loading;
- **Shared formatters**: centralize status labels, dates, currency, and badge colors in shared utilities rather than copying across pages.

---

## 13. Default Style Suggestions (When No Project Pattern Exists)

> Applies only when the project has no established convention; if the project uses another compliant convention (e.g., Go/Pydantic multi-model files, Tailwind/CSS Modules), follow **Section 1 "Authority Hierarchy & Compliant Patterns"** (never copy broken windows).

- **Domain constants & magic values**: promote status codes, type tags, and domain enums used in multiple places into named enums or constants rather than scattering bare numbers/strings.
- **Model separation**: keep persistence entities separated from public API DTOs / view models to avoid leaking raw table models directly.
- **Styling**: prefer existing UI library components and theme variables over scattered inline styles.
- **Formatting**: keep consistent indentation (no mixed tabs/spaces), group imports (stdlib -> third-party -> local), and follow native language naming conventions (e.g., Python `snake_case`, Java/TS `camelCase`).
