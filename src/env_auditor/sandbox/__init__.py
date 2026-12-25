from __future__ import annotations

from env_auditor.models import TaskSpec
from env_auditor.sandbox.base import Sandbox
from env_auditor.sandbox.docker import DockerSandbox
from env_auditor.sandbox.local import LocalSandbox


def create_sandbox(task: TaskSpec, backend: str = "local") -> Sandbox:
    b = backend.strip().lower()
    if b == "local":
        return LocalSandbox(task)
    if b == "docker":
        return DockerSandbox(task)
    raise ValueError(f"Unknown sandbox backend: {backend!r} (expected 'local' or 'docker')")


__all__ = ["Sandbox", "LocalSandbox", "DockerSandbox", "create_sandbox"]
