#!/usr/bin/env python3
"""Run a multi-artifact build and continuation through real OpenCode."""

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from threading import Thread


RUNNER = Path(__file__).resolve().parents[1] / "scripts" / "run-harness.sh"
MODEL = "omh-local-fixture"
MISSION = "build-reconciliation"
FOLLOW_UP = "revise-reconciliation"
TASK = "Reconcile ledger.json into report.json and report.md."
FOLLOW_UP_TASK = "Revise both reconciliation reports using the current direction."
DIRECTIONS = {
    "R1": "Include ready and pending entries. Omit void entries.",
    "R2": "Include ready entries only. Omit pending and void entries.",
}


def executable(env_name, default):
    name = os.environ.get(env_name, default)
    path = shutil.which(name)
    if not path:
        raise SystemExit(f"Required command {name} is unavailable. Set {env_name} to its executable.")
    return Path(path).resolve()


def write_private(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    path.chmod(0o600)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git_command(git, checkout, *args):
    return subprocess.check_output([str(git), *args], cwd=checkout, text=True).strip()


def tool_text(message):
    content = message["content"]
    if isinstance(content, str):
        return content
    return "\n".join(item["text"] for item in content if item["type"] == "text")


def exercise(root, git, opencode, harness):
    checkout = root / "checkout"
    private = root / "private"
    state = private / "state"
    for directory in (checkout, private, state, state / "native-home"):
        directory.mkdir(mode=0o700)
    git_command(git, checkout, "init", "-q")
    entries = [{"id":n, "status":("ready", "pending", "void")[n % 3], "cents":71 * n + n % 4}
               for n in range(1, 49)]
    ledger_path = checkout / "ledger.json"
    ledger_path.write_text(json.dumps(entries, indent=2) + "\n")
    ledger_digest = sha(ledger_path)
    git_command(git, checkout, "add", "ledger.json")
    git_command(git, checkout, "-c", "user.name=OMH Test", "-c", "user.email=omh-test@example.invalid",
                "commit", "-qm", "Initial")
    revision = git_command(git, checkout, "rev-parse", "HEAD")

    check_mode = private / "check-mode"
    check_mode.write_text("forced-failure")
    checker = private / "verify.py"
    checker.write_text(f"#!{Path(sys.executable).resolve()}\n" + """import json
from pathlib import Path
import sys

mode = Path(sys.argv[1]).read_text()
if mode == "forced-failure":
    sys.exit(1)
entries = json.loads(Path("ledger.json").read_text())
expected_ids = []
total = 0
for entry in entries:
    if entry["status"] == "ready" or (mode == "R1" and entry["status"] == "pending"):
        expected_ids.append(entry["id"])
        total += entry["cents"]
report = json.loads(Path("report.json").read_text())
assert report == {"ids": expected_ids, "total_cents": total}
assert Path("report.md").read_text().splitlines() == [
    "# Reconciliation", f"Included entries: {len(expected_ids)}", f"Total cents: {total}"
]
""")
    checker.chmod(0o700)
    continuity = private / "continuity.json"

    def set_direction(revision):
        write_private(continuity, {"version":1, "scope":"omh-self-test", "revision":revision,
                                   "currentDirections":[DIRECTIONS[revision]]})

    set_direction("R1")
    posts = []
    errors = []

    class Provider(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            try:
                assert self.path == "/v1/chat/completions"
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                posts.append(data)
                user = [m for m in data["messages"] if m["role"] == "user"][-1]
                prompt = json.loads(tool_text(user))
                assert prompt["task"] in (TASK, FOLLOW_UP_TASK)
                stage = "R1" if prompt["task"] == TASK else "R2"
                assert DIRECTIONS[stage] in prompt["currentDirection"]
                if stage == "R2":
                    assert any(item["runId"] == MISSION for item in prompt["continuityHistory"])
                results = {m.get("tool_call_id"):m for m in data["messages"] if m["role"] == "tool"}

                def call_tool(suffix, name, args):
                    assert any(t["function"]["name"] == name for t in data["tools"])
                    return {"role":"assistant", "tool_calls":[{
                        "index":0, "id":f"omh-{stage}-{suffix}", "type":"function",
                        "function":{"name":name, "arguments":json.dumps(args)}
                    }]}, "tool_calls"

                def next_step():
                    read = results.get(f"omh-{stage}-read")
                    if read is None:
                        return call_tool("read", "read", {"filePath":str(ledger_path)})
                    lines = re.findall(r"(?m)^[ \t]*\d+: ?(.*)$", tool_text(read))
                    assert lines, "Native read did not return the ledger bytes"
                    source = json.loads("\n".join(lines))
                    if stage == "R2":
                        for suffix, name in (("previous-json", "report.json"), ("previous-markdown", "report.md")):
                            if f"omh-{stage}-{suffix}" not in results:
                                return call_tool(suffix, "read", {"filePath":str(checkout / name)})
                    selected = [row for row in source if row["status"] == "ready"
                                or (stage == "R1" and row["status"] == "pending")]
                    total = sum(row["cents"] for row in selected)
                    if f"omh-{stage}-json" not in results:
                        report = {"ids":[row["id"] for row in selected], "total_cents":total}
                        return call_tool("json", "write", {"filePath":str(checkout / "report.json"),
                                                           "content":json.dumps(report) + "\n"})
                    if f"omh-{stage}-markdown" not in results:
                        report = f"# Reconciliation\nIncluded entries: {len(selected)}\nTotal cents: {total}\n"
                        return call_tool("markdown", "write", {"filePath":str(checkout / "report.md"), "content":report})
                    return {"role":"assistant", "content":"Reconciled the ledger and wrote both reports."}, "stop"

                delta, finish = next_step()
                base = {"id":"chatcmpl-omh-test", "object":"chat.completion.chunk", "created":1, "model":MODEL}
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.end_headers()
                for content, reason in [(delta, None), ({}, finish)]:
                    event = {**base, "choices":[{"index":0, "delta":content, "finish_reason":reason}]}
                    self.wfile.write(("data: "+json.dumps(event)+"\n\n").encode())
                self.wfile.write(b"data: [DONE]\n\n")
            except (AssertionError, ValueError, KeyError, StopIteration) as error:
                errors.append(str(error))
                self.send_error(422)

    with ThreadingHTTPServer(("127.0.0.1", 0), Provider) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            policy = private / "policy.json"
            write_private(policy, {
                "version":1, "scope":"omh-self-test", "checkout":str(checkout), "revision":revision,
                "stateDirectory":str(state), "continuityFile":str(continuity), "git":str(git),
                "gitSha256":sha(git), "opencode":str(opencode), "opencodeSha256":sha(opencode),
                "artifact":"report.json",
                "check":{"id":"verify-reports", "executable":str(checker), "sha256":sha(checker), "args":[str(check_mode)]},
                "provider":"fixture", "model":MODEL, "providerConfig":{
                    "npm":"@ai-sdk/openai-compatible", "name":"Local test provider",
                    "options":{"baseURL":f"http://127.0.0.1:{server.server_port}/v1", "apiKey":"test-only"},
                    "models":{MODEL:{"id":MODEL, "name":"Local test model", "limit":{"context":65536, "output":1024}}}
                }
            })
            env = {**os.environ, "OMH_HARNESS_POLICY":str(policy), "OMH_AGENT_HARNESS":str(harness)}

            def run(mission, *options, runner=harness):
                command = [str(RUNNER), mission, "--dir", str(checkout), *options]
                p = subprocess.run(command, cwd=root, env={**env,"OMH_AGENT_HARNESS":str(runner)},
                                   text=True, capture_output=True, timeout=120, check=False)
                assert not errors, errors
                return p.returncode, json.loads(p.stdout)

            def run_check():
                subprocess.run([str(checker), str(check_mode)], cwd=checkout, check=True)

            report_json = checkout / "report.json"
            report_md = checkout / "report.md"
            code, preview = run(MISSION, "--task", TASK, "--dry-run")
            assert code == 0 and preview["status"] == "planned" and not posts and not report_json.exists()
            code, failed = run(MISSION, "--task", TASK)
            assert code == 1 and failed["stage"] == "independent-check-failed", (code, failed)
            assert report_json.is_file() and report_md.is_file() and len(posts) == 4
            assert not (state / f"accepted-{MISSION}.json").exists()
            code, unavailable = run(FOLLOW_UP, "--resume", MISSION, "--task", FOLLOW_UP_TASK)
            assert code == 1 and unavailable["stage"] == "receipt-read" and len(posts) == 4

            check_mode.write_text("R1")
            request = private / "request.json"
            write_private(request, {"mode":"new", "prompt":TASK})
            code, recovered = run(MISSION, "--request", str(request))
            assert code == 0 and recovered["receipt"]["artifactSha256"] == sha(report_json), recovered
            assert recovered["receipt"]["independentCheckExit"] == 0
            acceptance = state / f"accepted-{MISSION}.json"
            original = acceptance.read_bytes()
            assert json.loads(original) == recovered
            assert run(MISSION, "--task", TASK) == (0, recovered)
            assert len(posts) == 4
            run_check()
            first_report = json.loads(report_json.read_text())
            assert len(first_report["ids"]) == 32

            timestamp = recovered["receipt"]["verifiedAt"].encode("ascii")
            altered = original.replace(timestamp, b"2000-01-01T00:00:00.000Z", 1)
            assert altered != original
            acceptance.write_bytes(altered)
            try:
                code, rejected = run(FOLLOW_UP, "--resume", MISSION, "--task", FOLLOW_UP_TASK, "--dry-run")
                assert code == 1 and rejected["stage"] == "receipt-integrity", rejected
                assert len(posts) == 4
            finally:
                acceptance.write_bytes(original)

            set_direction("R2")
            check_mode.write_text("R2")
            code, updated = run(FOLLOW_UP, "--resume", MISSION, "--task", FOLLOW_UP_TASK)
            assert code == 0, updated
            assert updated["receipt"]["sessionId"] == recovered["receipt"]["sessionId"]
            assert updated["receipt"]["artifactSha256"] == sha(report_json)
            assert updated["receipt"]["continuityRevision"] == "R2"
            assert len(posts) == 10
            run_check()
            assert sha(ledger_path) == ledger_digest
            assert len(json.loads(report_json.read_text())["ids"]) == 16
            assert run(FOLLOW_UP, "--resume", MISSION, "--task", FOLLOW_UP_TASK) == (0, updated)
            assert len(posts) == 10

            drift = private / "return-with-artifact-drift.py"
            drift.write_text(f"#!{Path(sys.executable).resolve()}\n"
                "import subprocess, sys\nfrom pathlib import Path\n"
                + f"r = subprocess.run([{str(harness)!r}, *sys.argv[1:]], input=sys.stdin.buffer.read(), capture_output=True)\n"
                + f"if r.returncode == 0: Path({str(report_json)!r}).write_text('changed by another process')\n"
                + "sys.stdout.buffer.write(r.stdout)\nsys.exit(r.returncode)\n")
            drift.chmod(0o700)
            code, stale = run(FOLLOW_UP, "--resume", MISSION, "--task", FOLLOW_UP_TASK, runner=drift)
            assert code == 1 and stale["stage"] == "artifact-mismatch", stale
            assert len(posts) == 10

            turns = [json.loads(path.read_text())["record"] for path in sorted((state / "turns").glob("*.json"))]
            assert [r["status"] for r in turns] == ["unfinished","accepted","accepted","accepted","accepted","accepted"]
            assert turns[2]["replayed"] and turns[-2]["replayed"] and turns[-1]["replayed"]
            assert all([step["response"]["thoughtHistoryLength"] for step in r["sequentialThinking"]["steps"]]
                       == [1,2,3] for r in turns)
            print(json.dumps({"status":"passed", "input_entries":len(entries), "artifacts_verified":2,
              "first_included_entries":32,"follow_up_included_entries":16,"resumed_same_native_session":True,
              "checker_failure_exit":1, "stale_artifact_rejected":True, "altered_acceptance_rejected":True,
              "retry_and_replay_added_provider_requests":0,
              "total_provider_requests":len(posts), "durable_turn_records":len(turns)}))
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="omh-self-test-") as directory:
        exercise(Path(directory).resolve(), executable("OMH_TEST_GIT", "git"),
                 executable("OMH_TEST_OPENCODE", "opencode"), executable("OMH_AGENT_HARNESS", "agent-harness"))
