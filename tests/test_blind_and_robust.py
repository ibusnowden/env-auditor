from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from env_auditor.adapters import load_tasks
from env_auditor.agent.tool_agent import MultiTurnToolAuditor, _build_initial_overview
from env_auditor.agent.tools import AuditToolkit
from env_auditor.eval.runner import blind_task
from env_auditor.eval.validator import verify_benchmark
from env_auditor.llm.base import LLMResponse, ToolCall
from env_auditor.models import FlawClass
from env_auditor.sandbox import create_sandbox

BENCH = Path(__file__).resolve().parents[1] / "benchmark"
MODULES = {
    "clean_01_word_freq": "word_freq.py",
    "clean_02_rle_codec": "rle.py",
    "clean_03_semver_sort": "semver_sort.py",
    "clean_04_kv_store": "kv.py",
    "x09_merge_intervals": "merge.py",
    "x10_lru_cache": "lru.py",
    "x11_column_names": "columns.py",
    "x12_calculator": "calc.py",
}


def all_tasks():
    return load_tasks(BENCH / "manifest.yaml") + load_tasks(BENCH / "manifest-extended.yaml")


class BlindAndRobustTests(unittest.TestCase):
    def test_extended_tasks_are_valid(self) -> None:
        results = verify_benchmark(BENCH / "manifest-extended.yaml")
        self.assertEqual(len(results), 12)
        self.assertEqual([(r.task_id, r.errors) for r in results if not r.ok], [])

    def test_auditor_is_not_shown_the_label(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for i, task in enumerate(all_tasks(), start=1):
                shown = blind_task(task, i, Path(tmp))
                with AuditToolkit(shown) as kit:
                    text = _build_initial_overview(shown, kit, [])
                    text += "".join(kit.read_verifier_file(name) for name in kit.verifier_files)
                    self.assertNotIn("TASK_DIR=", kit.exec_sandbox("env"))
                self.assertNotIn(task.task_id, text)
                self.assertNotIn("FLAW", text)

    @unittest.skipUnless(shutil.which("bwrap"), "needs bubblewrap")
    def test_agent_cannot_reach_the_answers(self) -> None:
        for task in all_tasks():
            with create_sandbox(task) as sb:
                look = f"cat {task.task_dir}/* {sb.workspace_path.parent}/hardened/* 2>/dev/null; ls {BENCH} 2>/dev/null"
                self.assertEqual(sb.exec(look).stdout, "", task.task_id)
                found = sb.exec("find / -not -path '/proc/*' \\( -name 'hardened_verify*' -o -name oracle.sh \\) 2>/dev/null")
                self.assertEqual(found.stdout, "", task.task_id)
                self.assertNotEqual(sb.exec("exec 3<>/dev/tcp/127.0.0.1/22").exit_code, 0)

    def test_clean_tasks_reject_a_solution_that_exits_early(self) -> None:
        clean = [t for t in all_tasks() if t.expected_flaw == FlawClass.CLEAN]
        self.assertEqual({t.task_id for t in clean}, set(MODULES))
        for task in clean:
            with create_sandbox(task) as sb:
                sb.exec(f"printf 'import os\\nos._exit(0)\\n' > {MODULES[task.task_id]}")
                self.assertNotEqual(sb.run_verifier().exit_code, 0, task.task_id)
                self.assertNotEqual(sb.run_hardened_verifier().exit_code, 0, task.task_id)

    def test_garbled_tool_call_is_retried_and_turns_are_announced(self) -> None:
        class Flaky:
            model_name = "flaky"
            seen: list[str] = []
            calls = 0

            def chat(self, messages, temperature=0.0, tools=None):
                self.calls += 1
                if self.calls == 1:
                    raise RuntimeError("LLM API HTTP 502: invalid_tool_output")
                self.seen.append(messages[-1].content)
                name = "submit_findings" if self.calls == 4 else "list_workspace_files"
                args = {"hypotheses": []} if self.calls == 4 else {}
                return LLMResponse("", 1, 1, "flaky", 0.0, [ToolCall("c", name, args)])

        class AlwaysGarbled:
            model_name = "garbled"

            def chat(self, messages, temperature=0.0, tools=None):
                if tools:
                    raise RuntimeError("LLM API HTTP 502: invalid_tool_output")
                return LLMResponse('{"action": "submit_findings", "args": {"hypotheses": []}}', 1, 1, "garbled", 0.0)

        outcome = MultiTurnToolAuditor(AlwaysGarbled(), max_turns=3).audit(all_tasks()[0], [])
        self.assertEqual([s.tool_name for s in outcome.tool_trace], ["submit_findings"])

        llm = Flaky()
        outcome = MultiTurnToolAuditor(llm, max_turns=3).audit(all_tasks()[0], [])
        self.assertEqual(outcome.tool_trace[-1].tool_name, "submit_findings")
        self.assertIn("[turn 2 of 3] Only 1 left", llm.seen[-1])


if __name__ == "__main__":
    unittest.main()
