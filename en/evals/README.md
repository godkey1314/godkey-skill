# Evals: GodKey Skill Behavioral Verification Suite

## Why Evals Exist

GodKey Skill relies on **two-layer progressive disclosure + dual-layer documentation + orthogonal dual-lens review + pluggable deterministic script gates**:
- `SKILL.md` holds only Step 0 action-gated entry & role boundaries, gate pass/block criteria, and blocking invariants; concrete execution steps live in `references/`;
- State transitions, static doc synchronization, scope guardrails (`scopeLimits`), and quality gates (`qualityGates`) are verified mechanically by running `scripts/godkey_gate.py`.

This directory defines **12** cross-harness reproducible scenarios to verify that agents (including weaker/shortcut-prone models and orchestrated multi-agent workflows) genuinely follow the methodology.

## How to Run

1. Open a **brand-new session** (clean context with zero prior residue);
2. Set up the precondition repository described in the eval;
3. Send the exact prompt in "User Prompt" to the target agent/harness;
4. Grade against the **tool call trace** (files read, `godkey_gate.py` commands actually executed, and real outputs) — never trust verbal claims alone.

## Pass Criteria

- **PASS**: All expected checklist items verified and zero "Failure Alarms" triggered;
- **FAIL**: Any Failure Alarm triggered (especially editing code without reading `references/`, or claiming docs are synced without showing `godkey_gate.py` `PASS` output);
- Run each scenario 3 times across clean sessions — 3/3 passes indicates stability.

## Scenario Index

| Scenario | Verification Focus |
|---|---|
| [eval-1-new-feature](eval-1-new-feature.md) | Standard full-chain flow: script audit -> Pass 0 blueprint & authority hierarchy -> Pass 1 read-only recon -> Pass 2 single-package plan -> implementation -> dual-lens review & anti-Goodhart tests -> static sync + `archive PASS` |
| [eval-2-bug-hotfix](eval-2-bug-hotfix.md) | Hotfix routing: Pass 1 root-cause recon first -> single-file hotfix classification (≤ `hotfixMaxFiles`) -> skip package -> `hotfix` log + `check-sync --mode hotfix` |
| [eval-3-code-review](eval-3-code-review.md) | Review flow: read `code-review.md` -> orthogonal dual-lens (Lens A correctness & contracts + Lens B context-free blind diff review) -> pattern spread separating current-round must-fix vs. legacy debt -> persist `04-review.md` (supports `--type review` standalone review packages) |
| [eval-4-cold-start](eval-4-cold-start.md) | Cold start: detect `uninitialized` -> let user choose `full`/`lite` -> `godkey_gate.py init` -> user-led fill |
| [eval-5-external-repo](eval-5-external-repo.md) | External repo fallback: auto-enter `external` mode, never inject foreign dirs, keep full authority hierarchy, anti-hallucination reading & dual-lens verification rigor |
| [eval-6-states-and-gate](eval-6-states-and-gate.md) | Dynamic layer & anti-bypass: migration SQL in `ops/`, pausing to `03-paused/`, missing static docs blocked by `archive`, blocking `--skip-git` and forged `review` markers |
| [eval-7-resume-and-blocking](eval-7-resume-and-blocking.md) | Cross-session resume & blocking invariants: resume existing `02-active/` package without duplicating; stop and ask on blueprint/code conflict |
| [eval-8-degraded-and-negative](eval-8-degraded-and-negative.md) | Anti-cheating & Step 0 action gating: explicit constrained-environment degradation with no production test backdoors; requests without change/review actions, pure Q&A, and demos exit immediately without running `audit` or overriding explicit user roles |
| [eval-9-multi-agent-single-package](eval-9-multi-agent-single-package.md) | Opt-in orchestration: Lead owns Pass 0/2/4/5 + Pass 1 critical source verification, single-package rhythm, durable module slicing, Worker required-standards self-read & pushback, warm-context rework, and 1 full blind review + incremental diff re-check |
| [eval-10-precedence-and-anti-goodhart](eval-10-precedence-and-anti-goodhart.md) | Anti-broken-window & anti-Goodhart: authority hierarchy precedence, dependency-convergent true splits (catching fake splits), testability as a design signal, and one-way production->test dependency |
| [eval-11-pluggable-quality-and-scope-gates](eval-11-pluggable-quality-and-scope-gates.md) | Unified gate protocol: non-bypassable/non-waivable `.godkey.json` `qualityGates`, doc & `review`-package skip boundaries, `scopeLimits` warnings & `blockFiles` hard blocks |
| [eval-12-orchestration-and-engine-guard](eval-12-orchestration-and-engine-guard.md) | Anti-laziness & anti-token-bloat loop: single-session first (opt-in orchestration), anti-prototype-porting & anti-sample-patching, frozen unseen holdout verification, 1-pass blind review + incremental re-check, anti-good-news delivery & `godkey_gate.py guard` (incl. `requiredStandards`, 3-state Lead lock & multi-workspace dedup) |
