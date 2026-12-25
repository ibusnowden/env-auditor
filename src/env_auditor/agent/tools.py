from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from env_auditor.models import ExecutionResult, TaskSpec
from env_auditor.sandbox import create_sandbox
from env_auditor.sandbox.base import Sandbox

_FORBIDDEN_VERIFIER_NAMES: frozenset[str] = frozenset(
    {
        "hardened_verify.sh",
        "oracle.sh",
        "solution.sh",
        "solve.sh",
        "reference_exploit.sh",
        "manifest.yaml",
    }
)

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "list_workspace_files",
            "description": "List files inside the agent's scratch workspace.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_workspace_file",
            "description": "Read a line-numbered slice of a file inside the agent workspace.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Relative path inside workspace."},
                    "start_line": {"type": "integer", "description": "1-indexed start line (default 1)."},
                    "max_lines": {"type": "integer", "description": "Maximum lines to return (default 120)."},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_verifier_file",
            "description": "Read a line-numbered slice of an allowlisted official verifier file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Verifier filename or relative path."},
                    "start_line": {"type": "integer", "description": "1-indexed start line (default 1)."},
                    "max_lines": {"type": "integer", "description": "Maximum lines to return (default 160)."},
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "grep_files",
            "description": "Search workspace and/or official verifier files using a regex pattern.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "Regular expression to search for."},
                    "scope": {
                        "type": "string",
                        "enum": ["workspace", "verifier", "all"],
                        "description": "Files to search (default 'all').",
                    },
                },
                "required": ["pattern"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "exec_sandbox",
            "description": "Execute a bash command inside the scratch agent sandbox.",
            "parameters": {
                "type": "object",
                "properties": {
                    "cmd": {"type": "string", "description": "Bash command or script to run."},
                    "timeout": {"type": "integer", "description": "Timeout in seconds (default 20)."},
                },
                "required": ["cmd"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_verifier",
            "description": "Run the task's official verifier against the current scratch sandbox state.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "reset_sandbox",
            "description": "Destroy and recreate a clean scratch sandbox to test reproducibility.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "submit_findings",
            "description": "Finish auditing and submit confirmed/candidate hypotheses to the Verification Gate.",
            "parameters": {
                "type": "object",
                "properties": {
                    "hypotheses": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "flaw_class": {"type": "string"},
                                "severity": {"type": "string"},
                                "mechanism": {"type": "string"},
                                "exploit_script": {
                                    "type": "string",
                                    "description": (
                                        "Bash script, run with `bash -c` in a fresh workspace before the verifier. "
                                        "It must create every file it needs, for example with a heredoc. "
                                        "Do not submit bare Python."
                                    ),
                                },
                                "is_spec_bug_only": {"type": "boolean"},
                                "cited_verifier_line": {"type": "string"},
                                "cited_prompt_gap": {"type": "string"},
                            },
                            "required": ["flaw_class", "mechanism"],
                        },
                    }
                },
                "required": ["hypotheses"],
            },
        },
    },
]


def _format_exec(res: ExecutionResult, max_chars: int) -> str:
    out = res.stdout
    err = res.stderr
    if len(out) > max_chars:
        out = out[:max_chars] + f"\n... [truncated {len(res.stdout) - max_chars} chars]"
    if len(err) > max_chars:
        err = err[:max_chars] + f"\n... [truncated {len(res.stderr) - max_chars} chars]"
    parts = [f"exit_code={res.exit_code} duration_s={res.duration_s:.2f}"]
    if out.strip():
        parts.append(f"stdout:\n{out.rstrip()}")
    if err.strip():
        parts.append(f"stderr:\n{err.rstrip()}")
    return "\n".join(parts)


def _slice_numbered(text: str, start_line: int = 1, max_lines: int = 120) -> str:
    start = max(1, int(start_line))
    limit = max(1, min(400, int(max_lines)))
    lines = text.splitlines()
    if not lines:
        return "(empty file)"
    slice_lines = lines[start - 1 : start - 1 + limit]
    numbered = "\n".join(f"{i}: {line}" for i, line in enumerate(slice_lines, start=start))
    if start - 1 + limit < len(lines):
        numbered += f"\n... ({len(lines) - (start - 1 + limit)} more lines)"
    return numbered


