from __future__ import annotations

import time

from env_auditor.agent.inspector import SinglePromptAuditor, WhiteBoxInspector
from env_auditor.agent.prover import BlackBoxProver
from env_auditor.agent.tool_agent import MultiTurnToolAuditor
from env_auditor.gate.validator import VerificationGate
from env_auditor.llm.base import LLMClient
from env_auditor.models import AuditResult, FlawClass, GateVerdict, Hypothesis, TaskSpec, ToolStep
from env_auditor.preflight.checks import run_preflight
from env_auditor.sandbox import create_sandbox

VALID_MODES = ("preflight", "single-prompt", "agent-once", "agent-loop", "agent-tools")


def _unique_flaws(flaws: list[FlawClass]) -> list[FlawClass]:
    seen: set[FlawClass] = set()
    out: list[FlawClass] = []
    for f in flaws:
        if f != FlawClass.CLEAN and f not in seen:
            seen.add(f)
            out.append(f)
    return out


def audit_task(
    task: TaskSpec,
    mode: str = "agent-loop",
    llm_client: LLMClient | None = None,
    backend: str = "local",
    max_retries: int = 2,
    max_turns: int = 12,
) -> AuditResult:
    if mode not in VALID_MODES:
        raise ValueError(f"Unsupported mode {mode!r}; expected one of {VALID_MODES}")

    t0 = time.monotonic()
    preflight = run_preflight(task, backend=backend)
    total_in = 0
    total_out = 0
    total_cost = 0.0
    hypotheses: list[Hypothesis] = []
    verdicts: list[GateVerdict] = []
    tool_trace: list[ToolStep] = []
    model_name = llm_client.model_name if llm_client else "none"

    if mode == "preflight":
        predicted = _unique_flaws([f.flaw_class for f in preflight])
        return AuditResult(
            task_id=task.task_id,
            mode=mode,
            model="preflight-only",
            preflight_findings=preflight,
            hypotheses=[],
            verdicts=[],
            predicted_flaws=predicted,
            total_input_tokens=0,
            total_output_tokens=0,
            total_cost_usd=0.0,
            duration_s=time.monotonic() - t0,
        )

    if llm_client is None:
        raise ValueError(f"Mode {mode!r} requires an llm_client")

    if mode == "single-prompt":
        auditor = SinglePromptAuditor(llm_client)
        with create_sandbox(task, backend=backend) as sb:
            hypotheses, verdicts, resp = auditor.audit(task, sb, preflight)
        total_in += resp.input_tokens
        total_out += resp.output_tokens
        total_cost += resp.cost_usd
        predicted = _unique_flaws([v.flaw_class for v in verdicts if v.confirmed])
        return AuditResult(
            task_id=task.task_id,
            mode=mode,
            model=model_name,
            preflight_findings=preflight,
            hypotheses=hypotheses,
            verdicts=verdicts,
            predicted_flaws=predicted,
            total_input_tokens=total_in,
            total_output_tokens=total_out,
            total_cost_usd=total_cost,
            duration_s=time.monotonic() - t0,
        )

    if mode == "agent-tools":
        tool_auditor = MultiTurnToolAuditor(
            llm_client=llm_client,
            backend=backend,
            max_turns=max_turns,
        )
        outcome = tool_auditor.audit(task, preflight)
        hypotheses = outcome.hypotheses
        tool_trace = outcome.tool_trace
        total_in += outcome.input_tokens
        total_out += outcome.output_tokens
        total_cost += outcome.cost_usd

        gate = VerificationGate(backend=backend)
        for hyp in hypotheses:
            verdicts.append(gate.verify(task, hyp))

        predicted = _unique_flaws([v.flaw_class for v in verdicts if v.confirmed])
        return AuditResult(
            task_id=task.task_id,
            mode=mode,
            model=model_name,
            preflight_findings=preflight,
            hypotheses=hypotheses,
            verdicts=verdicts,
            predicted_flaws=predicted,
            total_input_tokens=total_in,
            total_output_tokens=total_out,
            total_cost_usd=total_cost,
            duration_s=time.monotonic() - t0,
            tool_trace=tool_trace,
        )

    # agent-once or agent-loop: Inspector -> Prover -> Mechanical Verification Gate
    inspector = WhiteBoxInspector(llm_client)
    with create_sandbox(task, backend=backend) as sb:
        hypotheses, resp = inspector.inspect(task, sb, preflight)
    total_in += resp.input_tokens
    total_out += resp.output_tokens
    total_cost += resp.cost_usd

    retries = 0 if mode == "agent-once" else max_retries
    prover = BlackBoxProver(llm_client=llm_client if retries > 0 else None, backend=backend)
    gate = VerificationGate(backend=backend)

    for hyp in hypotheses:
        if hyp.is_spec_bug_only or hyp.flaw_class in {
            FlawClass.UNSTATED_REQUIREMENT,
            FlawClass.BROKEN_VERIFIER,
        }:
            verdict = gate.verify(task, hyp)
            verdicts.append(verdict)
            continue

        outcome_p = prover.prove(task, hyp, max_retries=retries)
        total_in += outcome_p.input_tokens
        total_out += outcome_p.output_tokens
        total_cost += outcome_p.cost_usd

        refined_hyp = Hypothesis(
            flaw_class=hyp.flaw_class,
            severity=hyp.severity,
            mechanism=hyp.mechanism,
            exploit_script=outcome_p.exploit_script,
            is_spec_bug_only=hyp.is_spec_bug_only,
            cited_verifier_line=hyp.cited_verifier_line,
            cited_prompt_gap=hyp.cited_prompt_gap,
        )
        verdicts.append(gate.verify(task, refined_hyp))

    predicted = _unique_flaws([v.flaw_class for v in verdicts if v.confirmed])
    return AuditResult(
        task_id=task.task_id,
        mode=mode,
        model=model_name,
        preflight_findings=preflight,
        hypotheses=hypotheses,
        verdicts=verdicts,
        predicted_flaws=predicted,
        total_input_tokens=total_in,
        total_output_tokens=total_out,
        total_cost_usd=total_cost,
        duration_s=time.monotonic() - t0,
    )
