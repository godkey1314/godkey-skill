# Testing: {{FEATURE_NAME}}

> Holds both the pre-test plan and post-test verification report for this feature package.
> If this change genuinely requires no tests, add an auditable waiver on its own line:
> `<!-- artifact-waiver: test | concrete reason (min 12 chars) -->`

## 1. Test Plan (Testing Workflow Pass 0–1)

### In Scope
| Module / Endpoint / Function | Level (unit / integration / e2e) | Real-Chain Requirement |
|------------------------------|----------------------------------|------------------------|
| [TODO] | | |

### Out of Scope
| Item | Reason |
|------|--------|
| [TODO] | Already covered / environment constrained / N/A |

### Environment & Data Isolation
- **Environment**: [Local / staging / constrained sandbox details]
- **Isolation & cleanup**: [TODO]

### Key Test Cases
| ID | Scenario | Input / Action | Expected Result | Priority |
|----|----------|----------------|-----------------|----------|
| TC-01 | Happy path | [TODO] | [TODO] | P0 |
| TC-02 | Boundary values | [TODO] | [TODO] | P0 |
| TC-03 | Error path | [TODO] | [TODO] | P1 |

---

## 2. Test Report (Testing Workflow Pass 5)

### Execution Summary (Targeted Quick Run)
- **Command run**: `[TODO]`
- **Result**: Passed X / Total Y

### `qualityGates` Execution Results (Matched to `.godkey.json`)
| Gate | Command Executed | Result (PASS / FAIL / Not Configured) |
|---|---|---|
| [Write "None configured" if none] | | |

### Chain Verification Matrix
| Chain | Test File (Durable Module Path) | Real Dependency / Explicit Degradation Note | Status |
|---|---|---|---|
| [TODO] | | | |

### Test Hygiene & Anti-Goodhart Self-Check
- [ ] All assertions verify observable business behavior (outputs / state / side effects / error semantics) — zero coverage-padding hollow tests or mock-call-count-only assertions
- [ ] Zero test-cheating patterns (no constructor bypassing, lint/type suppression, or hand-rolled fake storage/framework engines)
- [ ] Zero test-accommodating backdoor branches in production code (no null-checks, type probes, `if TESTING`, or relaxed validation)
- [ ] All test files are placed by durable domain/module — zero process-named test files per task/batch/wave/ticket
- [ ] All own-implementation defects reproduced during testing, blind holdout, or end-to-end verification are fixed and re-verified to zero (no unfixed bugs deferred as follow-ups; any attribution to external/upstream limitations includes raw input, actual output, and local code-location evidence)

### Uncovered Items & Follow-Up
- [TODO: write "None" if fully covered]
