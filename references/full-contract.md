# omh-intelligent-ops-harness — Full Contract

This is the deep contract behind the `omh-intelligent-ops-harness` skill. The skill
(SKILL.md) is the operating surface; this file is the binding specification every
worker, advisor, and synthesizer reads before acting.

## 1. Ontology spine

The estate's truth is carried by `aspen-grove-core` (knowledge_semantic_evidence_ontology_spine).
No worker may redefine reality on its own turn. Before acting, a node:

1. Runs `continuity boot` (boot chain: `.glaciereq/continuation.json`).
2. Runs `opmemory recall` (operator knowledge store; corrections stick).
3. Confirms against live/source-bearing state — not against what prose or memory says.

The contract: `BOOT CONTEXT ≠ CURRENT REALITY`. A node that acts on stale boot context
is acting on a lie, and the action is void.

## 2. Phases (full cycle, one turn)

Each phase has an input contract (what it must have) and an output contract
(what it must produce). No phase is optional for a mission that modifies state.

| Phase | Input | Output (E0 artifact) |
| --- | --- | --- |
| **Analyze** | operator request | live ground-truth probe: `env-audit`, version reads, file reads |
| **Contemplate** | analysis | problem + success criteria, one or two sentences |
| **Research** | contemplate | local facts enumerated; external docs only when local exhausted |
| **Plan** | research | ordered step list with named verification commands |
| **Execute** | plan | code / artifact, under worktree-isolation for parallel nodes |
| **Test** | executed | command output proving the checks pass |
| **Fix** | failing test | the minimal fix; failing = information, not noise |
| **Test again** | fixed | re-run passes on the same command |
| **Deploy** | tests pass | activated, `verify` / `ws-verify` green, committed + pushed, live probe |
| **Reward** | deploy verified | cycle logged to `~/.local/share/cycles/cycles.log` |

## 3. Gate matrix

Every acceptance criterion maps to exactly one gate and one command.

| Gate | Command | Evidence required |
| --- | --- | --- |
| Syntax | `shellcheck`, `bash -n` | exit 0 |
| Lint | project linter | exit 0 |
| Type | `mypy --strict` (as applicable) | exit 0 |
| Unit | `pytest` | exit 0 |
| Integration | project-specific | exit 0 |
| Build | `ws-verify` | `HASHES: OK`, `ZIP: OK`, `SEAL: OK` |
| Security | `ws-preflight` + secrets scan | no secrets in diff |
| Docs | per-updated docs | rendered or `make -C docs` green |
| Live | post-deploy probe | observed command output |

## 4. Behavioral contract (red-green)

For behavioral increments: PIN → RED → GREEN → SURFACE → CLEAN. No implementation line
before a failing test exists. Tests alone never prove completion.

## 5. Verification rules

1. Every executed turn ends with evidence: command output proving it works.
2. If a step cannot be verified, say so explicitly instead of claiming success.
3. Generated paths come from a declared map; where none, report `map_not_declared`.
4. A fix test must have a regression witness: observed red pre-fix on the pre-fix tree,
   green post-fix. A collection/import error is not a witness.
5. Keep build, lint, tests, security, generated docs, review, CI, merge-readiness
   separate claims. Do not collapse them.
6. End with a `Not checked` list — one reason per entry. `Not checked: none` only when
   coverage was complete.

## 6. Change scope

- `scripts/run-harness.sh` — the end-to-end runner (this file's spec).
- `tests/self-test.sh` — the harness's self-verification harness.
- `references/*` — binding docs that workers read before acting.
