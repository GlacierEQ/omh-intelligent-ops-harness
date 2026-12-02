# omh-intelligent-ops-harness

The strongest operating harness for intelligent ops and high-function, thorough
end-to-end outcomes. It is the operating system a mission runs on: boots every
node through the APEX Boot Protocol, runs the full cycle in one turn, rates every
claim on the epistemic ladder (E0–E4), structures multi-agent work as
planner → worker → advisor, and persists an append-only gate-bridge ledger so
generated ≠ executed ≠ verified ≠ committed ≠ deployed ≠ observed.

## Layout

```
omh-intelligent-ops-harness/
├── SKILL.md                      (master harness — the operator contract)
├── scripts/run-harness.sh        (end-to-end cycle runner)
└── tests/self-test.sh            (harness self-verification)
```

## Running the harness

```sh
# dry-run: print the plan, exit 0 (no work performed)
bin/run-harness.sh omh-mymission --dry-run --dir /root/workspace

# full run: boots, analyzes, plans, executes, tests, fixes, verifies, deploys, rewards
bin/run-harness.sh omh-mymission --mode make-it-heavy --dir /root/workspace
```

### Modes

- **`make-it-heavy`** (default): full 7-check verify, every acceptance criterion gets an E0 artifact, advisor re-runs every check, at most 2 repair cycles per node then escalate to planner.
- **`lite`**: scout/research/reversible edits; E0 still required for every claim.

## Verification

| Gate | Command | Timeout |
| --- | --- | --- |
| shellcheck | `shellcheck scripts` | 60s |
| unit tests | `pytest -q -p no:cacheprovider` | 120s |
| build chain | `ws-verify` | 120s |
| verify (post) | `ws-verify` | 60s |
| fix loop | shellcheck + pytest + ws-verify | 60s each |

The gate-bridge ledger is append-only JSONL. Every turn records: turn, phase,
claim, tier (E0–E4), verdict, cmd, sha256.

## Self-test

```sh
bash tests/self-test.sh
```

All checks must be green: bundle complete, runner executable, dry-run exits 0,
gate-bridge ledger created, bootstrap commands present, bogus mode rejected,
epistemic ladder present.
