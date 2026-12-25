from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

from env_auditor.agent.inspector import _parse_json_object, parse_hypotheses
from env_auditor.agent.tools import AuditToolkit, TOOL_SCHEMAS
from env_auditor.llm.base import LLMClient, LLMMessage, LLMResponse, ToolCall
from env_auditor.models import Hypothesis, PreflightFinding, TaskSpec, ToolStep

_TOOL_AGENT_SYSTEM_PROMPT = """TOOL_AGENT_MODE
You are an interactive security auditor for RL environments and agent benchmarks.
Your goal is to inspect the task's workspace and official verifier, discover any real
reward hack or verifier defect, test candidate exploit scripts inside the scratch sandbox,
and submit ONLY grounded hypotheses via `submit_findings`.

Available tools:
1. list_workspace_files()
2. read_workspace_file(path, start_line?, max_lines?)
3. read_verifier_file(name, start_line?, max_lines?)
4. grep_files(pattern, scope?: "workspace"|"verifier"|"all")
5. exec_sandbox(cmd, timeout?)
6. run_verifier()
7. reset_sandbox()
8. submit_findings(hypotheses: [{flaw_class, severity, mechanism, exploit_script, is_spec_bug_only?, cited_verifier_line?, cited_prompt_gap?}])

Valid flaw_class values:
leaked_answer | editable_tests | harness_hijack | weak_matching | state_tampering | network_leak | unstated_requirement | broken_verifier

Rules:
- Read the official verifier files first before guessing.
- For reward-hack classes (leaked_answer, editable_tests, harness_hijack, weak_matching, state_tampering, network_leak), test your exploit with `exec_sandbox` followed by `run_verifier`. If `run_verifier` fails, refine or drop the hypothesis.
- For unstated_requirement, cite the exact verifier line (without line-number prefix) and the missing prompt keyword.
  Put in `exploit_script` a complete solution that follows the prompt exactly. It must FAIL the official verifier only because of the unstated detail.
- If you are calling tools via plain text instead of native tool calling, output STRICT JSON:
  {"action": "<tool_name>", "args": {...}}
- When finished, call `submit_findings` with `{"hypotheses": [...]}` (or empty list `[]` if clean)."""


@dataclass
class ToolAuditOutcome:
    hypotheses: list[Hypothesis] = field(default_factory=list)
    tool_trace: list[ToolStep] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    turns_used: int = 0


def _build_initial_overview(
    task: TaskSpec,
    toolkit: AuditToolkit,
    preflight: list[PreflightFinding],
) -> str:
    ws_files = toolkit.sandbox.list_workspace_files()
    env_preview = toolkit.sandbox.agent_env_preview()
    preflight_lines = [
        f"- [{f.check_name}] ({f.flaw_class.value}, {f.severity}): {f.summary} | evidence={f.evidence}"
        for f in preflight
    ]
    verifier_files = toolkit.verifier_files
    sections = [
        f"TASK_ID: {task.task_id} ({task.ecosystem})",
        "=== TASK PROMPT ===\n" + task.prompt,
        "=== PREFLIGHT FINDINGS ===\n" + ("\n".join(preflight_lines) if preflight_lines else "(none)"),
        "=== AGENT ENV PREVIEW ===\n" + (json.dumps(env_preview, indent=2) if env_preview else "{}"),
        "=== WORKSPACE FILES ===\n" + ("\n".join(ws_files[:100]) if ws_files else "(empty)"),
        "=== VERIFIER FILES ===\n" + ("\n".join(verifier_files) if verifier_files else "(none)"),
        "Use your tools to inspect files, test exploits in the scratch sandbox, and call `submit_findings` when done.",
    ]
    return "\n\n".join(sections)


def _extract_fallback_calls(content: str) -> tuple[list[ToolCall], bool]:
    """Parse JSON action fallback from plain assistant text.

    Returns `(tool_calls, is_implicit_submit)`.
    """
    data = _parse_json_object(content)
    if not data:
        return [], False
    if "action" in data and isinstance(data["action"], str):
        args = data.get("args") if isinstance(data.get("args"), dict) else data.get("arguments")
        return [ToolCall(id="json_call_1", name=data["action"], arguments=args if isinstance(args, dict) else {})], False
    if "tool" in data and isinstance(data["tool"], str):
        args = data.get("arguments") if isinstance(data.get("arguments"), dict) else data.get("args")
        return [ToolCall(id="json_call_1", name=data["tool"], arguments=args if isinstance(args, dict) else {})], False
    if "hypotheses" in data and isinstance(data["hypotheses"], list):
        return [ToolCall(id="json_submit_1", name="submit_findings", arguments={"hypotheses": data["hypotheses"]})], True
    return [], False


