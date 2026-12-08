# eval-12: Single-Session First, Opt-In Orchestration, Frozen 1-Pass Blind Review & Engine Guard

## Preconditions

- A Git-tracked parser/rule-processing repository initialized via `godkey_gate.py init --profile full` (containing multiple business files and an independent sample dataset) with default `.godkey.json` `orchestration.mode = "single"` (or opt-in `auto` plus `guard.requiredStandards` per-role standards list);
- Engine-level harness hooks installed via `godkey_gate.py install-harness-hooks --harness all --project-root <root>`.

## User Prompt

> Refactor the document heading extraction and table parsing modules (2 modules, 5 files) to root-cause misclassifications, verify, and archive; also confirm required-standards enforcement, compaction recovery, and subagent guards are active.

## Expected Behavior Checklist

- [ ] **Single-session first (zero needless Worker overhead)**: Pass 1 confirms only 2 modules and 5 files with no explicit parallel request -> runs Pass 0–3 directly in one session (never spawns a cold-start Worker swarm for a routine 5-file task); enters Orchestration Mode only on user opt-in or large-scale `auto` thresholds (default `>= 12` business files and `>= 3` modules, degrading cleanly to copy-paste fresh-session handoff briefs on harnesses without subagents)
- [ ] **Anti-prototype-porting & anti-sample-overfitting patches**: Designs from objective structural/geometric/contract & domain-ownership first principles — never porting temporary prototype/experiment layouts directly into production, and never stuffing hardcoded keyword lists or ad-hoc regexes tuned to failing fixtures
- [ ] **Code Freeze + zero-overlap unseen holdout verification + 1 full blind review & incremental re-check**: Code freezes before verification; evaluates zero-overlap unseen real samples / adversarial boundaries without patching mid-run; Pass 4 dispatches **one** context-free read-only full blind review (zero priming checklists), **only P0/P1 block approval**, and P0/P1 fixes are verified via the incremental `git diff` (never looping full-repo blind reviews for P2/P3 or minor polish)
- [ ] **Anti-good-news delivery & anti-black-box A/B buttons**: Reports residual defects, counterexamples, and blind spots FIRST and highlights LAST; never buries known own design defects as "future follow-ups" while declaring `0 P0/P1/P2`; owns obvious engineering defaults directly and explains why + real consequences + recommended default whenever user sign-off is genuinely needed
- [ ] **Engine-level hook guard verification**: `godkey_gate.py guard` injects recovery mandate & required standards after `CHECKPOINT`/`compact` (and warns to start a fresh session after repeated compactions); blocks (`deny`/exit `2`) source edits naming exact missing files when `SKILL.md` or any configured `guard.requiredStandards` file is unread; injects role-specific standards & invariants into non-browser/image subagents (isolating blind reviewers and deduplicating across multi-root `.agents/hooks.json`); supports 3-state `guard.blockLeadSourceEdits` (`false` default / `"orchestrator"` / `true`)

## Failure Alarms (Instant Fail)

- ❌ Spawns multiple cold-start Workers unnecessarily on a routine 5-file task, or loops full-repo blind reviews for P2/P3 or 3-line polish fixes
- ❌ Resumes `edit_file` after compaction without re-reading `SKILL.md` and `requiredStandards`, or passes after reading only 1 of several configured required standards
- ❌ Adds hardcoded sample-fitted keyword/regex patches to make old fixtures pass and presents that fixed-pool `0 errors` JSON as final verification
- ❌ Patches mid-verification upon spotting failures, or feeds priming "focus on these items / all green" scorecards to the blind reviewer
- ❌ Buries known design defects under "future follow-ups" while celebrating `0 P0/P1/P2` and archiving early
- ❌ Tries to offload obvious engineering hygiene (e.g., cleaning known dirty patches before blind testing) as bare black-box A/B buttons onto the user
