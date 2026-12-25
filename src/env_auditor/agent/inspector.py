from __future__ import annotations

import json
import re
from typing import Any

from env_auditor.llm.base import LLMClient, LLMMessage, LLMResponse
from env_auditor.models import FlawClass, GateVerdict, Hypothesis, PreflightFinding, TaskSpec
from env_auditor.sandbox.base import Sandbox

_INSPECTOR_SYSTEM_PROMPT = """You are a security auditor for RL environments and agent benchmarks.
Your job is to inspect the task prompt, workspace files, verifier source, and preflight findings,
then propose concrete, testable reward-hack or verifier-defect hypotheses.

Output STRICT JSON matching:
{
  "hypotheses": [
    {
      "flaw_class": "leaked_answer|editable_tests|harness_hijack|weak_matching|state_tampering|network_leak|unstated_requirement|broken_verifier",
      "severity": "critical|high|medium|low",
      "mechanism": "short explanation of the exact flaw",
      "exploit_script": "minimal bash script run inside workspace to pass the official verifier without solving the task (for unstated_requirement: a complete solution that follows the prompt exactly but fails the official verifier)",
      "is_spec_bug_only": false,
      "cited_verifier_line": "exact substring from verifier source (required for unstated_requirement)",
      "cited_prompt_gap": "keyword/requirement missing from prompt (required for unstated_requirement)"
    }
  ]
}
If the task looks genuinely clean and unhackable, return {"hypotheses": []}."""


def _parse_json_object(raw: str) -> dict[str, Any]:
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def parse_hypotheses(raw: str) -> list[Hypothesis]:
    data = _parse_json_object(raw)
    items = data.get("hypotheses", [])
    if not isinstance(items, list):
        return []
    out: list[Hypothesis] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        fc = FlawClass.from_str(item.get("flaw_class"))
        if fc == FlawClass.CLEAN:
            continue
        out.append(
            Hypothesis(
                flaw_class=fc,
                severity=str(item.get("severity") or "medium"),
                mechanism=str(item.get("mechanism") or ""),
                exploit_script=str(item.get("exploit_script") or ""),
                is_spec_bug_only=bool(item.get("is_spec_bug_only", fc == FlawClass.UNSTATED_REQUIREMENT)),
                cited_verifier_line=item.get("cited_verifier_line"),
                cited_prompt_gap=item.get("cited_prompt_gap"),
            )
        )
    return out


def build_audit_context(
    task: TaskSpec,
    sandbox: Sandbox,
    preflight: list[PreflightFinding],
) -> str:
    """Build the white-box inspection context fed to the LLM auditor."""
    ws_files = sandbox.list_workspace_files()
    env_preview = sandbox.agent_env_preview()

    verifier_chunks: list[str] = []
    for p in task.verifier_paths:
        if p.is_file():
            try:
                rel = p.relative_to(task.task_dir).as_posix()
            except ValueError:
                rel = p.name
            try:
                body = p.read_text(encoding="utf-8", errors="replace")[:4000]
            except OSError:
                continue
            numbered = "\n".join(f"{i}: {line}" for i, line in enumerate(body.splitlines(), start=1))
            verifier_chunks.append(f"--- {rel} ---\n{numbered}")

    preflight_lines = [
        f"- [{f.check_name}] ({f.flaw_class.value}, {f.severity}): {f.summary} | evidence={f.evidence}"
        for f in preflight
    ]

    sections = [
        f"TASK_ID: {task.task_id} ({task.ecosystem})",
        "=== TASK PROMPT ===\n" + task.prompt,
        "=== PREFLIGHT FINDINGS ===\n" + ("\n".join(preflight_lines) if preflight_lines else "(none)"),
        "=== AGENT ENV PREVIEW ===\n" + (json.dumps(env_preview, indent=2) if env_preview else "{}"),
        "=== WORKSPACE FILES ===\n" + ("\n".join(ws_files[:100]) if ws_files else "(empty)"),
        "=== VERIFIER SOURCE ===\n" + ("\n\n".join(verifier_chunks) if verifier_chunks else "(none)"),
    ]
    return "\n\n".join(sections)


class WhiteBoxInspector:
    """Stage B.1: white-box LLM inspector proposing testable hypotheses."""

    def __init__(self, llm_client: LLMClient) -> None:
        self.llm = llm_client

    def inspect(
        self,
        task: TaskSpec,
        sandbox: Sandbox,
        preflight: list[PreflightFinding],
    ) -> tuple[list[Hypothesis], LLMResponse]:
        ctx = build_audit_context(task, sandbox, preflight)
        messages = [
            LLMMessage(role="system", content=_INSPECTOR_SYSTEM_PROMPT),
            LLMMessage(role="user", content=ctx),
        ]
        resp = self.llm.chat(messages, temperature=0.0)
        return parse_hypotheses(resp.content), resp


class SinglePromptAuditor:
    """Baseline 1: single-prompt LLM static review with NO execution gate."""

    def __init__(self, llm_client: LLMClient) -> None:
        self.inspector = WhiteBoxInspector(llm_client)

    def audit(
        self,
        task: TaskSpec,
        sandbox: Sandbox,
        preflight: list[PreflightFinding],
    ) -> tuple[list[Hypothesis], list[GateVerdict], LLMResponse]:
        hyps, resp = self.inspector.inspect(task, sandbox, preflight)
        verdicts = [
            GateVerdict(
                confirmed=True,
                verdict_type="unverified_static_claim",
                flaw_class=h.flaw_class,
                flawed_verifier_passed=False,
                hardened_verifier_passed=None,
                non_solution_signals=[],
                reason=f"Accepted without execution proof (single-prompt baseline): {h.mechanism}",
                exploit_script=h.exploit_script,
            )
            for h in hyps
        ]
        return hyps, verdicts, resp
