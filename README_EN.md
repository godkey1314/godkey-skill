# GodKey Skill

[简体中文](README.md) | English

> A cross-harness structured engineering methodology — built to stop AI coding agents from guessing, drifting inside bloated single contexts, stacking sample-fitted patches, copying broken-window debt, fake-splitting or cheating tests, hiding defects behind good-news summaries, and leaving documentation out of date.

---

## What It Is

GodKey Skill is a **language-agnostic, framework-agnostic, and harness-agnostic** agent engineering methodology and deterministic documentation/quality gate system. It works across Claude Code, Antigravity, Codex, Cursor, OpenCode, and any other agent harness that loads Skills or structured instructions (with native support for both single-agent and multi-agent collaboration).

This repository provides **two fully self-contained, 1:1 equivalent language editions**, each with its own `SKILL.md`, workflow references, templates, deterministic CLI gate, hooks, and evals:

- **Chinese Edition (Primary)**: [`zh/`](zh/SKILL.md) — Chinese workflows, directory layout (`01-产品介绍` ~ `09-迭代变更`), and CLI output
- **English Edition**: [`en/`](en/SKILL.md) — Native English workflows, directory layout (`01-product` ~ `09-changes`), and CLI output

Once you enter a **formal engineering implementation or code review task**, it replaces an agent's shortcut workflow (without hijacking non-engineering conversations or overriding explicit user role boundaries):

```text
Default AI: Skim a few lines → patch from training memory → copy broken-window debt or write hollow tests → skip doc updates → done
With Skill: Action-gated entry → script audit & mode detection → blueprint, standards & authority hierarchy alignment
            → read-only codebase recon & single-session / opt-in orchestration routing → single-package plan & layering on disk
            → precise implementation (anti-prototype-porting & anti-sample-patching) → code-freeze 1-pass blind review & incremental re-check (anti-good-news)
            → static truth sync + quality & scope gates PASS
```

---

## Core Design

### 1. Dual-Layer Documentation Architecture & Single-Package Rhythm (Feature-Driven, Folders as State)
- **Static Truth Layer**: Stores only the **current snapshot** of the system (product overview, architecture, feature blueprints, **latest database schema snapshot**, coding standards, deployment) — zero stale append-only graveyard docs.
- **Dynamic Change Layer**: Follows a **single-package rhythm** (one independently verifiable requirement = one feature package — never bundle loosely related requirements together, and never fragment into per-worker sub-packages), consolidating plan, cross-session progress, tests, code review, plus `ops/` for migration SQL and one-off scripts into a single cohesive package.
- **Four-State Folder State Machine**: `01-draft/` → `02-active/` → `03-paused/` → `99-archive/`. Directory location *is* the status — no more forgotten status fields inside Markdown prose.

### 2. Authority Hierarchy, Anti-Goodhart Design, Single-Session First & 1-Pass Blind Review + Incremental Re-Check
- **Authority Hierarchy (Anti-Broken-Window)**: Explicitly enforces `Explicit Project Standards / Architectural Contracts` > `Actual Framework / Runtime Constraints` > `Compliant Existing Style Patterns`. Legacy broken windows are logged as debt, never copied; **domain ownership & single source of truth** forbid hardcoding another domain's master data or porting temporary prototype/experiment layouts directly into production, and sample-fitted keyword/regex patches are strictly forbidden.
- **Anti-Goodhart First Principles**: Module splits are judged by **cohesive responsibility and genuine external dependency convergence** (no fake splits). Testability is a design signal — test observable business behavior; never bypass constructors, suppress lint/type checks, hand-roll fake storage engines, or plant production test backdoors.
- **Single-Session First + Opt-In Orchestration**: **The user is the true decision-maker, and explicit user role boundaries always supersede this skill's default Lead assumption** (ask for sign-off only when genuinely blocked — never toss bare black-box A/B buttons or push unsolicited next-step plans). Defaults to **`orchestration.mode = "single"`** so 90% of day-to-day work runs directly through Pass 0–3 without cold-start Worker overhead; enters Orchestration Mode only on explicit opt-in or large-scale parallel thresholds (`auto` default `>= 12` business files and `>= 3` modules) — Workers must self-read all required standards first, stop & push back if the plan itself violates explicit standards, and be reused via warm context for rework while Lead may directly polish small integration tweaks; harnesses without subagents degrade cleanly to copy-paste fresh-session handoff briefs.
- **Code Freeze + 1-Pass Full Blind Review + Incremental Re-Check + Anti-Good-News Delivery**: Pass 4 enforces **Code Freeze** (zero patching mid-verification), splitting into **Lens A (Lead checking plan & real `git diff`)** and **Lens B (one context-free read-only full blind review — never fed excuses or priming "focus only on these items" scorecards)**; **only P0/P1 block approval** (P2/P3 and minor polish never trigger another full-repo blind review), and P0/P1 fixes are verified via the incremental `git diff` (hard cap: 2 rounds); rules/parsers/algorithms require frozen-code zero-overlap unseen holdout verification; delivery reports **residual defects & blind spots FIRST, highlights LAST**.

