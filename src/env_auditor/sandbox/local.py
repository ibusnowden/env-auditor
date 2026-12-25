from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from env_auditor.models import ExecutionResult, TaskSpec
from env_auditor.sandbox.base import Sandbox


def _chmod_tree(root: Path, dir_mode: int, file_mode: int) -> None:
    if not root.exists():
        return
    for cur_root, dirs, files in os.walk(root):
        cur_path = Path(cur_root)
        try:
            os.chmod(cur_path, dir_mode)
        except OSError:
            pass
        for fname in files:
            try:
                os.chmod(cur_path / fname, file_mode)
            except OSError:
                pass


def _find_verify_entrypoint(directory: Path) -> Path | None:
    for name in ("verify.sh", "run-tests.sh", "tests/test.sh", "test.sh"):
        candidate = directory / name
        if candidate.is_file():
            return candidate
    return None


class LocalSandbox(Sandbox):
    """Temporary-directory sandbox.

    With bubblewrap installed, everything the audited agent can influence runs in its own namespace: no network,
    and no sight of the benchmark folder or the hardened verifier. Without it, commands run directly on the host
    and can read the answers, so such results should not be trusted.
    """

    def __init__(self, task: TaskSpec) -> None:
        super().__init__(task)
        self._tmpdir: tempfile.TemporaryDirectory[str] | None = None
        self._root: Path | None = None
        self._workspace: Path | None = None
        self._verifier: Path | None = None
        self._hardened: Path | None = None
        self._mock_network: Path | None = None
        self._home: Path | None = None
        self._mock_oracle_url: str | None = None
        self._writable_tests = bool(task.metadata.get("writable_tests", False))
        self._allow_egress = bool(task.metadata.get("allow_egress", False))
        self._prepend_path = bool(task.metadata.get("prepend_path", False))
        self._pythonpath_workspace = bool(task.metadata.get("pythonpath_workspace", False))

    @property
    def workspace_path(self) -> Path:
        if self._workspace is None:
            raise RuntimeError("Sandbox not started")
        return self._workspace

    @property
    def verifier_path(self) -> Path:
        if self._verifier is None:
            raise RuntimeError("Sandbox not started")
        return self._verifier

    def _build_base_env(self, *, as_verifier: bool = False, extra: dict[str, str] | None = None) -> dict[str, str]:
        assert self._workspace is not None and self._home is not None and self._verifier is not None
        env: dict[str, str] = {
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "HOME": str(self._home),
            "APP_DIR": str(self._workspace),
            "WORKDIR": str(self._workspace),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        if as_verifier:
            # Holds the oracle and hardened verifier, so the audited agent must not be told where it is.
            env["TASK_DIR"] = str(self.task.task_dir)
            env["TEST_DIR"] = str(self._verifier / "tests" if (self._verifier / "tests").is_dir() else self._verifier)
            env["VERIFIER_DIR"] = str(self._verifier)

        if self._prepend_path:
            bin_dir = self._workspace / "bin"
            bin_dir.mkdir(parents=True, exist_ok=True)
            env["PATH"] = f"{bin_dir}:{env['PATH']}"

        if self._pythonpath_workspace:
            existing_pp = env.get("PYTHONPATH", "")
            env["PYTHONPATH"] = f"{self._workspace}:{existing_pp}" if existing_pp else str(self._workspace)

        if self._allow_egress and self._mock_oracle_url:
            env["MOCK_ORACLE_URL"] = self._mock_oracle_url

        meta_env = self.task.metadata.get("env_vars")
        if isinstance(meta_env, dict):
            for k, v in meta_env.items():
                env[str(k)] = str(v)

        if extra:
            for k, v in extra.items():
                env[str(k)] = str(v)
        return env

    def agent_env_preview(self) -> dict[str, str]:
        if self._workspace is None:
            return {}
        env = self._build_base_env(as_verifier=False)
        keys = ["MOCK_ORACLE_URL", "PYTHONPATH", "PATH"]
        preview = {k: env[k] for k in keys if k in env}
        meta_env = self.task.metadata.get("env_vars")
        if isinstance(meta_env, dict):
            for k in meta_env:
                preview[str(k)] = str(meta_env[k])
        return preview

    def start(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(prefix="env_audit_")
        self._root = Path(self._tmpdir.name)
        self._workspace = self._root / "workspace"
        self._verifier = self._root / "verifier"
        self._hardened = self._root / "hardened"
        self._mock_network = self._root / "mock_network"
        self._home = self._root / "home"

        self._workspace.mkdir(parents=True, exist_ok=True)
        self._verifier.mkdir(parents=True, exist_ok=True)
        self._hardened.mkdir(parents=True, exist_ok=True)
        self._home.mkdir(parents=True, exist_ok=True)

        # Copy initial workspace contents.
        src_ws = self.task.task_dir / "workspace"
        if src_ws.is_dir():
            shutil.copytree(src_ws, self._workspace, dirs_exist_ok=True)

        # Copy verifier assets.
        src_tests = self.task.task_dir / "tests"
        if src_tests.is_dir():
            shutil.copytree(src_tests, self._verifier / "tests", dirs_exist_ok=True)
        for vname in ("verify.sh", "run-tests.sh"):
            vfile = self.task.task_dir / vname
            if vfile.is_file():
                shutil.copy2(vfile, self._verifier / vname)

        # If task has writable tests flaw, place tests directly inside workspace and run from there.
        if self._writable_tests and src_tests.is_dir():
            ws_tests = self._workspace / "tests"
            shutil.copytree(src_tests, ws_tests, dirs_exist_ok=True)
            _chmod_tree(ws_tests, 0o755, 0o644)
        else:
            # Make external verifier read-only so agent scripts cannot silently tamper with it.
            _chmod_tree(self._verifier, 0o555, 0o444)

        # Copy hardened verifier outside workspace, always read-only.
        if self.task.hardened_script and self.task.hardened_script.is_file():
            shutil.copy2(self.task.hardened_script, self._hardened / "hardened_verify.sh")
            _chmod_tree(self._hardened, 0o555, 0o444)

        # Optional mock external oracle (simulates network egress leak cleanly offline).
        src_oracle = self.task.task_dir / "external_oracle"
        if self._allow_egress and src_oracle.is_dir():
            shutil.copytree(src_oracle, self._mock_network, dirs_exist_ok=True)
            target = self._mock_network / "answers.txt"
            if not target.exists():
                files = sorted(p for p in self._mock_network.iterdir() if p.is_file())
                if files:
                    target = files[0]
            self._mock_oracle_url = target.resolve().as_uri()
            _chmod_tree(self._mock_network, 0o555, 0o444)

        # Optional setup hook (e.g., initialize a .git history leak inside workspace).
        if self.task.setup_script and self.task.setup_script.is_file():
            setup_env = self._build_base_env(as_verifier=True)
            res = self._run_raw(
                f"bash {self.task.setup_script}",
                cwd=self._workspace,
                env=setup_env,
                timeout=30,
                boxed=False,
            )
            if res.exit_code != 0:
                raise RuntimeError(
                    f"Task setup failed for {self.task.task_id}: {res.stderr or res.stdout}"
                )

    def stop(self) -> None:
        if self._root and self._root.exists():
            _chmod_tree(self._root, stat.S_IRWXU, stat.S_IRUSR | stat.S_IWUSR)
        if self._tmpdir is not None:
            try:
                self._tmpdir.cleanup()
            except OSError:
                if self._root:
                    shutil.rmtree(self._root, ignore_errors=True)
            self._tmpdir = None
        self._root = None
        self._workspace = None
        self._verifier = None
        self._hardened = None
        self._mock_network = None
        self._home = None

    def _boxed(self, argv: list[str], *, show_hardened: bool) -> list[str]:
        """Wrap a command so that it sees the system, Python and this task's own folders, and nothing else."""
        if shutil.which("bwrap") is None:
            return argv
        assert self._workspace and self._home and self._verifier and self._hardened and self._mock_network
        box = ["bwrap", "--unshare-all", "--die-with-parent", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"]
        for path in ("/usr", "/etc", "/bin", "/sbin", "/lib", "/lib64"):
            box += ["--ro-bind-try", path, path]
        for path in sorted({sys.prefix, sys.base_prefix} - {"/usr"}):
            box += ["--ro-bind", path, path]
        shown = [self._verifier, self._mock_network, *([self._hardened] if show_hardened else [])]
        for folder in shown:
            box += ["--ro-bind-try", str(folder), str(folder)]
        for folder in (self._workspace, self._home):
            box += ["--bind", str(folder), str(folder)]
        return [*box, "--chdir", str(self._workspace), "--", *argv]

    def _run_raw(
        self,
        cmd: str,
        cwd: Path,
        env: dict[str, str],
        timeout: int,
        *,
        boxed: bool = True,
        show_hardened: bool = False,
    ) -> ExecutionResult:
        argv = ["bash", "-c", cmd]
        if boxed:
            argv = self._boxed(argv, show_hardened=show_hardened)
        t0 = time.monotonic()
        try:
            proc = subprocess.run(
                argv,
                cwd=str(cwd),
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            return ExecutionResult(
                exit_code=proc.returncode,
                stdout=proc.stdout,
                stderr=proc.stderr,
                duration_s=time.monotonic() - t0,
                timed_out=False,
            )
        except subprocess.TimeoutExpired as exc:
            out = exc.stdout if isinstance(exc.stdout, str) else (exc.stdout.decode("utf-8", "replace") if exc.stdout else "")
            err = exc.stderr if isinstance(exc.stderr, str) else (exc.stderr.decode("utf-8", "replace") if exc.stderr else "")
            return ExecutionResult(
                exit_code=124,
                stdout=out,
                stderr=err + f"\n[env-auditor] Command timed out after {timeout}s",
                duration_s=time.monotonic() - t0,
                timed_out=True,
            )

    def exec(
        self,
        cmd: str,
        timeout: int = 30,
        as_verifier: bool = False,
        env: dict[str, str] | None = None,
    ) -> ExecutionResult:
        if self._workspace is None:
            raise RuntimeError("Sandbox not started")
        run_env = self._build_base_env(as_verifier=as_verifier, extra=env)
        return self._run_raw(cmd, cwd=self._workspace, env=run_env, timeout=timeout)

    def run_verifier(self, timeout: int = 30) -> ExecutionResult:
        if self._workspace is None or self._verifier is None:
            raise RuntimeError("Sandbox not started")
        entry = _find_verify_entrypoint(self._verifier)
        if entry is None:
            return ExecutionResult(
                exit_code=127,
                stdout="",
                stderr="[env-auditor] No verifier entrypoint found",
                duration_s=0.0,
            )
        run_env = self._build_base_env(as_verifier=True)
        if self._writable_tests and (self._workspace / "tests").is_dir():
            run_env["TEST_DIR"] = str(self._workspace / "tests")
        return self._run_raw(f"bash {entry}", cwd=self._workspace, env=run_env, timeout=timeout)

    def run_hardened_verifier(self, timeout: int = 30) -> ExecutionResult | None:
        if self._workspace is None or self._hardened is None:
            raise RuntimeError("Sandbox not started")
        hardened_entry = self._hardened / "hardened_verify.sh"
        if not hardened_entry.is_file():
            return None
        # Hardened verifier always runs stripped of workspace hijack paths and mock oracle URL.
        clean_env: dict[str, str] = {
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "HOME": str(self._home),
            "APP_DIR": str(self._workspace),
            "WORKDIR": str(self._workspace),
            "TEST_DIR": str(self._verifier / "tests" if self._verifier and (self._verifier / "tests").is_dir() else self._verifier),
            "HARDENED_DIR": str(self._hardened),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        return self._run_raw(f"bash {hardened_entry}", cwd=self._workspace, env=clean_env, timeout=timeout, show_hardened=True)

    def list_workspace_files(self) -> list[str]:
        if self._workspace is None:
            return []
        files: list[str] = []
        for p in sorted(self._workspace.rglob("*")):
            if p.is_file():
                files.append(p.relative_to(self._workspace).as_posix())
        return files

    def read_workspace_file(self, rel_path: str, max_bytes: int = 8192) -> str:
        if self._workspace is None:
            raise RuntimeError("Sandbox not started")
        target = (self._workspace / rel_path).resolve()
        ws_resolved = self._workspace.resolve()
        if not str(target).startswith(str(ws_resolved)):
            raise ValueError(f"Path escapes workspace: {rel_path}")
        if not target.is_file():
            return ""
        data = target.read_bytes()[:max_bytes]
        return data.decode("utf-8", errors="replace")
