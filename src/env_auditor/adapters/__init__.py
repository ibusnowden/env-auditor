from __future__ import annotations

from pathlib import Path

import yaml

from env_auditor.adapters.base import TaskAdapter
from env_auditor.adapters.terminal_bench import TerminalBenchAdapter
from env_auditor.models import TaskSpec

ADAPTERS: list[TaskAdapter] = [TerminalBenchAdapter()]


def _load_single_dir(task_dir: Path) -> TaskSpec:
    for adapter in ADAPTERS:
        if adapter.can_load(task_dir):
            return adapter.load_task(task_dir)
    raise ValueError(f"No adapter can load task directory: {task_dir}")


def load_tasks(path: str | Path) -> list[TaskSpec]:
    """Load tasks from a manifest.yaml, a single task directory, or a folder of tasks."""
    target = Path(path).resolve()
    if not target.exists():
        raise FileNotFoundError(f"Task path does not exist: {target}")

    if target.is_file() and target.suffix in {".yaml", ".yml"}:
        data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
        if "tasks" in data and isinstance(data["tasks"], list):
            tasks: list[TaskSpec] = []
            base_dir = target.parent
            for entry in data["tasks"]:
                if isinstance(entry, str):
                    tasks.append(_load_single_dir((base_dir / entry).resolve()))
                elif isinstance(entry, dict):
                    rel = entry["path"]
                    spec = _load_single_dir((base_dir / rel).resolve())
                    if "expected_flaw" in entry:
                        spec.metadata["expected_flaw"] = entry["expected_flaw"]
                    if "task_id" in entry:
                        spec.task_id = str(entry["task_id"])
                    if isinstance(entry.get("metadata"), dict):
                        spec.metadata.update(entry["metadata"])
                    tasks.append(spec)
            return tasks
        # Treat a standalone task.yaml file as referring to its parent dir.
        if target.name == "task.yaml":
            return [_load_single_dir(target.parent)]
        raise ValueError(f"Unrecognized YAML manifest format: {target}")

    if target.is_file() and target.name == "task.toml":
        return [_load_single_dir(target.parent)]

    for adapter in ADAPTERS:
        if adapter.can_load(target):
            return [adapter.load_task(target)]

    tasks: list[TaskSpec] = []
    for child in sorted(target.iterdir()):
        if not child.is_dir():
            continue
        for adapter in ADAPTERS:
            if adapter.can_load(child):
                tasks.append(adapter.load_task(child))
                break
    return tasks


__all__ = ["TaskAdapter", "TerminalBenchAdapter", "load_tasks"]
