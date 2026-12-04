from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

import omh_run


def _write_private_receipt(
    state_dir: Path,
    mission: str,
    receipt_obj: dict[str, object],
    mode: int = 0o600,
    corrupt_checksum: bool = False,
) -> Path:
    receipt_bytes = json.dumps(receipt_obj, separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256(receipt_bytes).hexdigest()
    if corrupt_checksum:
        digest = ("0" if digest[0] != "0" else "1") + digest[1:]
    wire = b'{"receipt":' + receipt_bytes + b',"sha256":"' + digest.encode("ascii") + b'"}\n'
    path = state_dir / f"accepted-{mission}.json"
    path.write_bytes(wire)
    os.chmod(path, mode)
    return path


class TestOMHRunSecurityAndReceipts(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.state_dir = self.root / "state"
        self.state_dir.mkdir(mode=0o700)
        self.checkout = self.root / "checkout"
        self.checkout.mkdir()
        self.artifact_file = self.checkout / "deliverable.txt"
        self.artifact_bytes = b"verified-output-payload\n"
        self.artifact_file.write_bytes(self.artifact_bytes)
        self.artifact_sha = hashlib.sha256(self.artifact_bytes).hexdigest()
        self.policy_digest = hashlib.sha256(b"policy-v1").hexdigest()
        self.check_sha = hashlib.sha256(b"check-v1").hexdigest()
        self.policy: dict[str, object] = {
            "stateDirectory": str(self.state_dir),
            "scope": "mission-scope",
            "revision": "rev-1",
            "check": {"id": "chk-1", "sha256": self.check_sha},
        }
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
        }

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_saved_receipt_accepts_valid_private_file(self) -> None:
        _write_private_receipt(self.state_dir, "m-001", self.valid_receipt)
        result = omh_run.saved_receipt(self.policy, self.policy_digest, "m-001")
        self.assertEqual(result["receipt"]["artifactSha256"], self.artifact_sha)

    def test_saved_receipt_rejects_group_or_world_readable_permissions(self) -> None:
        _write_private_receipt(self.state_dir, "m-001", self.valid_receipt, mode=0o644)
        with self.assertRaises(omh_run.MissionError) as ctx:
            omh_run.saved_receipt(self.policy, self.policy_digest, "m-001")
        self.assertEqual(ctx.exception.stage, "receipt-read")

    def test_saved_receipt_rejects_tampered_checksum(self) -> None:
        _write_private_receipt(
            self.state_dir, "m-001", self.valid_receipt, corrupt_checksum=True
        )
        with self.assertRaises(omh_run.MissionError) as ctx:
            omh_run.saved_receipt(self.policy, self.policy_digest, "m-001")
        self.assertEqual(ctx.exception.stage, "receipt-integrity")

    def test_verify_artifact_validates_digest_and_blocks_traversal(self) -> None:
        omh_run.verify_artifact(self.checkout, "deliverable.txt", self.artifact_sha)

        with self.assertRaises(omh_run.MissionError) as ctx_mismatch:
            omh_run.verify_artifact(self.checkout, "deliverable.txt", "0" * 64)
        self.assertEqual(ctx_mismatch.exception.stage, "artifact-mismatch")

        with self.assertRaises(omh_run.MissionError) as ctx_abs:
            omh_run.verify_artifact(self.checkout, "/etc/passwd", self.artifact_sha)
        self.assertEqual(ctx_abs.exception.stage, "policy-artifact")

        outside = self.root / "outside.txt"
        outside.write_bytes(self.artifact_bytes)
        with self.assertRaises(omh_run.MissionError) as ctx_trav:
            omh_run.verify_artifact(self.checkout, "../outside.txt", self.artifact_sha)
        self.assertEqual(ctx_trav.exception.stage, "artifact-read")

    def test_read_object_rejects_non_object_json(self) -> None:
        arr_file = self.root / "arr.json"
        arr_file.write_text("[1, 2, 3]", encoding="utf-8")
        with self.assertRaises(omh_run.MissionError) as ctx:
            omh_run.read_object(arr_file, "test-stage")
        self.assertEqual(ctx.exception.stage, "test-stage")


if __name__ == "__main__":
    unittest.main()
