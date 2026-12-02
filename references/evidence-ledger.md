# Mission receipts

The native policy's `stateDirectory` holds the submitted requests, native observations, acceptance records, and continuity journal. `scripts/run-harness.sh` prints the native result as JSON.

A successful artifact receipt contains the mission `runId`, a verified `status`, `artifactSha256`, `independentCheckId`, and `independentCheckExit` of zero. The result is saved as `accepted-<mission>.json`. The `turns/` records preserve current direction, relevant history, the Sequential Thinking response, and the observed outcome of each attempt.

OMH reads the saved acceptance back, verifies its checksum, policy and check identity, and matches the current artifact digest before printing success. It verifies the previous acceptance's checksum before opening a follow-up with its `sessionId` and `projectId`.

A failed or interrupted command returns an `unverified` status and a stage. Reuse the same mission ID and request to reconcile that operation from its existing native state before another submission.
