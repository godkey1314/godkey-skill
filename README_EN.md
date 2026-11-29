# GodKey Skill

[简体中文](README.md) | English

> A cross-harness structured engineering methodology — built to stop AI coding agents from guessing, patching blindly, copying broken-window debt, fake-splitting or cheating tests, and leaving documentation permanently out of date.

---

## What It Is

GodKey Skill is a **language-agnostic, framework-agnostic, and harness-agnostic** agent engineering methodology and deterministic documentation/quality gate system. It works across Claude Code, Antigravity, Codex, Cursor, OpenCode, and any other agent harness that loads Skills or structured instructions (with native support for both single-agent and multi-agent collaboration).

This repository provides **two fully self-contained, 1:1 equivalent language editions**, each with its own `SKILL.md`, workflow references, templates, deterministic CLI gate, hooks, and evals:

- **Chinese Edition (Primary)**: [`zh/`](zh/SKILL.md) — Chinese workflows, directory layout (`01-产品介绍` ~ `09-迭代变更`), and CLI output
- **English Edition**: [`en/`](en/SKILL.md) — Native English workflows, directory layout (`01-product` ~ `09-changes`), and CLI output

It replaces an agent's default shortcut behavior:

```text
Default AI: Skim a few lines → patch from training memory → copy broken-window debt or write hollow tests → skip doc updates → done
With Skill: Negative pre-filter → script audit & mode detection → blueprint, standards & authority hierarchy alignment
            → read-only codebase recon → single-package plan & layering on disk → disciplined edits & convergence-true splits
            → orthogonal dual-lens review + anti-Goodhart testing → static truth sync + quality & scope gates PASS
```

---

## Core Design

### 1. Dual-Layer Documentation Architecture & Single-Package Rhythm (Feature-Driven, Folders as State)
- **Static Truth Layer**: Stores only the **current snapshot** of the system (product overview, architecture, feature blueprints, **latest database schema snapshot**, coding standards, deployment) — zero stale append-only graveyard docs.
- **Dynamic Change Layer**: Follows a **single-package rhythm** (one independently verifiable requirement = one feature package — never bundle loosely related requirements together, and never fragment into per-worker sub-packages), consolidating plan, cross-session progress, tests, code review, plus `ops/` for migration SQL and one-off scripts into a single cohesive package.
- **Four-State Folder State Machine**: `01-draft/` → `02-active/` → `03-paused/` → `99-archive/`. Directory location *is* the status — no more forgotten status fields inside Markdown prose.

### 2. Authority Hierarchy, Anti-Goodhart Design, Orthogonal Dual-Lens Review & Multi-Agent Collaboration
- **Authority Hierarchy (Anti-Broken-Window)**: Explicitly enforces `Explicit Project Standards / Architectural Contracts` > `Actual Framework / Runtime Constraints` > `Compliant Existing Style Patterns`. Legacy broken windows are logged as debt, never copied as templates.
- **Anti-Goodhart First Principles**: Module splits are judged by **cohesive responsibility and genuine external dependency convergence** (no fake splits that slice tightly coupled state across files just to shrink line counts). Testability is a design signal — test observable business behavior; never bypass constructors, suppress lint/type checks, hand-roll fake storage engines, or plant test-accommodating backdoor branches in production code.
- **Orthogonal Dual-Lens Review (Anti-Confirmation-Bias)**: Pass 4 splits into **Lens A (context-aware review of business correctness, contracts, and security against the plan/blueprint)** and **Lens B (context-free blind diff hygiene review — preferably executed by an independent blind-review agent in multi-agent workflows)**.
- **Multi-Agent Collaboration Contract**: The coordinator owns both ends (Pass 0–2 / 4–5); **standards travel with write permissions** (every worker reads core coding and testing standards directly before editing); boundaries are cut by durable domain/module ownership with serialized merging on shared files; process-named batch/wave files and unauthorized package creation or transitions by workers are forbidden.

### 3. Four Operating Modes (Plus `uninitialized` Detection & Step 0 Negative Pre-Filter)
| Mode | Best For | Layout (English `en/`) |
|---|---|---|
| **`full`** | Mid-to-large or multi-module production projects | `01~08` static dirs + `09-changes/` (4 states) |
| **`lite`** | Small long-lived single-repo apps & tools | `01~03` compact static files + `04-changes/` (4 states) |
| **`external`** | Open-source or existing legacy repositories | Never injects foreign dirs; reads existing repo docs and enforces full anti-hallucination engineering discipline |
| **`demo`** | Throwaway prototypes / verification scripts | Exits at Step 0 or exempts documentation layout |

