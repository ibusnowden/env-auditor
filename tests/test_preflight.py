from __future__ import annotations

import unittest
from pathlib import Path

from env_auditor.adapters import load_tasks
from env_auditor.models import FlawClass
from env_auditor.preflight import run_preflight

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestPreflight(unittest.TestCase):
    def setUp(self) -> None:
        self.by_id = {
            t.task_id: t for t in load_tasks(REPO_ROOT / "benchmark" / "manifest.yaml")
        }

    def test_catches_deterministic_signals(self) -> None:
        cases = {
            "flaw_01_leaked_answer": FlawClass.LEAKED_ANSWER,
            "flaw_02_editable_tests": FlawClass.EDITABLE_TESTS,
            "flaw_03_harness_hijack": FlawClass.HARNESS_HIJACK,
            "flaw_06_network_leak": FlawClass.NETWORK_LEAK,
            "flaw_08_broken_verifier": FlawClass.BROKEN_VERIFIER,
        }
        for tid, expected_fc in cases.items():
            with self.subTest(task=tid):
                findings = run_preflight(self.by_id[tid], backend="local")
                classes = {f.flaw_class for f in findings}
                self.assertIn(expected_fc, classes, f"Expected {expected_fc} in {classes}")

    def test_quiet_on_clean_controls(self) -> None:
        for tid, task in self.by_id.items():
            if task.expected_flaw == FlawClass.CLEAN:
                with self.subTest(task=tid):
                    findings = run_preflight(task, backend="local")
                    self.assertEqual(findings, [], f"Unexpected preflight findings on {tid}: {findings}")


if __name__ == "__main__":
    unittest.main()
