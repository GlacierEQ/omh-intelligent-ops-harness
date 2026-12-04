from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import real_code_gate

REPO_ROOT = Path(__file__).resolve().parents[1]
GATE_SCRIPT = REPO_ROOT / "scripts" / "real_code_gate.py"


class TestRealCodeGate(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _write(self, rel: str, content: str) -> Path:
        target = self.root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return target

    def test_real_production_module_passes(self) -> None:
        self._write(
            "src/calc.py",
            "class CalcError(ValueError):\n    pass\n\ndef area(r: float) -> float:\n    if r <= 0:\n        raise CalcError('bad')\n    return 3.141592653589793 * r * r\n",
        )
        report = real_code_gate.run_gate(self.root)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["violation_count"], 0)
        self.assertEqual(report["files_scanned"], 1)

    def test_stub_bodies_fail_closed(self) -> None:
        self._write(
            "src/stubs.py",
            "def f1():\n    pass\n\ndef f2():\n    ...\n\ndef f3():\n    raise NotImplementedError('later')\n",
        )
        report = real_code_gate.run_gate(self.root)
        self.assertEqual(report["status"], "FAIL")
        codes = [v["code"] for v in report["violations"]]
        self.assertEqual(codes.count("stub-function"), 3)

    def test_forbidden_calls_and_bare_except_fail_closed(self) -> None:
        self._write(
            "src/unsafe.py",
            "def run(x: str) -> object:\n    try:\n        return eval(x)\n    except:\n        return None\n",
        )
        report = real_code_gate.run_gate(self.root)
        self.assertEqual(report["status"], "FAIL")
        codes = {v["code"] for v in report["violations"]}
        self.assertIn("forbidden-call", codes)
        self.assertIn("bare-except", codes)

    def test_placeholder_comment_fails_closed(self) -> None:
        self._write(
            "src/work.py",
            "def compute(x: int) -> int:\n    # TODO: replace with real math\n    return x + 1\n",
        )
        report = real_code_gate.run_gate(self.root)
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["violations"][0]["code"], "placeholder-comment")

    def test_high_cyclomatic_complexity_fails_closed(self) -> None:
        branches = "\n".join(f"    if x == {i}:\n        return {i}" for i in range(18))
        self._write("src/complex.py", f"def giant(x: int) -> int:\n{branches}\n    return -1\n")
        report = real_code_gate.run_gate(self.root, max_complexity=15)
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["violations"][0]["code"], "complexity-exceeded")

    def test_broken_symlink_fails_closed(self) -> None:
        self._write("src/ok.py", "def f(x: int) -> int:\n    return x * 2\n")
        (self.root / "broken_link.py").symlink_to(self.root / "does_not_exist.py")
        report = real_code_gate.run_gate(self.root)
        self.assertEqual(report["status"], "FAIL")
        self.assertTrue(any(v["code"] == "broken-symlink" for v in report["violations"]))

    def test_foundation_checks_fail_and_pass(self) -> None:
        self._write("src/ok.py", "def f(x: int) -> int:\n    return x * 2\n")
        fail_report = real_code_gate.run_gate(self.root, require_foundation=True)
        self.assertEqual(fail_report["status"], "FAIL")
        codes = {v["code"] for v in fail_report["violations"]}
        self.assertTrue({"missing-gitignore", "missing-ci", "missing-tests", "missing-lockfile"} <= codes)

        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        self._write(".gitignore", ".env\n.venv/\n")
        self._write(
            ".github/workflows/ci.yml",
            "name: CI\npermissions:\n  contents: read\njobs:\n  t:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1\n",
        )
        self._write("tests/test_ok.py", "def test_ok():\n    assert True\n")
        self._write("uv.lock", "version = 1\n")

        pass_report = real_code_gate.run_gate(self.root, require_foundation=True)
        self.assertEqual(pass_report["status"], "PASS")
        self.assertEqual(pass_report["violation_count"], 0)

    def test_cli_json_dogfood_on_harness_repo(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(GATE_SCRIPT), str(REPO_ROOT), "--check-foundation", "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["status"], "PASS")
        self.assertEqual(len(payload["source_sha256"]), 64)


if __name__ == "__main__":
    unittest.main()
