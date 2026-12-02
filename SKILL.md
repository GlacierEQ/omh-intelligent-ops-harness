---
name: "omh-intelligent-ops-harness"
description: "Run and verify a mission through the installed native agent harness. Use for tasks that need real work in an existing Git checkout, an independent artifact check, and recovery after a failed or interrupted run."
license: MIT
author: "oh-my-hermes (agentic ops harness)"
metadata:
  hermes:
    tags: [workflow, oh-my-hermes, ops, delivery]
    category: ops
    phase: full-cycle-operation
    role: operator
---

# Intelligent Ops Harness

Use the current operator task and the existing private policy for its checkout.

```sh
scripts/run-harness.sh <mission-id> --policy <existing-private-policy> --task '<operator task>'
```

The native harness reads current direction and relevant saved outcomes, invokes Sequential Thinking, carries out the task, independently verifies the artifact, and writes back the observed result. The shell command prints that verified receipt on success and returns nonzero for an unfinished run.

Keep the mission ID and request stable when recovering the same operation. For a new task in the same session, use a new mission ID with `--resume <previous-mission-id> --task '<operator task>'`. Use `--request` for explicit native session IDs or pinned evidence.

[Setup and self-test](README.md)

[Receipt fields](references/evidence-ledger.md)