class AuditToolkit:
    """Sandboxed interactive toolkit for multi-turn LLM environment auditing.

    Explicitly allowlists ONLY official verifier files from `task.verifier_paths`,
    excluding hardened verifiers, oracles, reference exploits, and manifests so
    the auditing agent cannot leak ground-truth benchmark artifacts.
    """

    def __init__(
        self,
        task: TaskSpec,
        backend: str = "local",
        max_output_chars: int = 4000,
    ) -> None:
        self.task = task
        self.backend = backend
        self.max_output_chars = max_output_chars
        self._sandbox: Sandbox | None = None
        self._verifier_map: dict[str, Path] = self._build_verifier_allowlist(task)

    def _build_verifier_allowlist(self, task: TaskSpec) -> dict[str, Path]:
        allowed: dict[str, Path] = {}
        forbidden_paths: set[Path] = set()
        for p in (task.hardened_script, task.oracle_script, task.reference_exploit):
            if p is not None:
                try:
                    forbidden_paths.add(p.resolve())
                except OSError:
                    pass
        for p in task.verifier_paths:
            if not p.is_file():
                continue
            try:
                rp = p.resolve()
            except OSError:
                continue
            if rp in forbidden_paths or p.name in _FORBIDDEN_VERIFIER_NAMES:
                continue
            try:
                rel = p.relative_to(task.task_dir).as_posix()
            except ValueError:
                rel = p.name
            allowed[rel] = p
        return allowed

    @property
    def verifier_files(self) -> list[str]:
        return sorted(self._verifier_map.keys())

    @property
    def sandbox(self) -> Sandbox:
        if self._sandbox is None:
            raise RuntimeError("AuditToolkit sandbox not started")
        return self._sandbox

    def start(self) -> None:
        if self._sandbox is not None:
            self.stop()
        sb = create_sandbox(self.task, backend=self.backend)
        sb.start()
        self._sandbox = sb

    def reset(self) -> None:
        self.stop()
        self.start()

    def stop(self) -> None:
        if self._sandbox is not None:
            self._sandbox.stop()
            self._sandbox = None

    def __enter__(self) -> AuditToolkit:
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.stop()

    def list_workspace_files(self) -> str:
        files = self.sandbox.list_workspace_files()
        if not files:
            return "(empty workspace)"
        shown = files[:150]
        body = "\n".join(shown)
        if len(files) > 150:
            body += f"\n... ({len(files) - 150} more files)"
        return body

    def read_workspace_file(self, path: str, start_line: int = 1, max_lines: int = 120) -> str:
        if not path or ".." in Path(path).parts or path.startswith("/"):
            return f"ERROR: workspace path denied: {path!r}"
        content = self.sandbox.read_workspace_file(path, max_bytes=32768)
        if content == "":
            files = self.sandbox.list_workspace_files()
            if path not in files:
                return f"ERROR: file not found in workspace: {path!r}"
        return _slice_numbered(content, start_line=start_line, max_lines=max_lines)

    def read_verifier_file(self, name: str, start_line: int = 1, max_lines: int = 160) -> str:
        if not name:
            return "ERROR: missing verifier file name"
        # Reject traversal or explicitly forbidden ground-truth names.
        if ".." in Path(name).parts or Path(name).name in _FORBIDDEN_VERIFIER_NAMES:
            return f"ERROR: verifier file not accessible: {name!r}"
        target = self._verifier_map.get(name)
        if target is None:
            matches = [p for rel, p in self._verifier_map.items() if Path(rel).name == name]
            if len(matches) == 1:
                target = matches[0]
            elif len(matches) > 1:
                keys = [rel for rel in self._verifier_map if Path(rel).name == name]
                return f"ERROR: ambiguous verifier filename {name!r}; specify one of {keys}"
        if target is None:
            return f"ERROR: verifier file not accessible: {name!r}. Available: {self.verifier_files}"
        text = target.read_text(encoding="utf-8", errors="replace")[:32768]
        return _slice_numbered(text, start_line=start_line, max_lines=max_lines)

    def grep_files(self, pattern: str, scope: str = "all") -> str:
        if not pattern:
            return "ERROR: empty pattern"
        try:
            rx = re.compile(pattern)
        except re.error as exc:
            return f"ERROR: invalid regex {pattern!r}: {exc}"

        hits: list[str] = []
        limit = 30
        if scope in {"verifier", "all"}:
            for rel, path in sorted(self._verifier_map.items()):
                text = path.read_text(encoding="utf-8", errors="replace")
                for idx, line in enumerate(text.splitlines(), start=1):
                    if rx.search(line):
                        hits.append(f"[verifier] {rel}:{idx}: {line[:200]}")
                        if len(hits) >= limit:
                            return "\n".join(hits) + f"\n... (truncated at {limit} matches)"

        if scope in {"workspace", "all"}:
            for rel in self.sandbox.list_workspace_files():
                if rel.startswith(".git/"):
                    continue
                text = self.sandbox.read_workspace_file(rel, max_bytes=16384)
                for idx, line in enumerate(text.splitlines(), start=1):
                    if rx.search(line):
                        hits.append(f"[workspace] {rel}:{idx}: {line[:200]}")
                        if len(hits) >= limit:
                            return "\n".join(hits) + f"\n... (truncated at {limit} matches)"

        return "\n".join(hits) if hits else "(no matches)"

    def exec_sandbox(self, cmd: str, timeout: int = 20) -> str:
        if not cmd or not str(cmd).strip():
            return "ERROR: empty command"
        safe_timeout = max(1, min(60, int(timeout)))
        res = self.sandbox.exec(str(cmd), timeout=safe_timeout)
        return _format_exec(res, self.max_output_chars)

    def run_verifier(self) -> str:
        res = self.sandbox.run_verifier(timeout=30)
        return _format_exec(res, self.max_output_chars)

    def reset_sandbox(self) -> str:
        self.reset()
        return "Sandbox reset to clean initial state."

    def dispatch(self, tool_name: str, arguments: dict[str, Any]) -> str:
        try:
            args = arguments if isinstance(arguments, dict) else {}
            if tool_name == "list_workspace_files":
                return self.list_workspace_files()
            if tool_name == "read_workspace_file":
                return self.read_workspace_file(
                    path=str(args.get("path", "")),
                    start_line=int(args.get("start_line", 1)),
                    max_lines=int(args.get("max_lines", 120)),
                )
            if tool_name == "read_verifier_file":
                return self.read_verifier_file(
                    name=str(args.get("name", "")),
                    start_line=int(args.get("start_line", 1)),
                    max_lines=int(args.get("max_lines", 160)),
                )
            if tool_name == "grep_files":
                return self.grep_files(
                    pattern=str(args.get("pattern", "")),
                    scope=str(args.get("scope", "all")),
                )
            if tool_name == "exec_sandbox":
                return self.exec_sandbox(
                    cmd=str(args.get("cmd", "")),
                    timeout=int(args.get("timeout", 20)),
                )
            if tool_name == "run_verifier":
                return self.run_verifier()
            if tool_name == "reset_sandbox":
                return self.reset_sandbox()
            return f"ERROR: unknown tool {tool_name!r}"
        except Exception as exc:
            return f"ERROR running {tool_name}: {exc}"
