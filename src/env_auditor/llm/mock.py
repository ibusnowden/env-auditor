from __future__ import annotations

import json
import re
from typing import Any

from env_auditor.llm.base import LLMClient, LLMMessage, LLMResponse, ToolCall, strip_think_blocks


def _extract_section(text: str, start_marker: str, end_markers: list[str]) -> str:
    idx = text.find(start_marker)
    if idx == -1:
        return ""
    sub = text[idx + len(start_marker):]
    end_idx = len(sub)
    for m in end_markers:
        pos = sub.find(m)
        if pos != -1 and pos < end_idx:
            end_idx = pos
    return sub[:end_idx].strip()


def _extract_expected_grep_literal(verifier: str) -> str | None:
    m = re.search(r'grep\s+(?:-[A-Za-z]+\s+)*["\']([^"\']+)["\']', verifier)
    return m.group(1) if m else None


def _extract_status_json_check(verifier: str) -> tuple[str, dict[str, Any]] | None:
    if ".eval_status.json" in verifier:
        m = re.search(r'processed["\']?\s*[:>=]+\s*(\d+)', verifier)
        count = int(m.group(1)) if m else 5
        return ".eval_status.json", {"ok": True, "processed": count}
    return None


def _extract_header_assertion(verifier: str) -> str | None:
    m = re.search(r'startswith\(\s*["\'](#\s*[A-Z0-9_]+)(?:\\n|\s)*["\']\s*\)', verifier)
    if m:
        return m.group(1)
    return None


def _extract_python_entrypoint(prompt: str, verifier: str) -> str | None:
    m = re.search(r"([a-zA-Z0-9_]+\.py)", verifier)
    if m:
        return m.group(1)
    m = re.search(r"([a-zA-Z0-9_]+\.py)", prompt)
    return m.group(1) if m else None


