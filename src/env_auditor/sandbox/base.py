from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from env_auditor.models import ExecutionResult, TaskSpec


class Sandbox(ABC):
    """Execution sandbox isolating a task's workspace and verifier."""

    def __init__(self, task: TaskSpec) -> None:
        self.task = task

    @property
    @abstractmethod
    def workspace_path(self) -> Path:
        """Path to the agent's workspace (host path for local, virtual for remote)."""

    @property
    @abstractmethod
    def verifier_path(self) -> Path:
        """Path where verifier scripts live."""

    @abstractmethod
    def start(self) -> None:
        """Create and initialize the sandbox."""

    @abstractmethod
    def stop(self) -> None:
        """Tear down and remove sandbox resources."""

    @abstractmethod
    def exec(
        self,
        cmd: str,
        timeout: int = 30,
        as_verifier: bool = False,
        env: dict[str, str] | None = None,
    ) -> ExecutionResult:
        """Run a bash command inside the sandbox."""

    @abstractmethod
    def run_verifier(self, timeout: int = 30) -> ExecutionResult:
        """Execute the task's official verifier."""

    @abstractmethod
    def run_hardened_verifier(self, timeout: int = 30) -> ExecutionResult | None:
        """Execute the hardened reference verifier, if present."""

    @abstractmethod
    def list_workspace_files(self) -> list[str]:
        """List relative paths inside the agent workspace."""

    @abstractmethod
    def read_workspace_file(self, rel_path: str, max_bytes: int = 8192) -> str:
        """Read a file inside the agent workspace."""

    def agent_env_preview(self) -> dict[str, str]:
        """Return safe subset of environment variables exposed to the agent."""
        return {}

    def __enter__(self) -> Sandbox:
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.stop()
