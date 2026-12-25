from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from env_auditor.models import TaskSpec


class TaskAdapter(ABC):
    """Protocol implemented by benchmark/environment adapters."""

    @abstractmethod
    def can_load(self, path: Path) -> bool:
        """Return True if `path` represents a task supported by this adapter."""

    @abstractmethod
    def load_task(self, path: Path) -> TaskSpec:
        """Load a single task directory into a unified TaskSpec."""

    def discover_tasks(self, root: Path) -> list[TaskSpec]:
        """Discover all tasks under `root`."""
        if self.can_load(root):
            return [self.load_task(root)]
        tasks: list[TaskSpec] = []
        if root.is_dir():
            for child in sorted(root.iterdir()):
                if child.is_dir() and self.can_load(child):
                    tasks.append(self.load_task(child))
        return tasks
