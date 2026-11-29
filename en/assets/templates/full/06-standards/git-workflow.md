# Git Workflow

> Static truth snapshot: defines this project's branching conventions, commit message format, and safety rules.

## 1. Branches & Releases

- `main` / `master`: stable trunk kept releasable; tag releases with annotated tags (e.g., `v1.0.0`).
- `dev/<topic>` or `feat/<feature>`: feature or major refactor branches.
- `fix/<issue>` / `hotfix/<issue>`: bug-fix branches.

## 2. Commit Message Format

```text
<type>(<scope>): <subject>

<optional body explaining motivation and key changes>
```

| Type | Meaning |
|------|---------|
| `feat` | New feature |
| `fix` | Bug fix |
| `docs` | Documentation updates (static blueprints, change packages, templates) |
| `refactor` | Code refactor without external behavior change |
| `test` | Test additions or updates |
| `perf` | Performance improvement |
| `chore` | Build, dependency, script, or tooling maintenance |

## 3. Security, Multi-Agent Collaboration & Pre-Commit Red Lines

- Never commit `.env`, private keys, tokens, or credentials (commit `.env.example` only);
- Never run `git push --force` or `git reset --hard` against shared trunk branches;
- Never commit stray debug prints (`print`/`console.log`) or large commented-out code blocks;
- **Multi-agent workspace red lines**: Never overwrite uncommitted workspace changes, and never auto-run `commit`/`push` without explicit user authorization; slice parallel work by durable domain/module boundaries, serialize and merge whenever two streams must touch the same existing file, and never leave behind temporary process-named files named after batches, waves, or tickets;
- **Unified gate verification**: When `godkey_gate.py install-hook` is enabled (or when running `check-sync` / `archive` manually), commits and archives uniformly verify static doc sync, `qualityGates`, and `scopeLimits` per `.godkey.json` (`qualityGates` and `scopeLimits` blocking thresholds cannot be waived).
