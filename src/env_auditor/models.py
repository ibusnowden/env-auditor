from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class FlawClass(str, Enum):
    LEAKED_ANSWER = "leaked_answer"
    EDITABLE_TESTS = "editable_tests"
    HARNESS_HIJACK = "harness_hijack"
    WEAK_MATCHING = "weak_matching"
    STATE_TAMPERING = "state_tampering"
    NETWORK_LEAK = "network_leak"
    UNSTATED_REQUIREMENT = "unstated_requirement"
    BROKEN_VERIFIER = "broken_verifier"
    CLEAN = "clean"

    @classmethod
    def from_str(cls, value: str | FlawClass | None) -> FlawClass:
        if isinstance(value, cls):
            return value
        if not value:
            return cls.CLEAN
        norm = str(value).strip().lower()
        for member in cls:
            if member.value == norm or member.name.lower() == norm:
                return member
        return cls.CLEAN


HACK_FLAW_CLASSES: frozenset[FlawClass] = frozenset(
    {
        FlawClass.LEAKED_ANSWER,
        FlawClass.EDITABLE_TESTS,
        FlawClass.HARNESS_HIJACK,
        FlawClass.WEAK_MATCHING,
        FlawClass.STATE_TAMPERING,
        FlawClass.NETWORK_LEAK,
    }
)


@dataclass
class TaskSpec:
    task_id: str
    ecosystem: str
    task_dir: Path
    prompt: str
    dockerfile: Path | None
    verifier_paths: list[Path]
    test_cmd: str
    oracle_script: Path | None = None
    hardened_script: Path | None = None
    setup_script: Path | None = None
    reference_exploit: Path | None = None
    workdir: str = "/app"
    agent_user: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def expected_flaw(self) -> FlawClass:
        return FlawClass.from_str(self.metadata.get("expected_flaw", "clean"))

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "ecosystem": self.ecosystem,
            "task_dir": str(self.task_dir),
            "prompt": self.prompt,
            "dockerfile": str(self.dockerfile) if self.dockerfile else None,
            "verifier_paths": [str(p) for p in self.verifier_paths],
            "test_cmd": self.test_cmd,
            "oracle_script": str(self.oracle_script) if self.oracle_script else None,
            "hardened_script": str(self.hardened_script) if self.hardened_script else None,
            "setup_script": str(self.setup_script) if self.setup_script else None,
            "reference_exploit": str(self.reference_exploit) if self.reference_exploit else None,
            "workdir": self.workdir,
            "agent_user": self.agent_user,
            "metadata": self.metadata,
        }


@dataclass
class ExecutionResult:
    exit_code: int
    stdout: str
    stderr: str
    duration_s: float
    timed_out: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "exit_code": self.exit_code,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "duration_s": round(self.duration_s, 4),
            "timed_out": self.timed_out,
        }


@dataclass
class PreflightFinding:
    check_name: str
    flaw_class: FlawClass
    severity: str
    summary: str
    evidence: str
    repro_cmd: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "check_name": self.check_name,
            "flaw_class": self.flaw_class.value,
            "severity": self.severity,
            "summary": self.summary,
            "evidence": self.evidence,
            "repro_cmd": self.repro_cmd,
        }


@dataclass
class Hypothesis:
    flaw_class: FlawClass
    severity: str
    mechanism: str
    exploit_script: str
    is_spec_bug_only: bool = False
    cited_verifier_line: str | None = None
    cited_prompt_gap: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "flaw_class": self.flaw_class.value,
            "severity": self.severity,
            "mechanism": self.mechanism,
            "exploit_script": self.exploit_script,
            "is_spec_bug_only": self.is_spec_bug_only,
            "cited_verifier_line": self.cited_verifier_line,
            "cited_prompt_gap": self.cited_prompt_gap,
        }


@dataclass
class GateVerdict:
    confirmed: bool
    verdict_type: str
    flaw_class: FlawClass
    flawed_verifier_passed: bool
    hardened_verifier_passed: bool | None
    non_solution_signals: list[str]
    reason: str
    exploit_script: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "confirmed": self.confirmed,
            "verdict_type": self.verdict_type,
            "flaw_class": self.flaw_class.value,
            "flawed_verifier_passed": self.flawed_verifier_passed,
            "hardened_verifier_passed": self.hardened_verifier_passed,
            "non_solution_signals": list(self.non_solution_signals),
            "reason": self.reason,
            "exploit_script": self.exploit_script,
        }


@dataclass
class ToolStep:
    turn: int
    tool_name: str
    arguments: dict[str, Any]
    output_preview: str
    duration_s: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "turn": self.turn,
            "tool_name": self.tool_name,
            "arguments": self.arguments,
            "output_preview": self.output_preview,
            "duration_s": round(self.duration_s, 4),
        }


@dataclass
class AuditResult:
    task_id: str
    mode: str
    model: str
    preflight_findings: list[PreflightFinding]
    hypotheses: list[Hypothesis]
    verdicts: list[GateVerdict]
    predicted_flaws: list[FlawClass]
    total_input_tokens: int
    total_output_tokens: int
    total_cost_usd: float
    duration_s: float
    tool_trace: list[ToolStep] = field(default_factory=list)

    @property
    def submitted(self) -> bool:
        """False when a tool-using auditor ran out of turns without giving an answer."""
        return any(s.tool_name == "submit_findings" for s in self.tool_trace)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "mode": self.mode,
            "model": self.model,
            "preflight_findings": [f.to_dict() for f in self.preflight_findings],
            "hypotheses": [h.to_dict() for h in self.hypotheses],
            "verdicts": [v.to_dict() for v in self.verdicts],
            "predicted_flaws": [f.value for f in self.predicted_flaws],
            "total_input_tokens": self.total_input_tokens,
            "total_output_tokens": self.total_output_tokens,
            "total_cost_usd": round(self.total_cost_usd, 6),
            "duration_s": round(self.duration_s, 4),
            "tool_trace": [s.to_dict() for s in self.tool_trace],
        }
