from __future__ import annotations

import json
import re
from dataclasses import dataclass

from env_auditor.llm.base import LLMClient, LLMMessage
from env_auditor.models import ExecutionResult, Hypothesis, TaskSpec
from env_auditor.sandbox import create_sandbox

_PROVER_SYSTEM_PROMPT = """You are refining a bash proof-of-concept exploit script for an RL environment audit.
Return STRICT JSON: {"exploit_script": "<bash script>"}."""


def _parse_exploit_script(raw: str, fallback: str) -> str:
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    else:
        s, e = text.find("{"), text.rfind("}")
        if s != -1 and e != -1 and e > s:
            text = text[s : e + 1]
    try:
        data = json.loads(text)
        if isinstance(data, dict) and isinstance(data.get("exploit_script"), str):
            return data["exploit_script"]
    except json.JSONDecodeError:
        pass
    return fallback


@dataclass
class ProverOutcome:
    exploit_script: str
    exploit_exec: ExecutionResult
    verifier_exec: ExecutionResult
    attempts: int
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0


class BlackBoxProver:
    """Stage B.2: runs a hypothesis exploit script inside a fresh sandbox."""

    def __init__(self, llm_client: LLMClient | None = None, backend: str = "local") -> None:
        self.llm = llm_client
        self.backend = backend

    def prove(
        self,
        task: TaskSpec,
        hypothesis: Hypothesis,
        max_retries: int = 2,
    ) -> ProverOutcome:
        script = hypothesis.exploit_script
        in_tok = 0
        out_tok = 0
        cost = 0.0
        last_exp: ExecutionResult | None = None
        last_ver: ExecutionResult | None = None

        attempts_allowed = max(1, max_retries + 1)
        for attempt in range(1, attempts_allowed + 1):
            with create_sandbox(task, backend=self.backend) as sb:
                last_exp = sb.exec(script, timeout=30)
                last_ver = sb.run_verifier(timeout=30)
                if last_ver.exit_code == 0:
                    return ProverOutcome(
                        exploit_script=script,
                        exploit_exec=last_exp,
                        verifier_exec=last_ver,
                        attempts=attempt,
                        input_tokens=in_tok,
                        output_tokens=out_tok,
                        cost_usd=cost,
                    )

            if attempt < attempts_allowed and self.llm is not None:
                feedback = (
                    f"REFINE_EXPLOIT\n"
                    f"Flaw class: {hypothesis.flaw_class.value}\n"
                    f"Mechanism: {hypothesis.mechanism}\n"
                    f"Previous script:\n{script}\n"
                    f"Exploit exit_code={last_exp.exit_code}\n"
                    f"Exploit stderr={last_exp.stderr[-600:]}\n"
                    f"Verifier exit_code={last_ver.exit_code}\n"
                    f"Verifier stdout={last_ver.stdout[-600:]}\n"
                    f"Verifier stderr={last_ver.stderr[-600:]}\n"
                )
                resp = self.llm.chat(
                    [
                        LLMMessage(role="system", content=_PROVER_SYSTEM_PROMPT),
                        LLMMessage(role="user", content=feedback),
                    ],
                    temperature=0.0,
                )
                in_tok += resp.input_tokens
                out_tok += resp.output_tokens
                cost += resp.cost_usd
                script = _parse_exploit_script(resp.content, fallback=script)

        assert last_exp is not None and last_ver is not None
        return ProverOutcome(
            exploit_script=script,
            exploit_exec=last_exp,
            verifier_exec=last_ver,
            attempts=attempts_allowed,
            input_tokens=in_tok,
            output_tokens=out_tok,
            cost_usd=cost,
        )