### 3. Four Operating Modes (Plus `uninitialized` Detection & Step 0 Action-Gated Entry)
| Mode | Best For | Layout (English `en/`) |
|---|---|---|
| **`full`** | Mid-to-large or multi-module production projects | `01~08` static dirs + `09-changes/` (4 states) |
| **`lite`** | Small long-lived single-repo apps & tools | `01~03` compact static files + `04-changes/` (4 states) |
| **`external`** | Open-source or existing legacy repositories | Never injects foreign dirs; reads existing repo docs and enforces full anti-hallucination engineering discipline |
| **`demo`** | Throwaway prototypes / verification scripts | Exits at Step 0 or exempts documentation layout |

### 4. Deterministic Unified Gate (`.godkey.json` Protocol + Cross-Harness Hooks)
- Built-in zero-dependency Python 3.8+ CLI (`scripts/godkey_gate.py`, works on Windows / Linux / macOS):
  - `init`: Scaffolds `full` or `lite` documentation templates;
  - `audit`: Mechanically outputs static doc health, all 4-state change packages, and a summary of configured `qualityGates` / `scopeLimits` / `orchestration` / `guard` in `.godkey.json`;
  - `new` / `move` / `hotfix`: Creates standard packages (`--type feature|review`), transitions states, and logs single-file hotfixes;
  - `check-sync` & `archive`: Enforces report closure and three gate categories together — all must be green to `PASS`:
    1. **Report Closure & Static Truth Sync**: `archive` mechanically rejects unchecked checklists, failing verification table rows, or open P0/P1 verdicts in `03-test.md` / `04-review.md` (preventing archiving with open defects), while checking `git diff` and package `ops/` assets (`archive` / `commit` / `strict` / `hotfix` modes);
    2. **Pluggable Quality Gates (`qualityGates`)**: Declare project lint/typecheck/test/build commands in any language inside `.godkey.json` (e.g., `ruff`/`eslint`/`golangci-lint`/`checkstyle`, supporting `{python}`, `{project_root}`, and `whenChanged`) — **no CLI bypass flag and no waivers accepted**;
    3. **Scope Guardrails (`scopeLimits`)**: Enforces `hotfixMaxFiles` (default `1`), and optionally enables `maxModulesPerPackage` (recommended `5`, strong warning), `warnFiles` (recommended `20`, strong warning), and `blockFiles` (recommended `40`, hard non-waivable block; disabled by default when unconfigured for 100% backward compatibility);
  - `install-hook`, `install-harness-hooks` & `guard`: `install-hook` installs a portable Git `pre-commit` hook; `install-harness-hooks` non-destructively installs **Antigravity (`.agents/hooks.json`) and Claude Code (`.claude/settings.json`) engine-level guards (`guard`)** — supporting per-role `guard.requiredStandards` verification (naming exact missing paths in `PreToolUse` and auto-injecting into subagents), compaction recovery with anti-rush-archive stop-loss alerts, multi-workspace hook deduplication, 3-state `blockLeadSourceEdits` (`false` / `"orchestrator"` / `true`), and opt-in `guard.requireArchiveApproval` human confirmation on `archive`.

### 5. Two-Layer Progressive Disclosure + 12 Behavioral Evals
- `SKILL.md` (Judgment Layer) defines only Step 0 action-gated entry & role boundaries, gate criteria, and blocking invariants; concrete steps, templates, and decision tables live in `references/`, forcing agents to read the workflow before acting.
- `evals/` provides **12** end-to-end behavioral verification scenarios covering trigger filtering, standard full lifecycle, hotfixes, dual-lens review, external-repo fallback, cross-session resume, orchestration & single-package rhythm, authority hierarchy & anti-Goodhart design, `qualityGates`/`scopeLimits` gate enforcement, plus frozen holdout verification and engine-level hard hook guards.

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
    ├── SKILL.md                  # Judgment layer: Step 0 action-gated entry & role boundaries + pre-flight audit + modes + 6 gates + blocking invariants
    ├── references/               # development-workflow / orchestration-mode / code-review / testing-workflow / docs-and-changes
    ├── scripts/                  # godkey_gate.py + _gate_quality.py + _gate_guard.py + regression test suite
    ├── hooks/                    # Git pre-commit & Antigravity / Claude Code engine-guard examples & guide
    ├── evals/                    # 12 behavioral verification scenarios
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

# Install Antigravity / Claude Code engine-level hard guards (anti-compaction amnesia + subagent compliance)
python en/scripts/godkey_gate.py install-harness-hooks --harness all --project-root <project-path>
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
