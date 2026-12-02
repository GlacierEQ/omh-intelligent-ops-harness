# omh-intelligent-ops-harness — Multi-agent Ladder

## Planner → Worker → Advisor (double-helix)

The ladder is assignment by rung, not by hierarchy:

| Rung | Model class | Owns |
| --- | --- | --- |
| **Power** | Operator (human) | goal, scope, approval boundary |
| **Planner** | Frontier judge (Opus 5.5 / GPT-6.1 Sol) | slice map, shared contracts, acceptance criteria |
| **Worker** | ERNIE 5.5 Flash / DeepSeek / Gemini Flash | the code, the tests, the artifact |
| **Advisor** | Frontier judge (separate from planner) | E0 promotion, correction, block-close |

- The planner never executes.
- The worker never approves.
- The advisor never plans.

## Swarm (L5 enterprise tier)

Strong nodes may fan out via `hermes kanban swarm` — the parallel-worker → verifier →
synthesizer graph. A swarm is valid only when:

1. `--verifier` and `--synthesizer` are both present (structural).
2. Every worker card's output is verified before it reaches the synthesizer.
3. The node has machine-checkable acceptance criteria. If it does not, it gets a single
   card + a human reviewer.

The verifier is the advisor: same in-turn re-run, same E0 promotion, same block-close
authority. Swarm does not relax the epistemic ladder.

## Local gate

`ai-doctor` reports headroom. If Swap free < 50 MiB or Mem avail < 800 MiB, local
concurrency = 1. API concurrency is independent. Never colocate multiple local model
processes; fan out to endpoints, not local VRAM.

## Wait strategy

Before long-running work, pick and bind:

| Work | Preferred | If unavailable | Last resort |
| --- | --- | --- | --- |
| Command finishing inside one tool call | one foreground call | background run w/ completion notification | one bounded watcher, then adaptive backoff |
| Longer terminal command | background run w/ notification | one bounded watcher with hard deadline | adaptive backoff outside model turns |
| Delegated lane | lane's delivered final result | background run w/ notification | one bounded watcher, then adaptive backoff |
| CI/PR/deploy/file/port/log/external session | host's monitor | ONE bounded watcher w/ deadline | adaptive backoff outside model turns |

Every armed wait carries a hard deadline, a cancellation path, and a fallback. It closes
in exactly one terminal state: `completed`, `failed`, `cancelled`, `timed_out`, `lost_handle`.
