# System Architecture

> Static truth snapshot: defines active architectural layers, module boundaries, and key runtime invariants. Update before archiving any architectural or dependency change.

## 1. Topology Overview

```text
[TODO: Client / Interface / Service / Capability / Data & External Services diagram]
```

## 2. Layers & Directory Mapping

| Layer | Directory | Responsibilities | Prohibited Crossings |
|-------|-----------|------------------|----------------------|
| Interface | `[TODO]` | Routing, input validation, auth, response shaping | Business rules, raw SQL |
| Business | `[TODO]` | Domain rules, transactions, orchestration | Persistence implementation details |
| Data / Infra | `[TODO]` | Persistence I/O, query building, connection lifecycle | Business branching, resource tunneling |
| Capability (optional) | `[TODO]` | Pure computation, external API adapters, AI inference | Hardcoded upstream business decisions |

## 3. Module Boundaries, Dependency Convergence & Scope Governance

| Module | Boundary | Allowed Dependencies | Forbidden Dependencies |
|--------|----------|----------------------|------------------------|
| [Module 1] | [TODO] | | |

- **Dependency convergence & anti-fake-split**: Splitting a module or large file must leave each subunit with cohesive responsibility, genuinely fewer external dependencies, and independent constructability/testability — never slice tightly coupled code across files via language syntax purely to shrink line counts.
- **Single-package scope guardrails**: Configure per-iteration module and file change limits as needed in `.godkey.json` `scopeLimits` (`maxModulesPerPackage`, `warnFiles`, and `blockFiles` are disabled by default when unconfigured for backward compatibility; recommended values: `maxModulesPerPackage = 5`, `warnFiles = 20`, `blockFiles = 40`).

## 4. Cross-Cutting Invariants

- **Auth & Authorization**: [TODO]
- **Concurrency, Transactions & Session Lifecycle** (critical anti-hallucination guard): [TODO]
- **Caching & Hot Paths**: [TODO]
- **Error Handling & Observability**: [TODO]
