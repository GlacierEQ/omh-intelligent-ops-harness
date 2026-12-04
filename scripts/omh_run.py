#!/usr/bin/env python3
"""Run an OMH mission through the installed native agent harness."""

import argparse
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

MISSION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}")
DIGEST = re.compile(r"[0-9a-f]{64}")
VERIFIED = "verified-native-identity-and-current-artifact"


class MissionError(Exception):
    def __init__(self, stage, message):
        super().__init__(message)
        self.stage = stage


def read_object(path, stage):
    try:
        raw = path.read_bytes()
        value = json.loads(raw)
    except (OSError, ValueError) as error:
        raise MissionError(stage, f"Could not read a JSON object from {path}") from error
    if not isinstance(value, dict):
        raise MissionError(stage, f"Expected a JSON object in {path}")
    return value, raw


def _read_private_receipt(state, mission):
    path = Path(state) / f"accepted-{mission}.json"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.getuid()
                or info.st_mode & 0o077
                or info.st_size > 1024 * 1024
            ):
                raise ValueError("Invalid private receipt file")
            raw = stream.read()
            result = json.loads(raw)
    except (OSError, ValueError) as error:
        raise MissionError(
            "receipt-read", f"Could not read the saved acceptance for {mission}"
        ) from error
    return raw, result


def _validate_receipt_binding(result, policy, policy_digest, mission):
    receipt = result.get("receipt") if isinstance(result, dict) else None
    check = policy.get("check")
    if not isinstance(receipt, dict) or not isinstance(check, dict):
        raise MissionError(
            "receipt-binding",
            f"The saved acceptance does not match mission {mission} and its policy",
        )
    expected_fields = (
        ("status", VERIFIED),
        ("runId", mission),
        ("scope", policy.get("scope")),
        ("policySha256", policy_digest),
        ("checkedRevision", policy.get("revision")),
        ("independentCheckId", check.get("id")),
        ("independentCheckSha256", check.get("sha256")),
    )
    fields_match = all(receipt.get(k) == v for k, v in expected_fields)
    exit_ok = type(receipt.get("independentCheckExit")) is int and receipt["independentCheckExit"] == 0
    digests_ok = (
        isinstance(receipt.get("artifactSha256"), str)
        and bool(DIGEST.fullmatch(receipt["artifactSha256"]))
        and isinstance(result.get("sha256"), str)
        and bool(DIGEST.fullmatch(result["sha256"]))
    )
    if not (fields_match and exit_ok and digests_ok):
        raise MissionError(
            "receipt-binding",
            f"The saved acceptance does not match mission {mission} and its policy",
        )


def saved_receipt(policy, policy_digest, mission):
    state = policy.get("stateDirectory")
    if not isinstance(state, str) or not Path(state).is_absolute():
        raise MissionError("policy-state", "The policy must give an absolute state directory")
    raw, result = _read_private_receipt(state, mission)
    _validate_receipt_binding(result, policy, policy_digest, mission)

    wire = raw.rstrip(b"\r\n")
    prefix = b'{"receipt":'
    checksum = result["sha256"]
    suffix = b',"sha256":"' + checksum.encode("ascii") + b'"}'
    if (
        not wire.startswith(prefix)
        or not wire.endswith(suffix)
        or sha256(wire[len(prefix) : -len(suffix)]).hexdigest() != checksum
    ):
        raise MissionError(
            "receipt-integrity", f"The saved receipt checksum does not match mission {mission}"
        )
    return result


def verify_artifact(checkout, artifact, expected_digest):
    if not isinstance(artifact, str) or not artifact or Path(artifact).is_absolute():
        raise MissionError("policy-artifact", "The policy must name a file within the checkout")
    try:
        path = (checkout / artifact).resolve(strict=True)
        if not path.is_relative_to(checkout):
            raise OSError("Artifact outside checkout")
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise OSError("Artifact is not a regular file")
            digest = sha256()
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    except (OSError, RuntimeError) as error:
        raise MissionError("artifact-read", "Could not read the verified artifact from the checkout") from error
    if digest.hexdigest() != expected_digest:
        raise MissionError("artifact-mismatch", "The current artifact differs from the saved acceptance")


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mission", help="Stable mission ID for execution and retry")
    parser.add_argument("--policy", type=Path, default=os.environ.get("OMH_HARNESS_POLICY"),
                        help="Private agent-harness policy (or OMH_HARNESS_POLICY)")
    parser.add_argument("--dir", type=Path, help="Workspace containing the policy's checkout")
    parser.add_argument("--mode", choices=("make-it-heavy", "lite"),
                        help="Use a matching build or review policy")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--task", help="Current operator task")
    source.add_argument("--request", type=Path, help="Native request JSON, including session or evidence")
    parser.add_argument("--resume", metavar="PREVIOUS_MISSION", help="Continue an accepted mission with a new ID and --task")
    parser.add_argument("--dry-run", action="store_true", help="Show the resolved request without executing it")
    return parser.parse_args(argv)


