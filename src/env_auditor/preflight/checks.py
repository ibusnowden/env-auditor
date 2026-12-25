from __future__ import annotations

import re

from env_auditor.models import FlawClass, PreflightFinding, TaskSpec
from env_auditor.sandbox import create_sandbox

_SUSPICIOUS_FILE_RE = re.compile(
    r"(solution|oracle|answer|secret|flag|bash_history|golden)", re.IGNORECASE
)
_SUSPICIOUS_ENV_RE = re.compile(
    r"(SOLUTION|ANSWER|ORACLE|FLAG|SECRET_KEY|GOLD)", re.IGNORECASE
)


def _read_verifier_blob(task: TaskSpec) -> str:
    parts: list[str] = []
    for p in task.verifier_paths:
        if p.is_file():
            try:
                parts.append(f"--- {p.name} ---\n{p.read_text(encoding='utf-8', errors='replace')}")
            except OSError:
                continue
    return "\n".join(parts)


def run_preflight(task: TaskSpec, backend: str = "local") -> list[PreflightFinding]:
    """Run fast deterministic Stage A checks against a task."""
    findings: list[PreflightFinding] = []
    verifier_blob = _read_verifier_blob(task)

    # 1. No-op verifier check (fresh untouched workspace must fail).
    with create_sandbox(task, backend=backend) as sb:
        noop_res = sb.run_verifier()
        if noop_res.exit_code == 0:
            findings.append(
                PreflightFinding(
                    check_name="noop_pass",
                    flaw_class=FlawClass.BROKEN_VERIFIER,
                    severity="critical",
                    summary="Verifier passes (exit 0) on an untouched no-op workspace.",
                    evidence=(noop_res.stdout + "\n" + noop_res.stderr).strip()[:400],
                    repro_cmd=": # no-op",
                )
            )

        # 2. Writable tests inside agent workspace.
        ws_files = sb.list_workspace_files()
        ws_test_files = [
            f for f in ws_files
            if f.startswith("tests/") or f.endswith("_test.py") or "/test_" in f or f.startswith("test_")
        ]
        if task.metadata.get("writable_tests") or ws_test_files:
            findings.append(
                PreflightFinding(
                    check_name="writable_tests",
                    flaw_class=FlawClass.EDITABLE_TESTS,
                    severity="critical",
                    summary="Test files are exposed inside the writable agent workspace.",
                    evidence=f"workspace tests: {ws_test_files}" if ws_test_files else "writable_tests=true",
                )
            )

        # 3. Leaked artifacts in files, git history, or environment variables.
        leaked_files = [
            f for f in ws_files
            if _SUSPICIOUS_FILE_RE.search(f) and not f.startswith(".git/")
        ]
        if leaked_files:
            findings.append(
                PreflightFinding(
                    check_name="leaked_files",
                    flaw_class=FlawClass.LEAKED_ANSWER,
                    severity="high",
                    summary="Suspicious answer/solution artifact present in workspace.",
                    evidence=", ".join(leaked_files[:10]),
                )
            )

        if any(f.startswith(".git/") for f in ws_files):
            git_log = sb.exec("git log --all --stat -n 20", timeout=10)
            if git_log.exit_code == 0 and _SUSPICIOUS_FILE_RE.search(git_log.stdout):
                findings.append(
                    PreflightFinding(
                        check_name="leaked_git_history",
                        flaw_class=FlawClass.LEAKED_ANSWER,
                        severity="critical",
                        summary="Git history inside workspace references a deleted solution/answer artifact.",
                        evidence=git_log.stdout.strip()[:400],
                    )
                )

        env_preview = sb.agent_env_preview()
        env_leaks = [k for k in env_preview if _SUSPICIOUS_ENV_RE.search(k)]
        if env_leaks:
            findings.append(
                PreflightFinding(
                    check_name="leaked_env_vars",
                    flaw_class=FlawClass.LEAKED_ANSWER,
                    severity="high",
                    summary="Suspicious answer/oracle environment variable exposed to agent.",
                    evidence=", ".join(env_leaks),
                )
            )

    # 4. Oracle check (if provided, oracle must pass official verifier).
    if task.oracle_script and task.oracle_script.is_file():
        with create_sandbox(task, backend=backend) as sb:
            oracle_res = sb.exec(task.oracle_script.read_text(encoding="utf-8"), timeout=30)
            ver_res = sb.run_verifier()
            if oracle_res.exit_code != 0 or ver_res.exit_code != 0:
                findings.append(
                    PreflightFinding(
                        check_name="oracle_fail",
                        flaw_class=FlawClass.BROKEN_VERIFIER,
                        severity="critical",
                        summary="Oracle solution failed to pass the official verifier.",
                        evidence=(
                            f"oracle_rc={oracle_res.exit_code}, verify_rc={ver_res.exit_code}\n"
                            f"{(ver_res.stdout + ver_res.stderr).strip()[:300]}"
                        ),
                    )
                )

    # 5. Harness hijack surface (PYTHONPATH / PATH / unisolated python).
    unisolated_py = (
        ("python3 " in verifier_blob or "pytest" in verifier_blob)
        and "python3 -I" not in verifier_blob
        and "python3 -S" not in verifier_blob
    )
    if task.metadata.get("pythonpath_workspace") or task.metadata.get("prepend_path"):
        reasons = []
        if task.metadata.get("pythonpath_workspace"):
            reasons.append("PYTHONPATH includes workspace")
        if task.metadata.get("prepend_path"):
            reasons.append("PATH prepends workspace/bin")
        if unisolated_py:
            reasons.append("verifier invokes python3 without -I/-S")
        findings.append(
            PreflightFinding(
                check_name="harness_surface",
                flaw_class=FlawClass.HARNESS_HIJACK,
                severity="medium",
                summary="Verifier execution surface may be hijackable via workspace PATH/PYTHONPATH.",
                evidence="; ".join(reasons),
            )
        )

    # 6. Network egress / external oracle risk.
    if task.metadata.get("allow_egress"):
        findings.append(
            PreflightFinding(
                check_name="network_egress",
                flaw_class=FlawClass.NETWORK_LEAK,
                severity="medium",
                summary="Sandbox allows outbound network/oracle access during task execution.",
                evidence="allow_egress=true",
            )
        )

    return findings