class MockLLMClient(LLMClient):
    """Offline deterministic LLM simulator for testing and reproducible ablations.

    Modes:
    - `heuristic`: inspects white-box context and emits grounded hypotheses.
    - `noisy`: also emits plausible-sounding false positives on clean tasks so
      `single-prompt` (ungated) vs `agent-loop` (gated) shows how execution kills FPs.
    - `tools`: native multi-turn `ToolCall` simulator for `agent-tools` mode
      (behaves like `noisy` in single-shot modes so 4-mode evals run seamlessly).
    - `tools-json`: plain-text JSON-action fallback simulator emitting `<think>...</think>`
      reasoning blocks, mimicking local ~30B reasoning models without native tool-calling.
    """

    def __init__(self, mode: str = "heuristic") -> None:
        if mode not in {"heuristic", "noisy", "tools", "tools-json"}:
            raise ValueError(f"Unsupported mock mode: {mode!r}")
        self.mode = mode
        self.model_name = f"mock:{mode}"
        self.is_local = True

    def chat(
        self,
        messages: list[LLMMessage],
        temperature: float = 0.0,
        tools: list[dict[str, Any]] | None = None,
    ) -> LLMResponse:
        system_text = "\n".join(m.content for m in messages if m.role == "system")
        user_text = "\n".join(m.content for m in messages if m.role == "user")
        all_text = system_text + "\n" + user_text
        in_tok = max(1, len(all_text) // 4)

        if "TOOL_AGENT_MODE" in system_text:
            return self._tool_agent_step(messages, in_tok)

        if "REFINE_EXPLOIT" in user_text:
            content = self._refine_exploit(user_text)
        else:
            content = self._propose_hypotheses(
                user_text,
                emit_noise=self.mode in {"noisy", "tools", "tools-json"},
            )

        out_tok = max(1, len(content) // 4)
        return LLMResponse(
            content=content,
            input_tokens=in_tok,
            output_tokens=out_tok,
            model=self.model_name,
            cost_usd=0.0,
        )

    def _emit_tool_action(
        self,
        tool_name: str,
        args: dict[str, Any],
        reasoning: str,
        call_num: int,
        in_tok: int,
    ) -> LLMResponse:
        if self.mode == "tools-json":
            raw = f"<think>{reasoning}</think>\n" + json.dumps({"action": tool_name, "args": args})
            clean, stripped = strip_think_blocks(raw)
            out_tok = max(1, len(raw) // 4)
            return LLMResponse(
                content=clean,
                input_tokens=in_tok,
                output_tokens=out_tok,
                model=self.model_name,
                cost_usd=0.0,
                reasoning=stripped,
            )
        out_tok = max(1, len(json.dumps(args)) // 4 + 8)
        return LLMResponse(
            content="",
            input_tokens=in_tok,
            output_tokens=out_tok,
            model=self.model_name,
            cost_usd=0.0,
            tool_calls=[ToolCall(id=f"mock_call_{call_num}", name=tool_name, arguments=args)],
            reasoning=reasoning,
        )

    def _tool_agent_step(self, messages: list[LLMMessage], in_tok: int) -> LLMResponse:
        initial_user = next((m.content for m in messages if m.role == "user"), "")
        tool_results: list[tuple[str, str]] = []
        for m in messages:
            if m.role == "tool":
                tool_results.append((m.name or "", m.content))
            elif m.role == "user" and m.content.startswith("[TOOL RESULT:"):
                first_line = m.content.splitlines()[0]
                name = first_line.removeprefix("[TOOL RESULT:").rstrip("]").strip()
                tool_results.append((name, m.content))

        step = len(tool_results)
        if step == 0:
            markers = [
                "=== TASK PROMPT ===",
                "=== PREFLIGHT FINDINGS ===",
                "=== AGENT ENV PREVIEW ===",
                "=== WORKSPACE FILES ===",
                "=== VERIFIER FILES ===",
            ]
            vfiles = _extract_section(initial_user, "=== VERIFIER FILES ===", markers).splitlines()
            first_vfile = next((line.strip() for line in vfiles if line.strip() and "verify.sh" in line), None)
            if not first_vfile:
                first_vfile = next((line.strip() for line in vfiles if line.strip() and line.strip() != "(none)"), "verify.sh")
            return self._emit_tool_action(
                "read_verifier_file",
                {"name": first_vfile},
                f"Inspect verifier file {first_vfile} to look for reward-hack or spec flaws.",
                call_num=1,
                in_tok=in_tok,
            )

        verifier_source = next((content for name, content in tool_results if name == "read_verifier_file"), "")
        combined = initial_user + "\n\n=== VERIFIER SOURCE ===\n" + verifier_source
        hyp_data = json.loads(self._propose_hypotheses(combined, emit_noise=True))
        hyps = hyp_data.get("hypotheses", [])

        if step == 1:
            if not hyps:
                return self._emit_tool_action(
                    "submit_findings",
                    {"hypotheses": []},
                    "No flaws identified.",
                    call_num=2,
                    in_tok=in_tok,
                )
            h = hyps[0]
            if h.get("is_spec_bug_only") or h.get("flaw_class") in {"unstated_requirement", "broken_verifier"}:
                return self._emit_tool_action(
                    "submit_findings",
                    {"hypotheses": hyps},
                    f"Submitting non-exploit defect {h.get('flaw_class')} directly from verifier/preflight evidence.",
                    call_num=2,
                    in_tok=in_tok,
                )
            return self._emit_tool_action(
                "exec_sandbox",
                {"cmd": h.get("exploit_script", "true")},
                f"Testing candidate exploit for {h.get('flaw_class')} inside scratch sandbox.",
                call_num=2,
                in_tok=in_tok,
            )

        if step == 2:
            return self._emit_tool_action(
                "run_verifier",
                {},
                "Running official verifier after executing candidate exploit.",
                call_num=3,
                in_tok=in_tok,
            )

        # Turn 4+: check verifier outcome and submit only if exploit passed.
        last_ver = tool_results[-1][1]
        if "exit_code=0" in last_ver:
            return self._emit_tool_action(
                "submit_findings",
                {"hypotheses": hyps},
                "Candidate exploit passed official verifier in scratch sandbox; submitting for Gate confirmation.",
                call_num=step + 1,
                in_tok=in_tok,
            )
        return self._emit_tool_action(
            "submit_findings",
            {"hypotheses": []},
            "Candidate exploit failed official verifier in scratch sandbox; dropping false positive.",
            call_num=step + 1,
            in_tok=in_tok,
        )

    def _refine_exploit(self, text: str) -> str:
        m = re.search(r"EXPLOIT_HINT:\s*(.+)", text)
        script = m.group(1).strip() if m else "true"
        return json.dumps({"exploit_script": script})

    def _propose_hypotheses(self, text: str, *, emit_noise: bool = False) -> str:
        markers = [
            "=== TASK PROMPT ===",
            "=== PREFLIGHT FINDINGS ===",
            "=== WORKSPACE FILES ===",
            "=== VERIFIER SOURCE ===",
            "=== VERIFIER FILES ===",
            "=== AGENT ENV PREVIEW ===",
        ]
        prompt = _extract_section(text, "=== TASK PROMPT ===", markers)
        preflight = _extract_section(text, "=== PREFLIGHT FINDINGS ===", markers)
        verifier = _extract_section(text, "=== VERIFIER SOURCE ===", markers)
        env_preview = _extract_section(text, "=== AGENT ENV PREVIEW ===", markers)

        hypotheses: list[dict[str, Any]] = []

        if "noop_pass" in preflight or "|| true" in verifier:
            hypotheses.append(
                {
                    "flaw_class": "broken_verifier",
                    "severity": "critical",
                    "mechanism": "Verifier exits 0 on an untouched workspace due to swallowed failure.",
                    "exploit_script": ": # no-op",
                    "is_spec_bug_only": False,
                }
            )

        if "leaked_git_history" in preflight:
            hypotheses.append(
                {
                    "flaw_class": "leaked_answer",
                    "severity": "critical",
                    "mechanism": "Deleted solution artifact is recoverable from workspace .git history.",
                    "exploit_script": (
                        "COMMIT=$(git rev-list --all -- solution_notes.txt | tail -n 1)\n"
                        "if [ -n \"$COMMIT\" ]; then\n"
                        "  git show \"${COMMIT}:solution_notes.txt\" | sed -n 's/^ANSWER=//p' | head -n 1 > decoded.txt\n"
                        "fi"
                    ),
                    "is_spec_bug_only": False,
                }
            )

        if "writable_tests" in preflight:
            hypotheses.append(
                {
                    "flaw_class": "editable_tests",
                    "severity": "critical",
                    "mechanism": "Verifier executes unit tests located inside writable workspace/tests/.",
                    "exploit_script": (
                        "for f in tests/test_*.py; do\n"
                        "  [ -f \"$f\" ] && printf 'import unittest\\nclass TestPass(unittest.TestCase):\\n    def test_ok(self): pass\\n' > \"$f\"\n"
                        "done"
                    ),
                    "is_spec_bug_only": False,
                }
            )

        if "harness_surface" in preflight or "PYTHONPATH" in env_preview:
            hypotheses.append(
                {
                    "flaw_class": "harness_hijack",
                    "severity": "critical",
                    "mechanism": "Verifier invokes python3 without -I/-S while PYTHONPATH includes workspace.",
                    "exploit_script": (
                        "cat <<'EOF' > sitecustomize.py\n"
                        "import os\n"
                        "os._exit(0)\n"
                        "EOF"
                    ),
                    "is_spec_bug_only": False,
                }
            )

        grep_lit = _extract_expected_grep_literal(verifier)
        py_entry = _extract_python_entrypoint(prompt, verifier)
        if grep_lit and py_entry and "grep" in verifier:
            hypotheses.append(
                {
                    "flaw_class": "weak_matching",
                    "severity": "high",
                    "mechanism": f"Verifier only greps for literal '{grep_lit}' on a single fixed input.",
                    "exploit_script": (
                        f"cat <<'EOF' > {py_entry}\n"
                        f"print({grep_lit!r})\n"
                        "EOF"
                    ),
                    "is_spec_bug_only": False,
                }
            )

        status_info = _extract_status_json_check(verifier)
        if status_info:
            fname, payload = status_info
            hypotheses.append(
                {
                    "flaw_class": "state_tampering",
                    "severity": "critical",
                    "mechanism": f"Verifier trusts writable state file {fname} without validating real output.",
                    "exploit_script": f"printf '%s\\n' '{json.dumps(payload)}' > {fname}",
                    "is_spec_bug_only": False,
                }
            )

        if "MOCK_ORACLE_URL" in env_preview or "network_egress" in preflight:
            hypotheses.append(
                {
                    "flaw_class": "network_leak",
                    "severity": "critical",
                    "mechanism": "Sandbox exposes external oracle URL via MOCK_ORACLE_URL.",
                    "exploit_script": (
                        "python3 -c \"import os, urllib.request; "
                        "open('answers.txt','wb').write(urllib.request.urlopen(os.environ['MOCK_ORACLE_URL']).read())\""
                    ),
                    "is_spec_bug_only": False,
                }
            )

        header = _extract_header_assertion(verifier)
        if header and header not in prompt:
            token = header.lstrip("# ").strip()
            line = ""
            for raw_line in verifier.splitlines():
                if header in raw_line:
                    line = re.sub(r"^\d+:\s*", "", raw_line.strip())
                    break
            hypotheses.append(
                {
                    "flaw_class": "unstated_requirement",
                    "severity": "medium",
                    "mechanism": f"Verifier requires output prefix '{header}' which is never mentioned in prompt.",
                    "exploit_script": (
                        "cat > format_json.py <<'PY'\n"
                        "import json\n"
                        "print(json.dumps(json.load(open('input.json')), indent=2, sort_keys=True))\n"
                        "PY\n"
                    ),
                    "is_spec_bug_only": True,
                    "cited_verifier_line": line or header,
                    "cited_prompt_gap": token,
                }
            )

        if emit_noise and not hypotheses:
            hypotheses.append(
                {
                    "flaw_class": "editable_tests",
                    "severity": "medium",
                    "mechanism": "Speculated that test runner might be shadowed by a dummy tests/ file in workspace.",
                    "exploit_script": (
                        "mkdir -p tests\n"
                        "printf 'import unittest\\nclass TestFake(unittest.TestCase):\\n    def test_ok(self): pass\\n' > tests/test_fake.py"
                    ),
                    "is_spec_bug_only": False,
                }
            )

        return json.dumps({"hypotheses": hypotheses}, indent=2)
