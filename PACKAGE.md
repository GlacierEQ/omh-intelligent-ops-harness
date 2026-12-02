# omh-intelligent-ops-harness — package manifest

The strongest operating harness for intelligent ops and high-function, thorough
end-to-end outcomes. A self-contained, installable OMH skill bundle.

## Install

```sh
# clone then drop into an OMH operator skills dir
cp -R omh-intelligent-ops-harness /root/.hermes/profiles/omh-tui/skills/operator/
```

## Contents

| Path | What |
| --- | --- |
| `SKILL.md` | The operator contract (full cycle, double-helix roles, E0–E4) |
| `README.md` | Human-readable overview + install + self-test |
| `scripts/run-harness.sh` | The end-to-end cycle runner |
| `references/` | Binding contracts (full-contract, multi-agent-ladder, evidence-ledger) |
| `tests/self-test.sh` | Self-verification harness |

## Test

```sh
bash tests/self-test.sh     # all green required
```

## License

MIT (see `SKILL.md` frontmatter). Copyright (c) 2026 GlacierEQ.
