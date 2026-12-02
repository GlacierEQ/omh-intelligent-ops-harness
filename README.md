# OMH Intelligent Ops Harness

Run a task in a Git checkout through the installed `agent-harness`. The command executes the task, runs the project's independent artifact check, and prints the saved native receipt. The mission ID survives retries.

## Run

Use a Linux executor with Bash, Python 3.9+, and an installed `agent-harness` 0.4.2. The native harness needs Node.js 24+, Git, OpenCode 1.14.28, and a private policy with the checkout, provider, artifact, and independent check.

```sh
export OMH_HARNESS_POLICY=/absolute/private/policy.json
scripts/run-harness.sh build-report --task 'Generate the requested report and verify its contents.'
```

Pass `--policy` to select a policy for one invocation. Use `--dir` to constrain the checkout to a workspace. The execution directory always comes from the policy.

For a resume or a task with pinned evidence, pass the native `--request` JSON file. A `runId` in that file must match the mission argument. With neither `--task` nor `--request`, the command reads `.scratch/<mission>/request.json` in the workspace.

`--mode make-it-heavy` selects the build profile and `--mode lite` selects the review profile. The requested mode must match the private policy. Without a mode flag the command uses the policy's profile. `--dry-run` prints the command and workspace without starting the native executor.

On a failed independent check, resolve the check failure and run the same mission with the same request. The native harness reconciles the existing operation and verifies its effect. The shell command exits nonzero for a failed run. [Receipt fields](references/evidence-ledger.md)

## Self-test

```sh
OMH_AGENT_HARNESS=/path/to/agent-harness OMH_TEST_OPENCODE=/path/to/opencode bash tests/self-test.sh
```

The test writes a real file through OpenCode in a disposable checkout, forces a failing independent check, then retries and verifies the existing file. It asserts that the retry and accepted replay cause zero additional provider requests. The test uses a local deterministic provider.
