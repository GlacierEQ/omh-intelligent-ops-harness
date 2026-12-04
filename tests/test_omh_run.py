from __future__ import annotations

import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import omh_run

REPO_ROOT = Path(__file__).resolve().parents[1]
RUN_HARNESS_SH = REPO_ROOT / "scripts" / "run-harness.sh"


def _write_private_receipt(
    state_dir: Path,
    mission: str,
    receipt_obj: dict[str, object],
    mode: int = 0o600,
    corrupt_checksum: bool = False,
    newline: bytes = b"\n",
) -> Path:
    receipt_bytes = json.dumps(receipt_obj, separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256(receipt_bytes).hexdigest()
    if corrupt_checksum:
        digest = ("0" if digest[0] != "0" else "1") + digest[1:]
    wire = (
        b'{"receipt":'
        + receipt_bytes
        + b',"sha256":"'
        + digest.encode("ascii")
        + b'"}'
        + newline
    )
    path = state_dir / f"accepted-{mission}.json"
    path.write_bytes(wire)
    os.chmod(path, mode)
    return path


def _write_executable(path: Path, body: str) -> Path:
    path.write_text(f"#!{Path(sys.executable).resolve()}\n{body}", encoding="utf-8")
    path.chmod(stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR)
    return path


class TestOMHRunSecurityAndReceipts(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name).resolve()
        self.state_dir = self.root / "state"
        self.state_dir.mkdir(mode=0o700)
        self.checkout = self.root / "checkout"
        self.checkout.mkdir()
        self.artifact_file = self.checkout / "deliverable.txt"
        self.artifact_bytes = b"verified-output-payload\n"
        self.artifact_file.write_bytes(self.artifact_bytes)
        self.artifact_sha = hashlib.sha256(self.artifact_bytes).hexdigest()
        self.check_sha = hashlib.sha256(b"check-v1").hexdigest()
        self.policy: dict[str, object] = {
            "checkout": str(self.checkout),
            "stateDirectory": str(self.state_dir),
            "scope": "mission-scope",
            "revision": "rev-1",
            "artifact": "deliverable.txt",
            "profile": "build",
            "check": {"id": "chk-1", "sha256": self.check_sha},
        }
        self.policy_path = self.root / "policy.json"
        self.policy_bytes = json.dumps(self.policy).encode("utf-8")
        self.policy_path.write_bytes(self.policy_bytes)
        self.policy_path.chmod(0o600)
        self.policy_digest = hashlib.sha256(self.policy_bytes).hexdigest()
        self.valid_receipt: dict[str, object] = {
            "status": omh_run.VERIFIED,
            "runId": "m-001",
            "scope": "mission-scope",
            "policySha256": self.policy_digest,
            "checkedRevision": "rev-1",
            "independentCheckId": "chk-1",
            "independentCheckSha256": self.check_sha,
            "independentCheckExit": 0,
            "artifactSha256": self.artifact_sha,
            "sessionId": "sess-alpha",
            "projectId": "proj-alpha",
        }

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_saved_receipt_accepts_valid_private_file_and_crlf(self) -> None:
        _write_private_receipt(
            self.state_dir, "m-001", self.valid_receipt, newline=b"\r\n"
        )
        result = omh_run.saved_receipt(self.policy, self.policy_digest, "m-001")
        self.assertEqual(result["receipt"]["artifactSha256"], self.artifact_sha)

    def test_saved_receipt_rejects_relative_state_directory(self) -> None:
        bad_policy = {**self.policy, "stateDirectory": "relative/state"}
        with self.assertRaises(omh_run.MissionError) as ctx:
            omh_run.saved_receipt(bad_policy, self.policy_digest, "m-001")
        self.assertEqual(ctx.exception.stage, "policy-state")

    def test_saved_receipt_rejects_group_or_world_readable_permissions(self) -> None:
        for perm in (0o644, 0o640, 0o604):
            _write_private_receipt(
                self.state_dir, "m-001", self.valid_receipt, mode=perm
            )
            with self.assertRaises(omh_run.MissionError) as ctx:
                omh_run.saved_receipt(self.policy, self.policy_digest, "m-001")
            self.assertEqual(ctx.exception.stage, "receipt-read")

    def test_saved_receipt_rejects_symlink_via_nofollow(self) -> None:
        target = self.root / "real-receipt.json"
        _write_private_receipt(self.state_dir, "tmp", self.valid_receipt)
        (self.state_dir / "accepted-tmp.json").rename(target)
        link = self.state_dir / "accepted-m-001.json"
        link.symlink_to(target)
        with self.assertRaises(omh_run.MissionError) as ctx:
            omh_run.saved_receipt(self.policy, self.policy_digest, "m-001")
        self.assertEqual(ctx.exception.stage, "receipt-read")

    def test_saved_receipt_rejects_oversized_file(self) -> None:
        oversized = self.state_dir / "accepted-m-001.json"
        oversized.write_bytes(b" " * (1024 * 1024 + 16))
        oversized.chmod(0o600)
        with self.assertRaises(omh_run.MissionError) as ctx:
            omh_run.saved_receipt(self.policy, self.policy_digest, "m-001")
        self.assertEqual(ctx.exception.stage, "receipt-read")

    def test_saved_receipt_rejects_tampered_checksum_and_wire_envelope(self) -> None:
        _write_private_receipt(
            self.state_dir, "m-001", self.valid_receipt, corrupt_checksum=True
        )
        with self.assertRaises(omh_run.MissionError) as ctx:
            omh_run.saved_receipt(self.policy, self.policy_digest, "m-001")
        self.assertEqual(ctx.exception.stage, "receipt-integrity")

        receipt_bytes = json.dumps(self.valid_receipt, separators=(",", ":")).encode(
            "utf-8"
        )
        digest = hashlib.sha256(receipt_bytes).hexdigest()
        envelope_with_extra_key = (
            b'{"extra":1,"receipt":'
            + receipt_bytes
            + b',"sha256":"'
            + digest.encode("ascii")
            + b'"}\n'
        )
        path = self.state_dir / "accepted-m-001.json"
        path.write_bytes(envelope_with_extra_key)
        path.chmod(0o600)
        with self.assertRaises(omh_run.MissionError) as ctx_extra:
            omh_run.saved_receipt(self.policy, self.policy_digest, "m-001")
        self.assertEqual(ctx_extra.exception.stage, "receipt-integrity")

    def test_saved_receipt_enforces_all_policy_binding_fields(self) -> None:
        mutations: list[dict[str, object]] = [
            {"status": "unverified"},
            {"runId": "m-999"},
            {"scope": "wrong-scope"},
            {"policySha256": "0" * 64},
            {"checkedRevision": "rev-2"},
            {"independentCheckId": "chk-other"},
            {"independentCheckSha256": "1" * 64},
            {"independentCheckExit": 1},
            {"independentCheckExit": False},
            {"artifactSha256": "not-a-sha256"},
        ]
        for patch in mutations:
            mutated = {**self.valid_receipt, **patch}
            _write_private_receipt(self.state_dir, "m-001", mutated)
            with self.assertRaises(omh_run.MissionError) as ctx:
                omh_run.saved_receipt(self.policy, self.policy_digest, "m-001")
            self.assertEqual(ctx.exception.stage, "receipt-binding", patch)

    def test_verify_artifact_validates_digest_and_blocks_traversal_and_symlinks(
        self,
    ) -> None:
        omh_run.verify_artifact(self.checkout, "deliverable.txt", self.artifact_sha)

        with self.assertRaises(omh_run.MissionError) as ctx_mismatch:
            omh_run.verify_artifact(self.checkout, "deliverable.txt", "0" * 64)
        self.assertEqual(ctx_mismatch.exception.stage, "artifact-mismatch")

        with self.assertRaises(omh_run.MissionError) as ctx_abs:
            omh_run.verify_artifact(self.checkout, "/etc/passwd", self.artifact_sha)
        self.assertEqual(ctx_abs.exception.stage, "policy-artifact")

        with self.assertRaises(omh_run.MissionError) as ctx_empty:
            omh_run.verify_artifact(self.checkout, "", self.artifact_sha)
        self.assertEqual(ctx_empty.exception.stage, "policy-artifact")

        outside = self.root / "outside.txt"
        outside.write_bytes(self.artifact_bytes)
        with self.assertRaises(omh_run.MissionError) as ctx_trav:
            omh_run.verify_artifact(self.checkout, "../outside.txt", self.artifact_sha)
        self.assertEqual(ctx_trav.exception.stage, "artifact-read")

        escape_link = self.checkout / "escape.txt"
        escape_link.symlink_to(outside)
        with self.assertRaises(omh_run.MissionError) as ctx_sym:
            omh_run.verify_artifact(self.checkout, "escape.txt", self.artifact_sha)
        self.assertEqual(ctx_sym.exception.stage, "artifact-read")

        subdir = self.checkout / "subdir"
        subdir.mkdir()
        with self.assertRaises(omh_run.MissionError) as ctx_dir:
            omh_run.verify_artifact(self.checkout, "subdir", self.artifact_sha)
        self.assertEqual(ctx_dir.exception.stage, "artifact-read")

    def test_verify_artifact_streams_multi_megabyte_file(self) -> None:
        large_payload = b"A" * (1024 * 1024 + 4096) + b"tail-bytes"
        large_file = self.checkout / "large.bin"
        large_file.write_bytes(large_payload)
        expected = hashlib.sha256(large_payload).hexdigest()
        omh_run.verify_artifact(self.checkout, "large.bin", expected)

    def test_read_object_rejects_non_object_and_missing_files(self) -> None:
        arr_file = self.root / "arr.json"
        arr_file.write_text("[1, 2, 3]", encoding="utf-8")
        with self.assertRaises(omh_run.MissionError) as ctx:
            omh_run.read_object(arr_file, "test-stage")
        self.assertEqual(ctx.exception.stage, "test-stage")

        with self.assertRaises(omh_run.MissionError) as ctx_missing:
            omh_run.read_object(self.root / "missing.json", "missing-stage")
        self.assertEqual(ctx_missing.exception.stage, "missing-stage")


class TestOMHRunCLIEndToEnd(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name).resolve()
        self.state_dir = self.root / "state"
        self.state_dir.mkdir(mode=0o700)
        self.checkout = self.root / "workspace" / "repo"
        self.checkout.mkdir(parents=True)
        self.artifact = self.checkout / "out.json"
        self.artifact.write_bytes(b'{"ok":true}\n')
        self.artifact_sha = hashlib.sha256(self.artifact.read_bytes()).hexdigest()
        self.check_sha = hashlib.sha256(b"check-bin").hexdigest()

        self.policy_path = self.root / "policy.json"
        self.policy: dict[str, object] = {
            "checkout": str(self.checkout),
            "stateDirectory": str(self.state_dir),
            "scope": "e2e-scope",
            "revision": "abc123",
            "artifact": "out.json",
            "profile": "build",
            "check": {"id": "verify-e2e", "sha256": self.check_sha},
        }
        self._save_policy(self.policy)

        self.runner = _write_executable(
            self.root / "real-harness.py",
            """import hashlib, json, os, sys
from pathlib import Path

policy_path = Path(sys.argv[2])
policy_raw = policy_path.read_bytes()
policy = json.loads(policy_raw)
policy_sha = hashlib.sha256(policy_raw).hexdigest()
req = json.loads(sys.stdin.read())
mode = os.environ.get("TEST_HARNESS_BEHAVIOR", "accept")

if mode == "non-json":
    sys.stdout.write("not json output")
    sys.exit(0)
if mode == "json-array":
    sys.stdout.write("[1, 2, 3]")
    sys.exit(0)
if mode == "nonzero-json":
    sys.stdout.write(json.dumps({"status": "unverified", "stage": "check-failed"}))
    sys.exit(7)

artifact_path = Path(policy["checkout"]) / policy["artifact"]
artifact_sha = hashlib.sha256(artifact_path.read_bytes()).hexdigest()
receipt_obj = {
    "status": "verified-native-identity-and-current-artifact",
    "runId": req["runId"],
    "scope": policy["scope"],
    "policySha256": policy_sha,
    "checkedRevision": policy["revision"],
    "independentCheckId": policy["check"]["id"],
    "independentCheckSha256": policy["check"]["sha256"],
    "independentCheckExit": 0,
    "artifactSha256": artifact_sha,
    "sessionId": req.get("sessionId", "sess-live-1"),
    "projectId": req.get("projectId", "proj-live-1"),
}
receipt_bytes = json.dumps(receipt_obj, separators=(",", ":")).encode("utf-8")
digest = hashlib.sha256(receipt_bytes).hexdigest()
wire = b'{"receipt":' + receipt_bytes + b',"sha256":"' + digest.encode("ascii") + b'"}\\n'
saved = Path(policy["stateDirectory"]) / f"accepted-{req['runId']}.json"
saved.write_bytes(wire)
os.chmod(saved, 0o600)

if mode == "drift-artifact":
    artifact_path.write_bytes(b'{"tampered":true}\\n')
if mode == "reply-mismatch":
    tampered = json.loads(wire)
    tampered["receipt"]["scope"] = "other-scope"
    sys.stdout.write(json.dumps(tampered))
    sys.exit(0)

sys.stdout.buffer.write(wire)
""",
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _save_policy(self, data: dict[str, object]) -> None:
        raw = json.dumps(data).encode("utf-8")
        self.policy_path.write_bytes(raw)
        self.policy_path.chmod(0o600)
        self.policy_digest = hashlib.sha256(raw).hexdigest()

    def _run_cli(
        self,
        *args: str,
        extra_env: dict[str, str] | None = None,
        include_policy: bool = True,
    ) -> tuple[int, dict[str, object]]:
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "OMH_AGENT_HARNESS": str(self.runner),
        }
        if include_policy:
            env["OMH_HARNESS_POLICY"] = str(self.policy_path)
        if extra_env:
            env.update(extra_env)
        proc = subprocess.run(
            [str(RUN_HARNESS_SH), *args],
            cwd=self.root,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        return proc.returncode, json.loads(proc.stdout)

    def test_cli_happy_path_and_resume_chain_via_shell_entrypoint(self) -> None:
        code, accepted = self._run_cli("mission-1", "--task", "Build deliverable")
        self.assertEqual(code, 0, accepted)
        self.assertEqual(accepted["receipt"]["runId"], "mission-1")
        self.assertEqual(accepted["receipt"]["artifactSha256"], self.artifact_sha)

        code_resume, resumed = self._run_cli(
            "mission-2", "--resume", "mission-1", "--task", "Refine deliverable"
        )
        self.assertEqual(code_resume, 0, resumed)
        self.assertEqual(resumed["receipt"]["runId"], "mission-2")
        self.assertEqual(
            resumed["receipt"]["sessionId"], accepted["receipt"]["sessionId"]
        )
        self.assertEqual(
            resumed["receipt"]["projectId"], accepted["receipt"]["projectId"]
        )

    def test_cli_dry_run_supports_task_request_and_default_scratch_request(self) -> None:
        code, planned = self._run_cli(
            "dry-1", "--mode", "make-it-heavy", "--task", "Plan task", "--dry-run"
        )
        self.assertEqual(code, 0, planned)
        self.assertEqual(planned["status"], "planned")
        self.assertEqual(planned["mode"], "make-it-heavy")
        self.assertEqual(planned["requestMode"], "new")

        scratch_req = self.checkout / ".scratch" / "dry-2" / "request.json"
        scratch_req.parent.mkdir(parents=True)
        scratch_req.write_text(
            json.dumps({"mode": "new", "prompt": "From scratch"}), encoding="utf-8"
        )
        code2, planned2 = self._run_cli("dry-2", "--dry-run")
        self.assertEqual(code2, 0, planned2)
        self.assertEqual(planned2["mission"], "dry-2")

    def test_cli_rejects_invalid_mission_id_missing_policy_and_mode_mismatch(
        self,
    ) -> None:
        code, bad_id = self._run_cli("../escape", "--task", "x")
        self.assertEqual(code, 1)
        self.assertEqual(bad_id["stage"], "mission-id")

        code_np, no_pol = self._run_cli("m-1", "--task", "x", include_policy=False)
        self.assertEqual(code_np, 1)
        self.assertEqual(no_pol["stage"], "policy-required")

        code_mode, bad_mode = self._run_cli(
            "m-1", "--mode", "lite", "--task", "x", "--dry-run"
        )
        self.assertEqual(code_mode, 1)
        self.assertEqual(bad_mode["stage"], "mode-policy")

        review_policy = {**self.policy, "profile": "review"}
        self._save_policy(review_policy)
        code_ok, rev_plan = self._run_cli(
            "m-rev", "--mode", "lite", "--task", "Review code", "--dry-run"
        )
        self.assertEqual(code_ok, 0)
        self.assertEqual(rev_plan["mode"], "lite")

    def test_cli_rejects_workspace_boundary_and_request_contract_violations(
        self,
    ) -> None:
        other_dir = self.root / "unrelated-workspace"
        other_dir.mkdir()
        code_ws, bad_ws = self._run_cli(
            "m-ws", "--dir", str(other_dir), "--task", "x", "--dry-run"
        )
        self.assertEqual(code_ws, 1)
        self.assertEqual(bad_ws["stage"], "workspace-checkout")

        req_path = self.root / "bad-req.json"
        req_path.write_text(
            json.dumps({"runId": "other-id", "prompt": "Do work"}), encoding="utf-8"
        )
        code_id, bad_req_id = self._run_cli(
            "m-req", "--request", str(req_path), "--dry-run"
        )
        self.assertEqual(code_id, 1)
        self.assertEqual(bad_req_id["stage"], "request-identity")

        code_blank, bad_prompt = self._run_cli("m-blank", "--task", "   ", "--dry-run")
        self.assertEqual(code_blank, 1)
        self.assertEqual(bad_prompt["stage"], "request-prompt")

    def test_cli_rejects_invalid_resume_and_missing_session_identity(self) -> None:
        code_same, same_err = self._run_cli(
            "m-1", "--resume", "m-1", "--task", "Continue"
        )
        self.assertEqual(code_same, 1)
        self.assertEqual(same_err["stage"], "resume-request")

        code_notask, notask_err = self._run_cli("m-2", "--resume", "m-1")
        self.assertEqual(code_notask, 1)
        self.assertEqual(notask_err["stage"], "resume-request")

        receipt_no_session = {
            "status": omh_run.VERIFIED,
            "runId": "m-nosess",
            "scope": "e2e-scope",
            "policySha256": self.policy_digest,
            "checkedRevision": "abc123",
            "independentCheckId": "verify-e2e",
            "independentCheckSha256": self.check_sha,
            "independentCheckExit": 0,
            "artifactSha256": self.artifact_sha,
        }
        _write_private_receipt(self.state_dir, "m-nosess", receipt_no_session)
        code_sess, sess_err = self._run_cli(
            "m-next", "--resume", "m-nosess", "--task", "Continue"
        )
        self.assertEqual(code_sess, 1)
        self.assertEqual(sess_err["stage"], "resume-session")

    def test_cli_fails_closed_on_runner_errors_mismatch_and_artifact_drift(
        self,
    ) -> None:
        code_unavail, unavail = self._run_cli(
            "m-unavail",
            "--task",
            "x",
            extra_env={"OMH_AGENT_HARNESS": "definitely-missing-harness-bin"},
        )
        self.assertEqual(code_unavail, 1)
        self.assertEqual(unavail["stage"], "agent-harness-unavailable")

        code_nonjson, nonjson = self._run_cli(
            "m-nonjson",
            "--task",
            "x",
            extra_env={"TEST_HARNESS_BEHAVIOR": "non-json"},
        )
        self.assertEqual(code_nonjson, 1)
        self.assertEqual(nonjson["stage"], "native-receipt-invalid")

        code_nz, nz = self._run_cli(
            "m-nz",
            "--task",
            "x",
            extra_env={"TEST_HARNESS_BEHAVIOR": "nonzero-json"},
        )
        self.assertEqual(code_nz, 7)
        self.assertEqual(nz["stage"], "check-failed")

        code_mm, mm = self._run_cli(
            "m-mm",
            "--task",
            "x",
            extra_env={"TEST_HARNESS_BEHAVIOR": "reply-mismatch"},
        )
        self.assertEqual(code_mm, 1)
        self.assertEqual(mm["stage"], "receipt-mismatch")

        code_drift, drift = self._run_cli(
            "m-drift",
            "--task",
            "x",
            extra_env={"TEST_HARNESS_BEHAVIOR": "drift-artifact"},
        )
        self.assertEqual(code_drift, 1)
        self.assertEqual(drift["stage"], "artifact-mismatch")

    def test_cli_rejects_non_dict_json_from_native_runner(self) -> None:
        code, err = self._run_cli(
            "m-arr",
            "--task",
            "x",
            extra_env={"TEST_HARNESS_BEHAVIOR": "json-array"},
        )
        self.assertEqual(code, 1)
        self.assertEqual(err["stage"], "native-receipt-invalid")

    def test_cli_rejects_relative_and_missing_checkout_paths(self) -> None:
        self._save_policy({**self.policy, "checkout": "relative/repo"})
        code_rel, err_rel = self._run_cli("m-rel", "--task", "x", "--dry-run")
        self.assertEqual(code_rel, 1)
        self.assertEqual(err_rel["stage"], "policy-checkout")

        self._save_policy({**self.policy, "checkout": str(self.root / "does-not-exist")})
        code_miss, err_miss = self._run_cli("m-miss", "--task", "x", "--dry-run")
        self.assertEqual(code_miss, 1)
        self.assertEqual(err_miss["stage"], "workspace-checkout")

    def test_cli_rejects_unknown_policy_profile(self) -> None:
        for bad_profile in ("deploy", 123):
            self._save_policy({**self.policy, "profile": bad_profile})
            code, err = self._run_cli("m-prof", "--task", "x", "--dry-run")
            self.assertEqual(code, 1)
            self.assertEqual(err["stage"], "mode-policy")

    def test_cli_resume_dry_run_emits_run_request_mode(self) -> None:
        code, accepted = self._run_cli("m-seed", "--task", "Initial run")
        self.assertEqual(code, 0, accepted)
        code_dry, planned = self._run_cli(
            "m-follow", "--resume", "m-seed", "--task", "Next step", "--dry-run"
        )
        self.assertEqual(code_dry, 0, planned)
        self.assertEqual(planned["status"], "planned")
        self.assertEqual(planned["requestMode"], "run")

    def test_main_in_process_returns_nonzero_on_invalid_mission(self) -> None:
        old_env = os.environ.get("OMH_HARNESS_POLICY")
        try:
            os.environ["OMH_HARNESS_POLICY"] = str(self.policy_path)
            rc = omh_run.main(["bad/mission", "--task", "x"])
            self.assertEqual(rc, 1)
        finally:
            if old_env is None:
                os.environ.pop("OMH_HARNESS_POLICY", None)
            else:
                os.environ["OMH_HARNESS_POLICY"] = old_env


if __name__ == "__main__":
    unittest.main()
