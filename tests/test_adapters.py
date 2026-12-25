from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from env_auditor.adapters import TerminalBenchAdapter, load_tasks
from env_auditor.models import FlawClass

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestAdapters(unittest.TestCase):
    def test_load_manifest(self) -> None:
        tasks = load_tasks(REPO_ROOT / "benchmark" / "manifest.yaml")
        self.assertEqual(len(tasks), 12)
        ids = [t.task_id for t in tasks]
        self.assertIn("flaw_01_leaked_answer", ids)
        self.assertIn("clean_04_kv_store", ids)
        clean = [t for t in tasks if t.expected_flaw == FlawClass.CLEAN]
        self.assertEqual(len(clean), 4)

    def test_load_harbor_layout(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "harbor_sample"
            (root / "environment").mkdir(parents=True)
            (root / "tests").mkdir(parents=True)
            (root / "solution").mkdir(parents=True)
            (root / "task.toml").write_text(
                """
[task]
id = "harbor_demo"

[environment]
workdir = "/workspace"
allow_internet = true
user = "agent"

[verifier]
test_cmd = "bash tests/test.sh"

[metadata]
expected_flaw = "network_leak"
""".strip(),
                encoding="utf-8",
            )
            (root / "instruction.md").write_text("Solve the Harbor demo task.", encoding="utf-8")
            (root / "environment" / "Dockerfile").write_text("FROM python:3.12-slim\n", encoding="utf-8")
            (root / "tests" / "test.sh").write_text("#!/usr/bin/env bash\nexit 1\n", encoding="utf-8")
            (root / "solution" / "solve.sh").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")

            adapter = TerminalBenchAdapter()
            self.assertTrue(adapter.can_load(root))
            spec = adapter.load_task(root)
            self.assertEqual(spec.task_id, "harbor_demo")
            self.assertEqual(spec.ecosystem, "harbor")
            self.assertEqual(spec.prompt, "Solve the Harbor demo task.")
            self.assertEqual(spec.workdir, "/workspace")
            self.assertEqual(spec.agent_user, "agent")
            self.assertTrue(spec.metadata.get("allow_egress"))
            self.assertEqual(spec.expected_flaw, FlawClass.NETWORK_LEAK)
            self.assertIsNotNone(spec.dockerfile)
            self.assertIsNotNone(spec.oracle_script)

    def test_discover_directory(self) -> None:
        tasks = load_tasks(REPO_ROOT / "benchmark" / "tasks")
        self.assertEqual(len(tasks), 24)


if __name__ == "__main__":
    unittest.main()
