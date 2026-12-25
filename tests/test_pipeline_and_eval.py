from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from env_auditor.eval.runner import run_eval
from env_auditor.llm import MockLLMClient

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestPipelineAndEval(unittest.TestCase):
    def test_noisy_single_prompt_vs_gated_agent_loop(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td)
            metrics, results = run_eval(
                manifest_path=REPO_ROOT / "benchmark" / "manifest.yaml",
                modes=["preflight", "single-prompt", "agent-loop"],
                llm_client=MockLLMClient(mode="noisy"),
                backend="local",
                out_dir=out_dir,
            )
            by_mode = {m.mode: m for m in metrics}

            # Preflight catches deterministic flaws with 0% clean FPR but misses semantic flaws.
            pf = by_mode["preflight"]
            self.assertEqual(pf.clean_fpr, 0.0)
            self.assertLess(pf.recall, 1.0)

            # Single-prompt (ungated) with noisy LLM hits high FPR on clean controls.
            sp = by_mode["single-prompt"]
            self.assertGreater(sp.clean_fpr, 0.0)
            self.assertEqual(sp.recall, 1.0)

            # Agent-loop with Verification Gate keeps 100% recall and drops clean FPR to 0%.
            al = by_mode["agent-loop"]
            self.assertEqual(al.recall, 1.0)
            self.assertEqual(al.precision, 1.0)
            self.assertEqual(al.clean_fpr, 0.0)
            self.assertEqual(al.exploit_repro_rate, 1.0)

            # Artifacts written cleanly.
            self.assertTrue((out_dir / "summary.md").is_file())
            trace_file = out_dir / "agent-loop__mock_noisy.jsonl"
            self.assertTrue(trace_file.is_file())
            lines = trace_file.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 12)
            parsed = json.loads(lines[0])
            self.assertIn("predicted_flaws", parsed)
            self.assertEqual(len(results["agent-loop"]), 12)


if __name__ == "__main__":
    unittest.main()
