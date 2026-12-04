# OMH Intelligent Ops Harness

Run a task in a Git checkout through the installed `agent-harness`. The command executes the task, runs the project's independent artifact check, and prints the saved native receipt. The mission ID survives retries.

## Run

Use a Linux executor with Bash, Python 3.9+, and an installed `agent-harness` 0.4.2. The native harness needs Node.js 24+, Git, OpenCode 1.14.28, and a private policy with the checkout, provider, artifact, and independent check.

```sh
export OMH_HARNESS_POLICY=/absolute/private/policy.json
scripts/run-harness.sh build-report --task 'Generate the requested report and verify its contents.'
scripts/run-harness.sh revise-report --resume build-report --task 'Update the report using the current direction.'
```

Pass `--policy` to select a policy for one invocation. Use `--dir` to constrain the checkout to a workspace. The execution directory always comes from the policy.

Use `--resume` with a completed mission ID to open its native session for a new task. Give the follow-up its own mission ID. The native harness reads current direction and the saved history for the follow-up.

For explicit session IDs or pinned evidence, pass the native `--request` JSON file. Its `runId` must match the mission argument. With neither `--task` nor `--request`, the command reads `.scratch/<mission>/request.json` in the workspace.

`--mode make-it-heavy` selects the build profile and `--mode lite` selects the review profile. The requested mode must match the private policy. Without a mode flag the command uses the policy's profile. `--dry-run` prints the command and workspace without starting the native executor.

On a failed independent check, resolve the check failure and run the same mission with the same request. The native harness reconciles the existing operation and verifies its effect. The shell command exits nonzero for a failed run. [Receipt fields](references/evidence-ledger.md)

Before returning success, the command matches the native response to the saved acceptance and checks the current artifact against its recorded digest.

## Self-test

```sh
OMH_AGENT_HARNESS=/path/to/agent-harness OMH_TEST_OPENCODE=/path/to/opencode bash tests/self-test.sh
```

The test runs OpenCode with a local deterministic provider in a disposable checkout. It reads a 48-entry ledger, writes and independently verifies JSON and Markdown reports, and updates both reports in the same native session after a change in direction. It covers a failed independent check, a retry and replay with zero additional provider requests, and rejection of an artifact that changes after native verification.

## Real-code & foundation gate

Run the fail-closed AST and repository foundation gate against any checkout (rejects stub bodies, `eval`/`exec`, bare `except:`, placeholder markers, broken symlinks, complexity > 15, missing `.env` ignore, or missing CI/lockfile/tests):

```sh
scripts/verify-real-code.sh /path/to/repo --check-foundation --json
```
