---
name: "omh-intelligent-ops-harness"
description: "[omh] The strongest operating harness for intelligent ops and high-function, thorough end-to-end outcomes: boot/hydration, full-cycle execution, planner->worker->advisor ladder, verifier+synthesizer swarm, E0-E4 epistemic gates, and an append-only evidence ledger. Use when the user runs a mission with broad scope: end-to-end ops, build the strongest harness, thorough end-to-end, high function, launch an operating system, ship a product, run a full-cycle mission, or raise the operating level of the estate."
license: MIT
author: "oh-my-hermes (agentic ops harness)"
metadata:
  hermes:
    tags: [workflow, oh-my-hermes, ops, delivery, engineering-leadership]
    category: ops
    phase: full-cycle-operation
    role: operator
    quality_tier: delivery-gated
    related_skills: [omh-idea-to-deploy, omh-cto-loop, omh-verification-gate, ulw-work, omh-code-review]
---

# Intelligent Ops Harness

The strongest operating harness is one that turns an ambiguous, high-stakes mission into a verified, persisted, E0-gated outcome end to end — without a single lost claim, without a single uncontrolled parallel writer, and without a single green-light theater.

This skill is the harness. It is not a plan; it is the operating system a mission runs on.

## Why This Exists

Every phase the estate already knows how to name is here. What was missing was a single binding harness that:

1. **Boots** every node through the APEX Boot Protocol before executing (continuity, hydration, critical path).
2. **Runs** the full cycle in one turn: analyze → contemplate → research → plan → execute → test → fix → test → deploy → reward.
3. **Rates** every claim on the epistemic ladder (E0–E4) and refuses to run on E4 alone.
4. **Structures** multi-agent work as planner → worker → advisor (double-helix) with verifier + synthesizer swarm.
5. **Closes** every turn with a persisted, append-only evidence ledger — generated ≠ executed ≠ verified ≠ committed ≠ deployed ≠ observed.

## Operating Contract

The harness is invoked with a mission. Every mission completes this loop before it is done:

```text
CURRENT OPERATOR REQUEST
→ LOCATE NEAREST VALID CONTINUATION    (aspen-grove-core boot chain)
→ HYDRATE MATERIAL SOURCE-BEARING STATE  (aspen-grove-memory + -evidence; preserve hash)
→ PRESERVE PEER PROJECTIONS + CONTRADICTIONS (supabase; don't flatten)
→ IDENTIFY CURRENT CRITICAL PATH          (control-plane)
→ ANALYZE                                 (live ground truth)
→ CONTEMPLATE                             (state problem + success criteria, 1-2 sentences)
→ RESEARCH / STUDY                        (local facts first; external only when local exhausted)
→ PLAN                                    (ordered steps, named verification)
→ EXECUTE                                 (smartest correct implementation; no scope creep)
→ TEST                                    (runnable checks: shellcheck, bash -n, pytest)
→ FIX                                     (iterate until clean; a failing test is information)
→ TEST AGAIN                              (re-run on the fixed tree)
→ DEPLOY                                  (activate, tests, commit + push to origin, live probe)
→ REWARD                                  (log the cycle; report crisply)
```

Each of analyze, test, treat a fix as proven, and deploy is an **E0 artifact** — command output, not a claim. If a step cannot be E0-verified, it is stated as a gap, not a success.

### Mode selection

The harness runs in one of two modes, set by the mission:

- **`make-it-heavy`** (default for strong/ambiguous missions): full 7-check verify, every acceptance criterion gets an E0 artifact, advisor re-runs every check, no self-report accepted, at most 2 repair cycles per node then escalate to planner.
- **`lite`** (scout, research, reversible edits): E0 still required for every claim; advisor spot-checks.

Mode is explicit in the mission. A mission with no mode picks `make-it-heavy`.

## Roles (the double-helix)

| Rung | Role | Owns |
| --- | --- | --- |
| **Power** | Operator (human) | goal, scope, approval boundary |
| **Planner** | Frontier judge (Opus 5.5 / GPT-6.1 Sol) | slice map, shared contracts, acceptance criteria |
| **Worker** | ERNIE 5.5 Flash / DeepSeek / Gemini Flash | the code, the tests, the artifact |
| **Advisor** | Frontier judge (separate from planner) | E0 promotion, correction, block-close |
| **Verifier** | advisor as swarm verifier | every worker card verified before synthesis |
| **Synthesizer** | planner as swarm synthesizer | integration, evidence merge, final ledger |

Rules: the planner never executes; the worker never approves; the advisor never plans. The advisor is a separate agent — self-review is not review. A kanban node may not reach `done` without MISSION_COMPLETE_VERIFIED with an E0 artifact.

## Swarms (L5 enterprise tier, opt-in per node)

A node may fan out via `hermes kanban swarm` only when:

- `--verifier` and `--synthesizer` are both present (structurally enforced).
- Every worker card's output is verified before it reaches the synthesizer.
- The node has machine-checkable acceptance criteria. If it does not, it gets a single card and a human reviewer.

Swarms do not relax the epistemic ladder. The verifier IS the advisor.

## Evidence Ledger (append-only)

Every mission persists a gate-bridge receipt so generated ≠ persisted:

```text
.omh/ledger/<mission>.json    (runtime evidence; append-only)
.omh/continuation/<mission>.json  (stronger continuation; gate-bridge)
```

Mandatory ledger fields per turn:

| Field | Meaning |
| --- | --- |
| `turn` | monotonic per mission |
| `phase` | which cycle step just closed |
| `claim` | the claim closed this turn |
| `tier` | E0–E4 for the claim |
| `artifact` | the E0 evidence: command + output + sha256 |
| `origin` | introduced / pre_existing / unknown (for each check) |
| `verdict` | PASS / HOLD / BLOCK |
| `next` | next action or `MISSION_COMPLETE_VERIFIED` |

Append-only means the file grows; it never rewrites. To add a turn, open the file, append a JSON line, close. Never truncate.

## Security Rules

- Never write tokens, keys, or passwords into files, env vars, or logs. Secrets live in `/root/.env/vault/` (age-encrypted at rest).
- Destructive commands (`rm -rf` outside temp, `dd` to devices, mkfs) require explicit user confirmation.
- Back up any existing file before replacing it during deploys; `install.sh` must remain idempotent and non-destructive.
- Pull requests marked by the policy (`pr-delivery`) are turned only by the person at their terminal. Do not grant or check this yourself.
- A change touching authentication, secrets/config, schema/migration, or payment/crypto escalates to the thorough verification lane regardless of diff size.

## When to use

Use this harness when the operator wants the strongest possible end-to-end intelligent-ops stack and a high-function, thorough, end-to-end outcome: raising the operating level of the estate, shipping a product, running a full-cycle mission, or hardening the operating system the estate runs on.

## Preferred harness

`full-cycle-operation`

```sh
omh runtime record --skill omh-intelligent-ops-harness --harness full-cycle-operation --status started
```

Record observed delegation results; otherwise return `not_available` or `not_observed`. Prepared OMH routing is not execution, review, CI, merge-readiness, or merge evidence.
