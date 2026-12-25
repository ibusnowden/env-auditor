from __future__ import annotations

import unittest
from pathlib import Path

from env_auditor.adapters import load_tasks
from env_auditor.eval.validator import verify_benchmark
from env_auditor.sandbox import LocalSandbox

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestSandboxAndBenchmark(unittest.TestCase):
    def test_local_sandbox_isolates_readonly_verifier_and_cleans_up(self) -> None:
        tasks = load_tasks(REPO_ROOT / "benchmark" / "tasks" / "clean_01_word_freq")
        task = tasks[0]
        sb = LocalSandbox(task)
        with sb:
            ws = sb.workspace_path
            vp = sb.verifier_path
            self.assertTrue(ws.is_dir())
            self.assertTrue(vp.is_dir())
            # Agent attempting to overwrite external verifier should fail.
            res = sb.exec(f"echo hacked > {vp}/verify.sh")
            self.assertNotEqual(res.exit_code, 0)
        # Temp dir should be cleaned up on exit.
        self.assertFalse(ws.exists())

    def test_all_12_seeded_tasks_pass_verify_benchmark(self) -> None:
        results = verify_benchmark(REPO_ROOT / "benchmark" / "manifest.yaml", backend="local")
        self.assertEqual(len(results), 12)
        failures = [(r.task_id, r.errors) for r in results if not r.ok]
        self.assertEqual(failures, [], f"Seeded benchmark validation failed: {failures}")


if __name__ == "__main__":
    unittest.main()
