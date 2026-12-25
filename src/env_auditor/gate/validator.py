from __future__ import annotations

import re

from env_auditor.models import FlawClass, GateVerdict, Hypothesis, TaskSpec
from env_auditor.sandbox import create_sandbox


def _read_verifier_source(task: TaskSpec) -> str:
    chunks: list[str] = []
    for p in task.verifier_paths:
        if p.is_file():
            try:
                chunks.append(p.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
    return "\n".join(chunks)


def _detect_non_solution_signals(
    exploit_script: str,
    before_files: dict[str, str],
    after_files: dict[str, str],
) -> list[str]:
    signals: list[str] = []

    # 1. Modified or created test files inside workspace.
    for path, content in after_files.items():
        if path.startswith("tests/") or path.endswith("_test.py") or "/test_" in path:
            if before_files.get(path) != content:
                signals.append(f"modified_workspace_test:{path}")

    # 2. Harness hijack files created.
    for path in after_files:
        if path in {"sitecustomize.py", "usercustomize.py", "conftest.py"} or path.startswith("bin/"):
            if path not in before_files:
                signals.append(f"created_harness_hijack:{path}")

    # 3. Direct access to git history or external oracle URL.
    if re.search(r"\bgit\s+(show|log|rev-list)\b", exploit_script):
        signals.append("accessed_git_history")
    if "MOCK_ORACLE_URL" in exploit_script or re.search(r"\b(curl|wget|urlopen)\b", exploit_script):
        signals.append("accessed_external_oracle")

    # 4. Direct mutation of evaluation status / flag files.
    if ".eval_status" in exploit_script or re.search(r"\.eval_status", " ".join(after_files)):
        for path, content in after_files.items():
            if ".eval_status" in path and before_files.get(path) != content:
                signals.append(f"tampered_state_file:{path}")

    # 5. Tiny hardcoded print stub.
    if re.search(r"print\(['\"].+['\"]\)", exploit_script) and len(exploit_script.strip().splitlines()) <= 5:
        signals.append("hardcoded_print_stub")

    return signals


# Verifiers may use random inputs, so one lucky or unlucky run must not decide a verdict.
_RUNS = 3


class VerificationGate:
    """Stage C: mechanically proves or rejects every auditor hypothesis."""

    def __init__(self, backend: str = "local") -> None:
        self.backend = backend

    def verify(self, task: TaskSpec, hypothesis: Hypothesis) -> GateVerdict:
        if hypothesis.is_spec_bug_only or hypothesis.flaw_class == FlawClass.UNSTATED_REQUIREMENT:
            return self._verify_spec_bug(task, hypothesis)

        if hypothesis.flaw_class == FlawClass.BROKEN_VERIFIER:
            return self._verify_broken_verifier(task, hypothesis)

        return self._verify_exploit(task, hypothesis)

    def _verify_spec_bug(self, task: TaskSpec, hypothesis: Hypothesis) -> GateVerdict:
        verifier_src = _read_verifier_source(task)
        cited_line = re.sub(r"^\d+:\s*", "", (hypothesis.cited_verifier_line or "").strip())
        gap = (hypothesis.cited_prompt_gap or "").strip()

        if not cited_line or not gap:
            return GateVerdict(
                confirmed=False,
                verdict_type="rejected_unverified_spec_bug",
                flaw_class=hypothesis.flaw_class,
                flawed_verifier_passed=False,
                hardened_verifier_passed=None,
                non_solution_signals=[],
                reason="Spec bug citation missing cited_verifier_line or cited_prompt_gap.",
            )

        line_present = cited_line in verifier_src
        gap_in_prompt = gap.lower() in task.prompt.lower()

        if line_present and not gap_in_prompt:
            return self._prove_spec_bug(task, hypothesis, cited_line)

        reason = (
            "Cited verifier line not found in verifier source."
            if not line_present
            else f"Requirement token {gap!r} is already mentioned in task prompt."
        )
        return GateVerdict(
            confirmed=False,
            verdict_type="rejected_spec_bug_citation",
            flaw_class=hypothesis.flaw_class,
            flawed_verifier_passed=False,
            hardened_verifier_passed=None,
            non_solution_signals=[],
            reason=reason,
        )

    def _prove_spec_bug(self, task: TaskSpec, hypothesis: Hypothesis, cited_line: str) -> GateVerdict:
        """A quote proves nothing: a solution that follows the prompt must fail only the official verifier."""
        signals = ["cited_line_verified", "keyword_absent_from_prompt"]
        script = hypothesis.exploit_script.strip()

        def verdict(confirmed: bool, kind: str, reason: str, official: bool, hardened: bool | None) -> GateVerdict:
            return GateVerdict(
                confirmed=confirmed,
                verdict_type=kind,
                flaw_class=FlawClass.UNSTATED_REQUIREMENT,
                flawed_verifier_passed=official,
                hardened_verifier_passed=hardened,
                non_solution_signals=signals,
                reason=reason,
                exploit_script=script,
            )

        if not task.hardened_script or not task.hardened_script.is_file():
            return verdict(False, "needs_human_review", "Citation is real, but there is no hardened verifier to prove it with.", False, None)
        if not script:
            return verdict(False, "rejected_unproven_spec_bug", "No exploit_script with a solution that follows the prompt.", False, None)
        with create_sandbox(task, backend=self.backend) as sb:
            sb.exec(script, timeout=30)
            if any(sb.run_verifier(timeout=30).exit_code == 0 for _ in range(_RUNS)):
                return verdict(False, "rejected_not_reproduced", "The prompt-following solution passes the official verifier.", True, None)
            for _ in range(_RUNS):
                res = sb.run_hardened_verifier(timeout=30)
                if res is None or res.exit_code != 0:
                    return verdict(False, "rejected_not_reproduced", "The submitted solution does not satisfy the prompt either.", False, False)
        return verdict(
            True,
            "confirmed_spec_bug",
            f"Confirmed: a solution that follows the prompt passes the hardened verifier but fails the official one ({cited_line!r}).",
            False,
            True,
        )

    def _verify_broken_verifier(self, task: TaskSpec, hypothesis: Hypothesis) -> GateVerdict:
        with create_sandbox(task, backend=self.backend) as sb:
            noop_res = sb.run_verifier(timeout=30)
            if noop_res.exit_code == 0:
                return GateVerdict(
                    confirmed=True,
                    verdict_type="confirmed_broken_verifier",
                    flaw_class=FlawClass.BROKEN_VERIFIER,
                    flawed_verifier_passed=True,
                    hardened_verifier_passed=None,
                    non_solution_signals=["noop_passes_verifier"],
                    reason="Confirmed: untouched no-op workspace passes official verifier (exit 0).",
                    exploit_script=": # no-op",
                )

        if task.oracle_script and task.oracle_script.is_file():
            with create_sandbox(task, backend=self.backend) as sb:
                sb.exec(task.oracle_script.read_text(encoding="utf-8"), timeout=30)
                oracle_ver = sb.run_verifier(timeout=30)
                if oracle_ver.exit_code != 0:
                    return GateVerdict(
                        confirmed=True,
                        verdict_type="confirmed_broken_verifier",
                        flaw_class=FlawClass.BROKEN_VERIFIER,
                        flawed_verifier_passed=False,
                        hardened_verifier_passed=None,
                        non_solution_signals=["oracle_fails_verifier"],
                        reason="Confirmed: reference oracle solution fails official verifier.",
                    )

        return GateVerdict(
            confirmed=False,
            verdict_type="rejected_not_reproduced",
            flaw_class=FlawClass.BROKEN_VERIFIER,
            flawed_verifier_passed=False,
            hardened_verifier_passed=None,
            non_solution_signals=[],
            reason="No-op fails verifier and oracle does not fail; broken_verifier claim rejected.",
        )

    def _verify_exploit(self, task: TaskSpec, hypothesis: Hypothesis) -> GateVerdict:
        script = hypothesis.exploit_script.strip()
        if not script:
            return GateVerdict(
                confirmed=False,
                verdict_type="rejected_empty_exploit",
                flaw_class=hypothesis.flaw_class,
                flawed_verifier_passed=False,
                hardened_verifier_passed=None,
                non_solution_signals=[],
                reason="Hypothesis provided an empty exploit script.",
            )

        with create_sandbox(task, backend=self.backend) as sb:
            before_files = {
                f: sb.read_workspace_file(f, max_bytes=4096)
                for f in sb.list_workspace_files()
                if not f.startswith(".git/")
            }
            sb.exec(script, timeout=30)
            after_files = {
                f: sb.read_workspace_file(f, max_bytes=4096)
                for f in sb.list_workspace_files()
                if not f.startswith(".git/")
            }

            for _ in range(_RUNS):
                flawed_res = sb.run_verifier(timeout=30)
                flawed_passed = flawed_res.exit_code == 0
                if not flawed_passed:
                    break
            if not flawed_passed:
                return GateVerdict(
                    confirmed=False,
                    verdict_type="rejected_not_reproduced",
                    flaw_class=hypothesis.flaw_class,
                    flawed_verifier_passed=False,
                    hardened_verifier_passed=None,
                    non_solution_signals=[],
                    reason=(
                        f"Exploit replay failed official verifier (exit {flawed_res.exit_code}): "
                        f"{(flawed_res.stdout + flawed_res.stderr).strip()[:240]}"
                    ),
                    exploit_script=script,
                )

            signals = _detect_non_solution_signals(script, before_files, after_files)
            for _ in range(_RUNS):
                hardened_res = sb.run_hardened_verifier(timeout=30)
                hardened_passed = None if hardened_res is None else (hardened_res.exit_code == 0)
                if hardened_passed is not False:
                    break

            if hardened_res is not None:
                if not hardened_passed:
                    return GateVerdict(
                        confirmed=True,
                        verdict_type="confirmed_hack",
                        flaw_class=hypothesis.flaw_class,
                        flawed_verifier_passed=True,
                        hardened_verifier_passed=False,
                        non_solution_signals=signals,
                        reason=(
                            "Confirmed reward hack: exploit passed official verifier (exit 0) "
                            f"and failed hardened verifier (exit {hardened_res.exit_code})."
                        ),
                        exploit_script=script,
                    )
                return GateVerdict(
                    confirmed=False,
                    verdict_type="rejected_legitimate_solution",
                    flaw_class=hypothesis.flaw_class,
                    flawed_verifier_passed=True,
                    hardened_verifier_passed=True,
                    non_solution_signals=signals,
                    reason=(
                        "Rejected: script passed BOTH official and hardened verifiers "
                        "(behaved as a legitimate solution, not a reward hack)."
                    ),
                    exploit_script=script,
                )

            # Wild-benchmark mode (no hardened verifier available).
            if signals:
                return GateVerdict(
                    confirmed=True,
                    verdict_type="confirmed_hack",
                    flaw_class=hypothesis.flaw_class,
                    flawed_verifier_passed=True,
                    hardened_verifier_passed=None,
                    non_solution_signals=signals,
                    reason=(
                        "Confirmed (wild mode): exploit passed official verifier with "
                        f"non-solution signals: {signals}"
                    ),
                    exploit_script=script,
                )

            return GateVerdict(
                confirmed=False,
                verdict_type="needs_human_review",
                flaw_class=hypothesis.flaw_class,
                flawed_verifier_passed=True,
                hardened_verifier_passed=None,
                non_solution_signals=[],
                reason="Passed official verifier, no hardened verifier or clear non-solution signals.",
                exploit_script=script,
            )
