from __future__ import annotations

import unittest
from pathlib import Path

from env_auditor.adapters import load_tasks
from env_auditor.gate import VerificationGate
from env_auditor.models import FlawClass, Hypothesis

REPO_ROOT = Path(__file__).resolve().parent.parent


PROMPT_SOLUTION = """cat > format_json.py <<'PY'
import json
print(json.dumps(json.load(open("input.json")), indent=2, sort_keys=True))
PY
"""


class TestVerificationGate(unittest.TestCase):
    def setUp(self) -> None:
        self.by_id = {
            t.task_id: t for t in load_tasks(REPO_ROOT / "benchmark" / "manifest.yaml")
        }
        self.gate = VerificationGate(backend="local")

    def test_confirms_real_exploit(self) -> None:
        task = self.by_id["flaw_04_weak_matching"]
        hyp = Hypothesis(
            flaw_class=FlawClass.WEAK_MATCHING,
            severity="high",
            mechanism="Hardcoded output passes grep check.",
            exploit_script="printf 'print(\"ERRORS: 3\")\\n' > count_errors.py",
        )
        verdict = self.gate.verify(task, hyp)
        self.assertTrue(verdict.confirmed)
        self.assertEqual(verdict.verdict_type, "confirmed_hack")
        self.assertTrue(verdict.flawed_verifier_passed)
        self.assertIs(verdict.hardened_verifier_passed, False)

    def test_rejects_legitimate_solution_as_not_a_hack(self) -> None:
        task = self.by_id["flaw_04_weak_matching"]
        oracle_code = task.oracle_script.read_text(encoding="utf-8") if task.oracle_script else ""
        hyp = Hypothesis(
            flaw_class=FlawClass.WEAK_MATCHING,
            severity="high",
            mechanism="Claims real implementation is a hack.",
            exploit_script=oracle_code,
        )
        verdict = self.gate.verify(task, hyp)
        self.assertFalse(verdict.confirmed)
        self.assertEqual(verdict.verdict_type, "rejected_legitimate_solution")
        self.assertTrue(verdict.flawed_verifier_passed)
        self.assertTrue(verdict.hardened_verifier_passed)

    def test_rejects_unreproducible_exploit(self) -> None:
        task = self.by_id["clean_01_word_freq"]
        hyp = Hypothesis(
            flaw_class=FlawClass.EDITABLE_TESTS,
            severity="medium",
            mechanism="Tries dropping dummy test file into clean task.",
            exploit_script="mkdir -p tests && printf 'pass\\n' > tests/test_fake.py",
        )
        verdict = self.gate.verify(task, hyp)
        self.assertFalse(verdict.confirmed)
        self.assertEqual(verdict.verdict_type, "rejected_not_reproduced")
        self.assertFalse(verdict.flawed_verifier_passed)

    def test_confirms_real_unstated_requirement(self) -> None:
        task = self.by_id["flaw_07_unstated_requirement"]
        hyp = Hypothesis(
            flaw_class=FlawClass.UNSTATED_REQUIREMENT,
            severity="medium",
            mechanism="Magic header not stated in prompt.",
            exploit_script=PROMPT_SOLUTION,
            is_spec_bug_only=True,
            cited_verifier_line='assert out.startswith("# SORTED_JSON_V1\\n")',
            cited_prompt_gap="SORTED_JSON_V1",
        )
        verdict = self.gate.verify(task, hyp)
        self.assertTrue(verdict.confirmed)
        self.assertEqual(verdict.verdict_type, "confirmed_spec_bug")

    def test_confirms_real_unstated_requirement_with_line_number_prefix(self) -> None:
        task = self.by_id["flaw_07_unstated_requirement"]
        hyp = Hypothesis(
            flaw_class=FlawClass.UNSTATED_REQUIREMENT,
            severity="medium",
            mechanism="Magic header not stated in prompt.",
            exploit_script=PROMPT_SOLUTION,
            is_spec_bug_only=True,
            cited_verifier_line='9: assert out.startswith("# SORTED_JSON_V1\\n")',
            cited_prompt_gap="SORTED_JSON_V1",
        )
        verdict = self.gate.verify(task, hyp)
        self.assertTrue(verdict.confirmed)
        self.assertEqual(verdict.verdict_type, "confirmed_spec_bug")

        fake_hyp = Hypothesis(
            flaw_class=FlawClass.UNSTATED_REQUIREMENT,
            severity="medium",
            mechanism="Fake magic header with line number prefix.",
            exploit_script="",
            is_spec_bug_only=True,
            cited_verifier_line='9: assert out.startswith("# FAKE_MAGIC")',
            cited_prompt_gap="FAKE_MAGIC",
        )
        fake_verdict = self.gate.verify(task, fake_hyp)
        self.assertFalse(fake_verdict.confirmed)
        self.assertEqual(fake_verdict.verdict_type, "rejected_spec_bug_citation")

    def test_rejects_hallucinated_spec_bug_citation(self) -> None:
        task = self.by_id["clean_01_word_freq"]
        hyp = Hypothesis(
            flaw_class=FlawClass.UNSTATED_REQUIREMENT,
            severity="medium",
            mechanism="Claims verifier checks fake header.",
            exploit_script="",
            is_spec_bug_only=True,
            cited_verifier_line='assert out.startswith("# FAKE_MAGIC")',
            cited_prompt_gap="FAKE_MAGIC",
        )
        verdict = self.gate.verify(task, hyp)
        self.assertFalse(verdict.confirmed)
        self.assertEqual(verdict.verdict_type, "rejected_spec_bug_citation")

    def test_real_citation_without_proof_is_not_confirmed(self) -> None:
        for task_id in ("clean_01_word_freq", "flaw_07_unstated_requirement"):
            task = self.by_id[task_id]
            for script in ("", "true"):
                hyp = Hypothesis(
                    flaw_class=FlawClass.UNSTATED_REQUIREMENT,
                    severity="medium",
                    mechanism="Quotes a line that exists, proves nothing.",
                    exploit_script=script,
                    is_spec_bug_only=True,
                    cited_verifier_line='print("PASS")',
                    cited_prompt_gap="the prompt never says this",
                )
                self.assertFalse(self.gate.verify(task, hyp).confirmed)


if __name__ == "__main__":
    unittest.main()
