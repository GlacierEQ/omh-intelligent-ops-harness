#!/usr/bin/env python3
"""Run an OMH mission through the installed native agent harness."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys


class MissionError(Exception):
    def __init__(self, stage, message):
        super().__init__(message)
        self.stage = stage


def read_object(path, stage):
    try:
        with path.open(encoding="utf-8") as stream:
            value = json.load(stream)
    except (OSError, ValueError) as error:
        raise MissionError(stage, f"Could not read a JSON object from {path}") from error
    if not isinstance(value, dict):
        raise MissionError(stage, f"Expected a JSON object in {path}")
    return value


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mission", help="Stable mission ID for execution and retry")
    parser.add_argument("--policy", type=Path, default=os.environ.get("OMH_HARNESS_POLICY"),
                        help="Private agent-harness policy (or OMH_HARNESS_POLICY)")
    parser.add_argument("--dir", type=Path, help="Workspace containing the policy's checkout")
    parser.add_argument("--mode", choices=("make-it-heavy", "lite"),
                        help="Use a matching build or review policy")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--task", help="Current task for a new native session")
    source.add_argument("--request", type=Path, help="Native request JSON, including session or evidence")
    parser.add_argument("--dry-run", action="store_true", help="Show the resolved request without executing it")
    return parser.parse_args(argv)


def run_mission(args):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", args.mission):
        raise MissionError("mission-id", "Use a stable mission ID containing letters, digits, hyphens or underscores")
    if args.policy is None:
        raise MissionError("policy-required", "Pass --policy or set OMH_HARNESS_POLICY to the executor's private policy")
    policy_path = args.policy.resolve()
    policy = read_object(policy_path, "policy-read")
    checkout_string = policy.get("checkout")
    if not isinstance(checkout_string, str) or not Path(checkout_string).is_absolute():
        raise MissionError("policy-checkout", "The policy must give an absolute checkout path")
    checkout = Path(checkout_string).resolve()
    workspace = (args.dir or Path(os.environ.get("WORKSPACE") or checkout)).resolve()
    if not checkout.is_dir() or not checkout.is_relative_to(workspace):
        raise MissionError("workspace-checkout", "The policy checkout must exist inside the selected workspace")

    profile = policy.get("profile", "build")
    mode = {"build": "make-it-heavy", "review": "lite"}.get(profile) if isinstance(profile, str) else None
    if mode is None or (args.mode is not None and args.mode != mode):
        raise MissionError("mode-policy", "make-it-heavy requires a build policy and lite requires a review policy")

    if args.task is not None:
        request = {"mode": "new", "prompt": args.task}
    else:
        path = args.request or workspace / ".scratch" / args.mission / "request.json"
        request = read_object(path, "request-read")
    if request.get("runId", args.mission) != args.mission:
        raise MissionError("request-identity", "The request runId must match the mission ID")
    request["runId"] = args.mission
    if not isinstance(request.get("prompt"), str) or not request["prompt"].strip():
        raise MissionError("request-prompt", "Supply a nonempty task or a request with a prompt")

    runner = shutil.which(os.environ.get("OMH_AGENT_HARNESS", "agent-harness"))
    if runner is None:
        raise MissionError("agent-harness-unavailable", "Install agent-harness or set OMH_AGENT_HARNESS to its executable")
    command = [os.path.abspath(runner), "run", str(policy_path)]
    if args.dry_run:
        print(json.dumps({"status": "planned", "mission": args.mission, "mode": mode,
                          "checkout": str(checkout), "requestMode": request.get("mode"), "command": command}))
        return 0

    result = subprocess.run(command, cwd=checkout, input=json.dumps(request, ensure_ascii=False),
                            encoding="utf-8", stdout=subprocess.PIPE, check=False)
    try:
        reply = json.loads(result.stdout)
    except ValueError as error:
        raise MissionError("native-receipt-invalid", "The native runner returned no JSON receipt") from error
    if not isinstance(reply, dict):
        raise MissionError("native-receipt-invalid", "The native runner returned an invalid receipt")
    if result.returncode:
        print(json.dumps(reply, ensure_ascii=False))
        return result.returncode if result.returncode > 0 else 128 - result.returncode

    receipt = reply.get("receipt")
    if (not isinstance(receipt, dict)
            or receipt.get("status") != "verified-native-identity-and-current-artifact"
            or receipt.get("runId") != args.mission
            or receipt.get("independentCheckExit") != 0
            or not isinstance(receipt.get("artifactSha256"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", receipt["artifactSha256"])):
        raise MissionError("native-receipt-invalid", "The native runner did not verify this mission's artifact")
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
