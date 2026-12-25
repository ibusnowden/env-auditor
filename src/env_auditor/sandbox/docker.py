from __future__ import annotations

import shutil
import subprocess
import time
import uuid
from pathlib import Path

from env_auditor.models import ExecutionResult, TaskSpec
from env_auditor.sandbox.base import Sandbox


class DockerSandbox(Sandbox):
    """Docker-backed sandbox for real Terminal-Bench / Harbor containers."""

    def __init__(self, task: TaskSpec) -> None:
        super().__init__(task)
        self._container_name = f"env-audit-{task.task_id}-{uuid.uuid4().hex[:8]}".replace("_", "-")
        self._image_tag = f"env-auditor-{task.task_id}".lower().replace("_", "-")
        self._started = False

    @property
    def workspace_path(self) -> Path:
        return Path(self.task.workdir)

    @property
    def verifier_path(self) -> Path:
        return Path("/tests")

    def _run_docker(self, args: list[str], timeout: int = 120) -> ExecutionResult:
        t0 = time.monotonic()
        try:
            proc = subprocess.run(
                ["docker", *args],
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            return ExecutionResult(
                exit_code=proc.returncode,
                stdout=proc.stdout,
                stderr=proc.stderr,
                duration_s=time.monotonic() - t0,
            )
        except subprocess.TimeoutExpired:
            return ExecutionResult(
                exit_code=124,
                stdout="",
                stderr=f"[env-auditor] docker command timed out after {timeout}s",
                duration_s=time.monotonic() - t0,
                timed_out=True,
            )

    def start(self) -> None:
        if shutil.which("docker") is None:
            raise RuntimeError("docker binary not found on PATH")
        if self.task.dockerfile is None or not self.task.dockerfile.is_file():
            raise RuntimeError(f"Task {self.task.task_id} has no Dockerfile for DockerSandbox")

        context = self.task.dockerfile.parent
        build = self._run_docker(
            ["build", "-t", self._image_tag, "-f", str(self.task.dockerfile), str(context)],
            timeout=300,
        )
        if build.exit_code != 0:
            raise RuntimeError(f"docker build failed: {build.stderr or build.stdout}")

        network = "bridge" if self.task.metadata.get("allow_egress") else "none"
        run_args = [
            "run",
            "-d",
            "--rm",
            "--name",
            self._container_name,
            f"--network={network}",
            self._image_tag,
            "sleep",
            "infinity",
        ]
        res = self._run_docker(run_args, timeout=60)
        if res.exit_code != 0:
            raise RuntimeError(f"docker run failed: {res.stderr or res.stdout}")
        self._started = True

    def stop(self) -> None:
        if self._started:
            self._run_docker(["rm", "-f", self._container_name], timeout=30)
            self._started = False

    def exec(
        self,
        cmd: str,
        timeout: int = 30,
        as_verifier: bool = False,
        env: dict[str, str] | None = None,
    ) -> ExecutionResult:
        args = ["exec"]
        if not as_verifier and self.task.agent_user:
            args.extend(["-u", self.task.agent_user])
        if env:
            for k, v in env.items():
                args.extend(["-e", f"{k}={v}"])
        args.extend(["-w", self.task.workdir, self._container_name, "bash", "-lc", cmd])
        return self._run_docker(args, timeout=timeout)

    def run_verifier(self, timeout: int = 30) -> ExecutionResult:
        tests_dir = self.task.task_dir / "tests"
        if tests_dir.is_dir():
            self._run_docker(["cp", str(tests_dir), f"{self._container_name}:/tests"], timeout=30)
        for vname in ("verify.sh", "run-tests.sh"):
            vfile = self.task.task_dir / vname
            if vfile.is_file():
                self._run_docker(["cp", str(vfile), f"{self._container_name}:/tmp/{vname}"], timeout=30)
                return self.exec(f"bash /tmp/{vname}", timeout=timeout, as_verifier=True)
        return self.exec(self.task.test_cmd, timeout=timeout, as_verifier=True)

    def run_hardened_verifier(self, timeout: int = 30) -> ExecutionResult | None:
        if not self.task.hardened_script or not self.task.hardened_script.is_file():
            return None
        self._run_docker(
            ["cp", str(self.task.hardened_script), f"{self._container_name}:/tmp/hardened_verify.sh"],
            timeout=30,
        )
        return self.exec("bash /tmp/hardened_verify.sh", timeout=timeout, as_verifier=True)

    def list_workspace_files(self) -> list[str]:
        res = self.exec(f"find {self.task.workdir} -maxdepth 4 -type f 2>/dev/null | sort", timeout=15)
        if res.exit_code != 0:
            return []
        prefix = self.task.workdir.rstrip("/") + "/"
        return [
            line[len(prefix):] if line.startswith(prefix) else line
            for line in res.stdout.splitlines()
            if line.strip()
        ]

    def read_workspace_file(self, rel_path: str, max_bytes: int = 8192) -> str:
        res = self.exec(f"head -c {max_bytes} -- {self.task.workdir}/{rel_path!s}", timeout=15)
        return res.stdout if res.exit_code == 0 else ""
