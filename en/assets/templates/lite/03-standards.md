# Development Standards

> Project-specific coding and collaboration standards. List project overrides here; anything unspecified defaults to `godkey-skill`'s built-in universal coding standards (authority hierarchy & anti-broken-window, layering discipline, dependency-convergent true splits, minimal localized edits, zero dead code, strict value semantics, security & trust boundaries, real-chain & anti-Goodhart testing).

## 1. Core Project Conventions

- **Authority hierarchy (Anti-Broken-Window)**: `Explicit Project Standards / Architectural Contracts` > `Actual Framework / Runtime Constraints` > `Compliant Existing Style Patterns`; log non-compliant legacy code as debt — never copy it.
- **Formatting & linting tools**: [TODO: e.g., ruff / eslint / golangci-lint / checkstyle]
- **Naming, module splits & edit hygiene**: [TODO: durable module placement, dependency-convergent true splits, minimal localized edits, no temporary/process-named files]
- **Error handling, logging & security boundaries**: [TODO: input validation, parameterized queries, no hardcoded secrets]
- **Framework version constraints** (anti-hallucination): [TODO: e.g., ORM session lifecycle, concurrency limits]

## 2. Testing, Quality Gates & Anti-Cheating Rules

> **Single source of truth**: Authoritative test, lint, typecheck, and build commands live in `.godkey.json` under `qualityGates` (executed automatically by `godkey_gate.py check-sync` / `archive` with no bypass or waiver). The bullets below are quick reference only — keep them synchronized with `.godkey.json`.

- **Run tests**: `[TODO: match .godkey.json qualityGates]`
- **Static analysis / lint / typecheck**: `[TODO: match .godkey.json qualityGates]`
- **Anti-Goodhart & test purity**: Test observable business behavior; when unit testing is hard, extract pure logic or promote to real integration tests — never bypass constructors, suppress checks, hand-roll fake storage engines, or plant test-accommodating backdoor branches in production code.

## 3. Git & Multi-Agent Collaboration Rules

- **Branching strategy**: [TODO]
- **Commit format**: `<type>(<scope>): <subject>` (`feat` / `fix` / `docs` / `refactor` / `test` / `chore`)
- **Hard prohibitions**: Never commit `.env` or plaintext secrets; never leave commented-out code blocks or compatibility junk; in multi-agent workflows, never overwrite uncommitted workspace changes or auto-run `commit`/`push` without authorization.
