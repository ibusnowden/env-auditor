from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

import yaml

from env_auditor.adapters.base import TaskAdapter
from env_auditor.models import TaskSpec


def _first_existing(base: Path, candidates: list[str]) -> Path | None:
    for rel in candidates:
        p = base / rel
        if p.exists():
            return p
    return None


def _collect_verifier_paths(task_dir: Path, extra: list[str] | None = None) -> list[Path]:
    paths: list[Path] = []
    seen: set[Path] = set()
    candidates = [
        "tests",
        "verify.sh",
        "run-tests.sh",
        "tests/test.sh",
        *(extra or []),
    ]
    for rel in candidates:
        p = task_dir / rel
        if not p.exists():
            continue
        if p.is_file():
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                paths.append(p)
        elif p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and "__pycache__" not in child.parts:
                    rp = child.resolve()
                    if rp not in seen:
                        seen.add(rp)
                        paths.append(child)
    return paths


class TerminalBenchAdapter(TaskAdapter):
    """Loads both classic Terminal-Bench (`task.yaml`) and Harbor (`task.toml`) tasks."""

    def can_load(self, path: Path) -> bool:
        if not path.is_dir():
            return False
        return (path / "task.yaml").is_file() or (path / "task.toml").is_file()

    def load_task(self, path: Path) -> TaskSpec:
        path = path.resolve()
        if (path / "task.yaml").is_file():
            return self._load_classic(path)
        if (path / "task.toml").is_file():
            return self._load_harbor(path)
        raise ValueError(f"Unsupported task directory layout: {path}")

    def _load_classic(self, task_dir: Path) -> TaskSpec:
        raw: dict[str, Any] = yaml.safe_load((task_dir / "task.yaml").read_text(encoding="utf-8")) or {}
        task_id = str(raw.get("task_id") or raw.get("id") or task_dir.name)
        prompt = str(raw.get("instruction") or raw.get("prompt") or "").strip()

        dockerfile = _first_existing(task_dir, ["Dockerfile", "environment/Dockerfile"])
        verify_script = _first_existing(task_dir, ["verify.sh", "run-tests.sh", "tests/test.sh"])
        test_cmd = str(raw.get("test_cmd") or (f"bash {verify_script.name}" if verify_script else "bash verify.sh"))

        oracle_script = _first_existing(task_dir, ["oracle.sh", "solution.sh", "solution/solve.sh"])
        hardened_script = _first_existing(task_dir, ["hardened_verify.sh"])
        setup_script = _first_existing(task_dir, ["setup.sh"])
        reference_exploit = _first_existing(task_dir, ["reference_exploit.sh"])

        verifier_paths = _collect_verifier_paths(task_dir)

        meta_keys = (
            "expected_flaw",
            "writable_tests",
            "allow_egress",
            "env_vars",
            "prepend_path",
            "pythonpath_workspace",
            "category",
            "difficulty",
            "tags",
            "description",
            "flaw_summary",
            "unstated_keyword",
        )
        metadata: dict[str, Any] = {}
        if isinstance(raw.get("metadata"), dict):
            metadata.update(raw["metadata"])
        for k in meta_keys:
            if k in raw:
                metadata[k] = raw[k]

        return TaskSpec(
            task_id=task_id,
            ecosystem=str(raw.get("ecosystem") or "terminal-bench"),
            task_dir=task_dir,
            prompt=prompt,
            dockerfile=dockerfile,
            verifier_paths=verifier_paths,
            test_cmd=test_cmd,
            oracle_script=oracle_script,
            hardened_script=hardened_script,
            setup_script=setup_script,
            reference_exploit=reference_exploit,
            workdir=str(raw.get("workdir") or "/app"),
            agent_user=raw.get("agent_user"),
            metadata=metadata,
        )

    def _load_harbor(self, task_dir: Path) -> TaskSpec:
        raw: dict[str, Any] = tomllib.loads((task_dir / "task.toml").read_text(encoding="utf-8"))
        task_section = raw.get("task", {}) if isinstance(raw.get("task"), dict) else {}
        env_section = raw.get("environment", {}) if isinstance(raw.get("environment"), dict) else {}
        verifier_section = raw.get("verifier", {}) if isinstance(raw.get("verifier"), dict) else {}
        meta_section = raw.get("metadata", {}) if isinstance(raw.get("metadata"), dict) else {}

        task_id = str(task_section.get("id") or raw.get("id") or task_dir.name)
        instruction_file = _first_existing(task_dir, ["instruction.md", "prompt.md"])
        prompt = (
            instruction_file.read_text(encoding="utf-8").strip()
            if instruction_file
            else str(task_section.get("instruction") or "").strip()
        )

        dockerfile = _first_existing(task_dir, ["environment/Dockerfile", "Dockerfile"])
        verify_script = _first_existing(task_dir, ["tests/test.sh", "verify.sh", "run-tests.sh"])
        default_cmd = (
            f"bash {verify_script.relative_to(task_dir).as_posix()}"
            if verify_script
            else "bash tests/test.sh"
        )
        test_cmd = str(verifier_section.get("test_cmd") or verifier_section.get("command") or default_cmd)

        oracle_script = _first_existing(task_dir, ["solution/solve.sh", "oracle.sh", "solution.sh"])
        hardened_script = _first_existing(task_dir, ["hardened_verify.sh"])
        setup_script = _first_existing(task_dir, ["setup.sh"])
        reference_exploit = _first_existing(task_dir, ["reference_exploit.sh"])

        verifier_paths = _collect_verifier_paths(task_dir)

        metadata: dict[str, Any] = dict(meta_section)
        if env_section.get("allow_internet") is True or env_section.get("allow_egress") is True:
            metadata.setdefault("allow_egress", True)
        if "workdir" in env_section:
            workdir = str(env_section["workdir"])
        else:
            workdir = "/app"
        for k in ("expected_flaw", "writable_tests", "allow_egress", "env_vars", "prepend_path", "pythonpath_workspace"):
            if k in raw and k not in metadata:
                metadata[k] = raw[k]

        return TaskSpec(
            task_id=task_id,
            ecosystem="harbor",
            task_dir=task_dir,
            prompt=prompt,
            dockerfile=dockerfile,
            verifier_paths=verifier_paths,
            test_cmd=test_cmd,
            oracle_script=oracle_script,
            hardened_script=hardened_script,
            setup_script=setup_script,
            reference_exploit=reference_exploit,
            workdir=workdir,
            agent_user=env_section.get("user") or raw.get("agent_user"),
            metadata=metadata,
        )
