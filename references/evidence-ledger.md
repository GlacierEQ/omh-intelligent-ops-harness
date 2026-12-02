# omh-intelligent-ops-harness — Evidence & Epistemic Ledger

## Epistemic ladder (E0–E4)

Every claim carries a tier, stated, not implied. Nothing runs on E4 alone.

| Tier | Meaning | Evidence required |
| --- | --- | --- |
| **E0** | Executed & observed | command output, test run, hash, live probe — in this session |
| **E1** | Reproduced | same result twice, or independent second source |
| **E2** | Documented | primary source read (official docs, model card, license text) |
| **E3** | Reported | secondary source, named, with date |
| **E4** | Vendor claim / unverified | marketing, benchmark image, "200 tok/s", demo reel |

Rules:

- State the tier at the claim: "E0: `ws-verify` passed (HASHES: OK)."
- Never launder E4 into E0.
- Unknown = E4, not a guess.

## Gate-bridge receipt (append-only)

Generated ≠ persisted. Every mission appends to the gate-bridge log. Fields per turn:

| Field | Meaning |
| --- | --- |
| `turn` | monotonic per mission |
| `phase` | which cycle step closed |
| `claim` | the claim closed |
| `tier` | E0–E4 |
| `artifact` | command + output + sha256 |
| `origin` | introduced / pre_existing / unknown (per check) |
| `verdict` | PASS / HOLD / BLOCK |
| `next` | next action or `MISSION_COMPLETE_VERIFIED` |

## Hard invariants

```text
BOOT CONTEXT ≠ CURRENT REALITY
SUMMARY ≠ AUTHORITY
MEMORY ≠ CURRENT SOURCE REALITY
CACHE MISS ≠ ABSENCE
CONNECTOR VISIBLE ≠ AUTHENTICATED ≠ HEALTHY
GENERATED ≠ EXECUTED ≠ VERIFIED ≠ COMMITTED ≠ DEPLOYED ≠ OBSERVED
TEST PASSED ≠ SYSTEM WORKS
```

## Verification matrix per claim

For each claim, the smallest check that proves it. Every check gets an origin on
failure: `introduced` (passed at merge-base, failure is in the added/changed lines),
`pre_existing` (fails the same way at the merge-base in a clean detached worktree),
`unknown` (no merge-base run observed). A head rate near merge-base rate is pre_existing;
higher head rate is introduced, with both rates as proof.

## Not checked list

Every claim ends with a `Not checked` list: every file, path, behavior, or environment
in scope not examined or not run, one line each. `Not checked: none` only when complete.