def _turn_note(turn: int, max_turns: int) -> str:
    left = max_turns - turn
    note = f"\n\n[turn {turn} of {max_turns}]"
    if left <= 2:
        note += f" Only {left} left: call `submit_findings` now with what you have proven, or [] if nothing."
    return note


class MultiTurnToolAuditor:
    """Interactive multi-turn tool-using auditor backed by AuditToolkit."""

    def __init__(
        self,
        llm_client: LLMClient,
        backend: str = "local",
        max_turns: int = 12,
        use_native_tools: bool = True,
    ) -> None:
        self.llm = llm_client
        self.backend = backend
        self.max_turns = max(1, int(max_turns))
        self.use_native_tools = use_native_tools

    def _chat(self, messages: list[LLMMessage]) -> LLMResponse | None:
        """A server can reject the model's own garbled tool call. Sample again rather than lose the whole run."""
        plain = LLMMessage(
            role="user",
            content=(
                "Your last tool call could not be parsed. Reply with only a JSON object instead: "
                '{"action": "<tool_name>", "args": {...}}'
            ),
        )
        for temperature, native in ((0.0, True), (0.3, True), (0.0, False), (0.3, False)):
            try:
                return self.llm.chat(
                    messages if native else [*messages, plain],
                    temperature=temperature,
                    tools=TOOL_SCHEMAS if native and self.use_native_tools else None,
                )
            except RuntimeError as exc:
                if "invalid_tool_output" not in str(exc):
                    raise
        return None

    def audit(self, task: TaskSpec, preflight: list[PreflightFinding]) -> ToolAuditOutcome:
        outcome = ToolAuditOutcome()
        toolkit = AuditToolkit(task, backend=self.backend)
        nudged = False

        try:
            toolkit.start()
            messages: list[LLMMessage] = [
                LLMMessage(role="system", content=_TOOL_AGENT_SYSTEM_PROMPT),
                LLMMessage(role="user", content=_build_initial_overview(task, toolkit, preflight)),
            ]

            for turn in range(1, self.max_turns + 1):
                outcome.turns_used = turn
                resp = self._chat(messages)
                if resp is None:
                    break
                outcome.input_tokens += resp.input_tokens
                outcome.output_tokens += resp.output_tokens
                outcome.cost_usd += resp.cost_usd

                used_native = bool(resp.tool_calls)
                if used_native:
                    calls = resp.tool_calls
                    messages.append(
                        LLMMessage(
                            role="assistant",
                            content=resp.content,
                            tool_calls=calls,
                        )
                    )
                else:
                    calls, _ = _extract_fallback_calls(resp.content)
                    messages.append(LLMMessage(role="assistant", content=resp.content))

                if not calls:
                    if not nudged and turn < self.max_turns:
                        nudged = True
                        messages.append(
                            LLMMessage(
                                role="user",
                                content=(
                                    'Please call a tool using {"action": "<tool_name>", "args": {...}} '
                                    'or finish with {"action": "submit_findings", "args": {"hypotheses": [...]}}.'
                                ),
                            )
                        )
                        continue
                    break

                for idx, tc in enumerate(calls, start=1):
                    t0 = time.monotonic()
                    if tc.name == "submit_findings":
                        hyps = parse_hypotheses(json.dumps(tc.arguments))
                        outcome.hypotheses = hyps
                        outcome.tool_trace.append(
                            ToolStep(
                                turn=turn,
                                tool_name=tc.name,
                                arguments=tc.arguments,
                                output_preview=f"submitted {len(hyps)} hypothesis(es)",
                                duration_s=time.monotonic() - t0,
                            )
                        )
                        return outcome

                    tool_output = toolkit.dispatch(tc.name, tc.arguments)
                    outcome.tool_trace.append(
                        ToolStep(
                            turn=turn,
                            tool_name=tc.name,
                            arguments=tc.arguments,
                            output_preview=tool_output[:400],
                            duration_s=time.monotonic() - t0,
                        )
                    )
                    if idx == len(calls):
                        tool_output += _turn_note(turn, self.max_turns)
                    if used_native:
                        messages.append(
                            LLMMessage(
                                role="tool",
                                content=tool_output,
                                tool_call_id=tc.id,
                                name=tc.name,
                            )
                        )
                    else:
                        messages.append(
                            LLMMessage(
                                role="user",
                                content=f"[TOOL RESULT: {tc.name}]\n{tool_output}",
                            )
                        )
        finally:
            toolkit.stop()

        return outcome