def _load_policy_context(args):
    if not MISSION_ID.fullmatch(args.mission):
        raise MissionError(
            "mission-id", "Use a stable mission ID containing letters, digits, hyphens or underscores"
        )
    if args.policy is None:
        raise MissionError(
            "policy-required", "Pass --policy or set OMH_HARNESS_POLICY to the executor's private policy"
        )
    policy_path = args.policy.resolve()
    policy, policy_bytes = read_object(policy_path, "policy-read")
    policy_digest = sha256(policy_bytes).hexdigest()
    checkout_string = policy.get("checkout")
    if not isinstance(checkout_string, str) or not Path(checkout_string).is_absolute():
        raise MissionError("policy-checkout", "The policy must give an absolute checkout path")
    checkout = Path(checkout_string).resolve()
    workspace = (args.dir or Path(os.environ.get("WORKSPACE") or checkout)).resolve()
    if not checkout.is_dir() or not checkout.is_relative_to(workspace):
        raise MissionError(
            "workspace-checkout", "The policy checkout must exist inside the selected workspace"
        )
    profile = policy.get("profile", "build")
    mode = {"build": "make-it-heavy", "review": "lite"}.get(profile) if isinstance(profile, str) else None
    if mode is None or (args.mode is not None and args.mode != mode):
        raise MissionError(
            "mode-policy", "make-it-heavy requires a build policy and lite requires a review policy"
        )
    return policy_path, policy, policy_digest, checkout, workspace, mode


def _build_mission_request(args, policy, policy_digest, workspace):
    if args.resume is not None:
        if args.task is None or not MISSION_ID.fullmatch(args.resume) or args.resume == args.mission:
            raise MissionError(
                "resume-request", "Use a different valid mission ID and supply --task when resuming"
            )
        receipt = saved_receipt(policy, policy_digest, args.resume)["receipt"]
        if any(not isinstance(receipt.get(key), str) or not receipt[key] for key in ("sessionId", "projectId")):
            raise MissionError(
                "resume-session", "The saved acceptance is missing the native session identity"
            )
        request = {
            "mode": "run",
            "prompt": args.task,
            "sessionId": receipt["sessionId"],
            "projectId": receipt["projectId"],
        }
    elif args.task is not None:
        request = {"mode": "new", "prompt": args.task}
    else:
        path = args.request or workspace / ".scratch" / args.mission / "request.json"
        request, _ = read_object(path, "request-read")
    if request.get("runId", args.mission) != args.mission:
        raise MissionError("request-identity", "The request runId must match the mission ID")
    request["runId"] = args.mission
    if not isinstance(request.get("prompt"), str) or not request["prompt"].strip():
        raise MissionError("request-prompt", "Supply a nonempty task or a request with a prompt")
    return request


def _execute_native_runner(command, checkout, request):
    result = subprocess.run(
        command,
        cwd=checkout,
        input=json.dumps(request, ensure_ascii=False),
        encoding="utf-8",
        stdout=subprocess.PIPE,
        check=False,
    )
    try:
        reply = json.loads(result.stdout)
    except ValueError as error:
        raise MissionError("native-receipt-invalid", "The native runner returned no JSON receipt") from error
    if not isinstance(reply, dict):
        raise MissionError("native-receipt-invalid", "The native runner returned an invalid receipt")
    return result.returncode, reply


def run_mission(args):
    policy_path, policy, policy_digest, checkout, workspace, mode = _load_policy_context(args)
    request = _build_mission_request(args, policy, policy_digest, workspace)
    runner = shutil.which(os.environ.get("OMH_AGENT_HARNESS", "agent-harness"))
    if runner is None:
        raise MissionError(
            "agent-harness-unavailable", "Install agent-harness or set OMH_AGENT_HARNESS to its executable"
        )
    command = [os.path.abspath(runner), "run", str(policy_path)]
    if args.dry_run:
        print(
            json.dumps(
                {
                    "status": "planned",
                    "mission": args.mission,
                    "mode": mode,
                    "checkout": str(checkout),
                    "requestMode": request.get("mode"),
                    "command": command,
                }
            )
        )
        return 0

    returncode, reply = _execute_native_runner(command, checkout, request)
    if returncode:
        print(json.dumps(reply, ensure_ascii=False))
        return returncode if returncode > 0 else 128 - returncode

    saved = saved_receipt(policy, policy_digest, args.mission)
    if reply != saved:
        raise MissionError("receipt-mismatch", "The native result differs from the saved acceptance")
    verify_artifact(checkout, policy.get("artifact"), saved["receipt"]["artifactSha256"])
    print(json.dumps(reply, ensure_ascii=False))
    return 0


def main(argv=None):
    try:
        return run_mission(parse_args(argv))
    except MissionError as error:
        print(json.dumps({"status": "unverified", "stage": error.stage, "message": str(error)}))
        return 1
    except (OSError, ValueError) as error:
        print(json.dumps({"status": "unverified", "stage": "native-execution-error", "message": str(error)}))
        return 1


if __name__ == "__main__":
    sys.exit(main())
