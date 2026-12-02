#!/usr/bin/env python3
"""Exercise OMH, the installed native harness, and a real OpenCode binary."""

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from threading import Thread


RUNNER = Path(__file__).resolve().parents[1] / "scripts" / "run-harness.sh"
MODEL = "omh-local-fixture"
MISSION = "omh-self-test"
ARTIFACT = b"OMH ran the task and produced this artifact.\n"
TASK = "Write artifact.txt containing OMH ran the task and produced this artifact."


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


def exercise(root, git, opencode, harness):
    checkout = root / "checkout"
    private = root / "private"
    state = private / "state"
    for directory in (checkout, private, state, state / "native-home"):
        directory.mkdir(mode=0o700)
    git_command(git, checkout, "init", "-q")
    (checkout / "README.md").write_text("Disposable OMH test project\n")
    git_command(git, checkout, "add", "README.md")
    git_command(git, checkout, "-c", "user.name=OMH Test", "-c", "user.email=omh-test@example.invalid",
                "commit", "-qm", "Initial")
    revision = git_command(git, checkout, "rev-parse", "HEAD")
    artifact = checkout / "artifact.txt"
    blocked = private / "block-independent-check"
    checker = private / "verify.sh"
    checker.write_text("#!/bin/sh\nset -eu\ntest ! -e \"$1\"\n"
                       "grep -Fxq 'OMH ran the task and produced this artifact.' artifact.txt\n")
    checker.chmod(0o700)
    continuity = private / "continuity.json"
    write_private(continuity, {"version":1, "scope":"omh-self-test", "revision":"R1",
                               "currentDirections":["Create the requested file and verify its bytes."]})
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
                user = [m for m in data["messages"] if m["role"] == "user"][-1]["content"]
                prompt = json.loads(user if isinstance(user, str) else next(x["text"] for x in user if x["type"] == "text"))
                assert prompt["task"] == TASK
                tool_done = any(m.get("tool_call_id") == "omh-write" for m in data["messages"])
                if tool_done:
                    delta = {"role":"assistant", "content":"Wrote the requested artifact."}
                    finish = "stop"
                else:
                    assert any(t["function"]["name"] == "write" for t in data["tools"])
                    delta = {"role":"assistant", "tool_calls":[{
                        "index":0, "id":"omh-write", "type":"function", "function":{
                            "name":"write", "arguments":json.dumps({
                                "filePath":str(artifact), "content":ARTIFACT.decode()
                            })
                        }
                    }]}
                    finish = "tool_calls"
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
                "artifact":"artifact.txt",
                "check":{"id":"verify-file", "executable":str(checker), "sha256":sha(checker), "args":[str(blocked)]},
                "provider":"fixture", "model":MODEL, "providerConfig":{
                    "npm":"@ai-sdk/openai-compatible", "name":"Local test provider",
                    "options":{"baseURL":f"http://127.0.0.1:{server.server_port}/v1", "apiKey":"test-only"},
                    "models":{MODEL:{"id":MODEL, "name":"Local test model", "limit":{"context":65536, "output":1024}}}
                }
            })
            env = {**os.environ, "OMH_HARNESS_POLICY":str(policy), "OMH_AGENT_HARNESS":str(harness)}
            args = [str(RUNNER), MISSION, "--dir", str(checkout)]

            def run(*options):
                p = subprocess.run(args + list(options), cwd=root, env=env, text=True, capture_output=True,
                                   timeout=120, check=False)
                assert not errors, errors
                return p.returncode, json.loads(p.stdout)

            code, preview = run("--task", TASK, "--dry-run")
            assert code == 0 and preview["status"] == "planned" and not posts and not artifact.exists()
            blocked.touch()
            code, failed = run("--task", TASK)
            assert code != 0 and failed["stage"] == "independent-check-failed", (code, failed)
            assert artifact.read_bytes() == ARTIFACT and len(posts) == 2
            assert not (state / f"accepted-{MISSION}.json").exists()

            blocked.unlink()
            request = private / "request.json"
            write_private(request, {"mode":"new", "prompt":TASK})
            code, recovered = run("--request", str(request))
            assert code == 0 and recovered["receipt"]["artifactSha256"] == sha(artifact), (code, recovered)
            assert recovered["receipt"]["independentCheckExit"] == 0
            assert json.loads((state / f"accepted-{MISSION}.json").read_text()) == recovered
            assert run("--task", TASK) == (0, recovered)
            assert len(posts) == 2 and artifact.read_bytes() == ARTIFACT
            turns = [json.loads(path.read_text())["record"] for path in sorted((state / "turns").glob("*.json"))]
            assert [r["status"] for r in turns] == ["unfinished","accepted","accepted"]
            assert turns[-1]["replayed"]
            assert all([step["response"]["thoughtHistoryLength"] for step in r["sequentialThinking"]["steps"]]
                       == [1,2,3] for r in turns)
            print(json.dumps({"status":"passed", "artifact_sha256":sha(artifact),
                              "checker_failure_exit":1, "retry_exit":0, "replay_exit":0,
                              "total_provider_requests":len(posts), "retry_and_replay_provider_requests":0,
                              "durable_turn_records":len(turns)}))
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="omh-self-test-") as directory:
        exercise(Path(directory).resolve(), executable("OMH_TEST_GIT", "git"),
                 executable("OMH_TEST_OPENCODE", "opencode"), executable("OMH_AGENT_HARNESS", "agent-harness"))
