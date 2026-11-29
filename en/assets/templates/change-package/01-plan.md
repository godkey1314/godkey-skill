# Plan: {{FEATURE_NAME}}

> Created: {{DATE}}

## 1. Background & Objectives

- **Business context**: [TODO: Why this change is needed]
- **Goals & acceptance criteria**: [TODO: Concrete definition of done]

## 2. Blueprint, Authority Hierarchy & Gate Alignment (Pass 0 Summary)

- **Referenced static docs**: [TODO: e.g. `03-architecture/`, `04-feature-design/`, `05-database/` in full mode, or `01-project-overview.md`, `02-architecture-and-design.md` in lite mode]
- **Authority hierarchy & constraints**: `Explicit Project Standards / Architectural Contracts` > `Actual Framework / Runtime Constraints` > `Compliant Existing Style Patterns`
  - [TODO: Applicable standard clauses / exact framework version & critical constraints / relevant `.godkey.json` `qualityGates` & `scopeLimits`]

## 3. Codebase Recon (Pass 1 Summary)

### Direct Changes
- [TODO: `path/to/file` — role and intended modification]

### Indirectly Affected (Upstream Callers)
- [TODO: `path/to/caller` — impact assessment]

### Indirectly Affected (Downstream Dependencies / Base Classes / Interfaces)
- [TODO: `path/to/base_or_dep` — contracts and constraints]

### Compliant Pattern References / Broken-Window Warnings / Excluded
- **Compliant pattern references**: [TODO: Same-layer module verified compliant with explicit standards]
- **Broken-window warnings**: [TODO: Non-compliant legacy implementations; DO NOT copy — log as debt in `02-progress.md`; write "None" if none]
- **Excluded**: [TODO: Sibling files handling different domain objects; write "None" if none]

## 4. Implementation, Layering & Anti-Goodhart Design (Pass 2 Summary)

### Core Approach & Trade-offs
- [TODO: Core design decisions, alternatives considered, and rationale]

### Layered Change Table
| File (Durable Domain/Module Path) | Change Type | Layer | Description |
|---|---|---|---|
| [TODO] | add/modify/delete | interface/service/data/capability | [summary] |

### Dependency Convergence & Testability Check
- **Dependency convergence (Anti-Fake-Split)**: [TODO: If splitting modules, state cohesion and external dependency convergence of each subunit; otherwise write "No large-module split"]
- **Testability verification**: [TODO: Unit tests via normal public construction + minimal real collaborators, or extract pure logic / promote to real integration tests; no constructor bypassing or production test backdoors]
- **Scope check (against `scopeLimits`)**: [TODO: Estimated X business files modified across Y modules; confirm single-package rhythm]

### Multi-Agent Dispatch Boundaries (Optional — Leave Blank for Single-Agent)
> Rule: Slice by durable domain/module boundaries; serialize and merge whenever two streams must modify the same existing file; never create temporary/process-named files per batch/wave/ticket; workers with write permissions must self-read project coding and testing standards before starting and must never create packages or run `move`/`archive`.

| Worker Role | Durable File Path List | Responsibilities & Contract Boundary | Serialization Point / Required Standards Paths |
|---|---|---|---|
| [Leave blank for single-agent] | | | |

## 5. Impact Analysis & Operational Changes

- **Feature / API impact**: [TODO]
- **Database impact**: [TODO: Place migration SQL in this package's `ops/` and sync static schema snapshot before archive]
- **Config / deployment impact**: [TODO: Document new env vars, scripts, and rollout steps in `ops/deploy-notes.md`]

## 6. Testing Focus

- **Core path**: [TODO]
- **Boundary conditions**: [TODO]
- **Error paths**: [TODO]
