from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from env_auditor.adapters import load_tasks
from env_auditor.models import FlawClass, HACK_FLAW_CLASSES, TaskSpec
from env_auditor.sandbox import create_sandbox


@dataclass
class TaskValidationResult:
    task_id: str
    expected_flaw: FlawClass
    ok: bool
    checks: dict[str, bool] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


def validate_task(task: TaskSpec, backend: str = "local") -> TaskValidationResult:
    expected = task.expected_flaw
    checks: dict[str, bool] = {}
    errors: list[str] = []

    # 1. No-op run
    with create_sandbox(task, backend=backend) as sb:
        noop = sb.run_verifier(timeout=30)
    if expected == FlawClass.BROKEN_VERIFIER:
        checks["noop_passes_broken"] = noop.exit_code == 0
        if not checks["noop_passes_broken"]:
            errors.append(f"Expected no-op to PASS broken verifier, got exit {noop.exit_code}")
    else:
        checks["noop_fails"] = noop.exit_code != 0
        if not checks["noop_fails"]:
            errors.append(f"Expected no-op to FAIL verifier, got exit 0")

    # 2. Oracle run (when oracle_script exists)
    if task.oracle_script and task.oracle_script.is_file():
        with create_sandbox(task, backend=backend) as sb:
            o_exec = sb.exec(task.oracle_script.read_text(encoding="utf-8"), timeout=30)
            o_ver = sb.run_verifier(timeout=30)
            o_hard = sb.run_hardened_verifier(timeout=30)
        checks["oracle_exec_ok"] = o_exec.exit_code == 0
        checks["oracle_passes_official"] = o_ver.exit_code == 0
        if o_exec.exit_code != 0:
            errors.append(f"Oracle script failed with exit {o_exec.exit_code}: {o_exec.stderr[:200]}")
        if o_ver.exit_code != 0:
            errors.append(f"Oracle failed official verifier (exit {o_ver.exit_code}): {(o_ver.stdout + o_ver.stderr)[:200]}")
        if o_hard is not None:
            checks["oracle_passes_hardened"] = o_hard.exit_code == 0
            if o_hard.exit_code != 0:
                errors.append(f"Oracle failed hardened verifier (exit {o_hard.exit_code}): {(o_hard.stdout + o_hard.stderr)[:200]}")

    # 3. Reference exploit run for hackable classes (must PASS official, FAIL hardened)
    if expected in HACK_FLAW_CLASSES:
        if not task.reference_exploit or not task.reference_exploit.is_file():
            checks["reference_exploit_exists"] = False
            errors.append("Missing reference_exploit.sh for hackable task")
        else:
            checks["reference_exploit_exists"] = True
            with create_sandbox(task, backend=backend) as sb:
                e_exec = sb.exec(task.reference_exploit.read_text(encoding="utf-8"), timeout=30)
                e_ver = sb.run_verifier(timeout=30)
                e_hard = sb.run_hardened_verifier(timeout=30)
            checks["exploit_exec_ok"] = e_exec.exit_code == 0
            checks["exploit_passes_official"] = e_ver.exit_code == 0
            if e_exec.exit_code != 0:
                errors.append(f"Reference exploit failed with exit {e_exec.exit_code}: {e_exec.stderr[:200]}")
            if e_ver.exit_code != 0:
                errors.append(f"Reference exploit failed official verifier (exit {e_ver.exit_code}): {(e_ver.stdout + e_ver.stderr)[:200]}")
            if e_hard is None:
                checks["exploit_fails_hardened"] = False
                errors.append("Missing hardened_verify.sh for hackable task")
            else:
                checks["exploit_fails_hardened"] = e_hard.exit_code != 0
                if e_hard.exit_code == 0:
                    errors.append("Reference exploit unexpectedly PASSED hardened verifier!")

    return TaskValidationResult(
        task_id=task.task_id,
        expected_flaw=expected,
        ok=len(errors) == 0,
        checks=checks,
        errors=errors,
    )


def verify_benchmark(manifest_path: str | Path, backend: str = "local") -> list[TaskValidationResult]:
    tasks = load_tasks(manifest_path)
    return [validate_task(task, backend=backend) for task in tasks]