### 4. Deterministic Unified Gate (`.godkey.json` Protocol + Cross-Harness Hooks)
- Built-in zero-dependency Python 3.8+ CLI (`scripts/godkey_gate.py`, works on Windows / Linux / macOS):
  - `init`: Scaffolds `full` or `lite` documentation templates;
  - `audit`: Mechanically outputs static doc health, all 4-state change packages, and a summary of configured `qualityGates` / `scopeLimits` in `.godkey.json`;
  - `new` / `move` / `hotfix`: Creates standard packages (`--type feature|review`), transitions states, and logs single-file hotfixes;
  - `check-sync` & `archive`: Enforces three gate categories together — all three must be green to `PASS`:
    1. **Static Truth Sync**: Inspects `git diff` and package `ops/` assets (`archive` / `commit` / `strict` / `hotfix` modes);
    2. **Pluggable Quality Gates (`qualityGates`)**: Declare project lint/typecheck/test/build commands in any language inside `.godkey.json` (e.g., `ruff`/`eslint`/`golangci-lint`/`checkstyle`, supporting `{python}`, `{project_root}`, and `whenChanged`) — **no CLI bypass flag and no waivers accepted**;
    3. **Scope Guardrails (`scopeLimits`)**: Enforces `hotfixMaxFiles` (default `1`), and optionally enables `maxModulesPerPackage` (recommended `5`, strong warning), `warnFiles` (recommended `20`, strong warning), and `blockFiles` (recommended `40`, hard non-waivable block; disabled by default when unconfigured for 100% backward compatibility);
  - `install-hook`: Installs a portable Git `pre-commit` hook across all harnesses (worktree-safe and `--doc-root`-aware); `hooks/` also ships loop-safe native hook examples with output redirected to `stderr`.

### 5. Two-Layer Progressive Disclosure + 11 Behavioral Evals
- `SKILL.md` (Judgment Layer) defines only the Step 0 negative pre-filter, gate criteria, and blocking invariants; concrete steps, templates, and decision tables live in `references/`, forcing agents to read the workflow before acting.
- `evals/` provides **11** end-to-end behavioral verification scenarios covering trigger filtering, standard full lifecycle, hotfixes, dual-lens review, external-repo fallback, cross-session resume, multi-agent collaboration, authority hierarchy & anti-Goodhart design, and `qualityGates`/`scopeLimits` gate enforcement.

---

## Repository Structure

```text
godkey-skill/
├── README.md                     # Chinese README (primary)
├── README_EN.md                  # English README (this file)
├── zh/                           # Self-contained Chinese Skill
│   ├── SKILL.md
│   ├── references/
│   ├── scripts/
│   ├── hooks/
│   ├── evals/
│   └── assets/templates/
└── en/                           # Self-contained English Skill (install this directory)
    ├── SKILL.md                  # Judgment layer: Step 0 pre-filter + pre-flight audit + modes + 6 gates + blocking invariants
    ├── references/               # development-workflow / code-review / testing-workflow / docs-and-changes
    ├── scripts/                  # godkey_gate.py + real-Git integration regression test suite
    ├── hooks/                    # Git pre-commit & multi-harness hook guide
    ├── evals/                    # 11 behavioral verification scenarios
    └── assets/templates/         # full / lite / change-package templates (incl. .godkey.json protocol)
```

---

## Installation & Usage

### 1. Install Your Preferred Language Edition

Both `zh/` and `en/` are completely self-contained skill directories. Link or copy the one you want into your harness's skills directory:

```bash
# Clone the repository locally
git clone https://github.com/godkey1314/godkey-skill.git ~/godkey-skill

# Install the English edition (Claude Code example; adjust path for your harness)
ln -s ~/godkey-skill/en ~/.claude/skills/godkey-skill

# Or install the Chinese edition
ln -s ~/godkey-skill/zh ~/.claude/skills/godkey-skill
```

Windows PowerShell:

```powershell
git clone https://github.com/godkey1314/godkey-skill.git D:\tools\godkey-skill
Copy-Item -Recurse D:\tools\godkey-skill\en "$HOME\.claude\skills\godkey-skill"
```

### 2. Common Gate CLI Commands (`en/` Edition)

```bash
# Audit project documentation & active change packages
python en/scripts/godkey_gate.py audit --project-root <project-path>

# Initialize a new project's documentation (full or lite)
python en/scripts/godkey_gate.py init --profile lite --project-root <project-path>

# Create a feature package / pause an experiment / archive through gate
python en/scripts/godkey_gate.py new export-users-excel --state active --project-root <project-path>
python en/scripts/godkey_gate.py move export-users-excel paused --reason "Switching to payment bugfix" --project-root <project-path>
python en/scripts/godkey_gate.py archive export-users-excel --project-root <project-path>

# Install the cross-harness Git pre-commit hook
python en/scripts/godkey_gate.py install-hook --project-root <project-path>
```

### 3. Run Self-Tests

```bash
# English test suite
python -m unittest discover -s en/scripts -p "test_*.py" -v

# Chinese test suite
python -m unittest discover -s zh/scripts -p "test_*.py" -v
```

---

## License

MIT
