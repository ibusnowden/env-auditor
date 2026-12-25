from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

_THINK_BLOCK_RE = re.compile(r"<think>(.*?)</think>", re.IGNORECASE | re.DOTALL)
_UNCLOSED_THINK_RE = re.compile(r"<think>(.*)$", re.IGNORECASE | re.DOTALL)
_LOCAL_PREFIXES = ("mock", "vllm", "ollama", "llama", "llamacpp", "sglang", "local")


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMMessage:
    role: str
    content: str
    tool_call_id: str | None = None
    name: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)


@dataclass
class LLMResponse:
    content: str
    input_tokens: int
    output_tokens: int
    model: str
    cost_usd: float
    tool_calls: list[ToolCall] = field(default_factory=list)
    reasoning: str = ""


def strip_think_blocks(text: str) -> tuple[str, str]:
    """Strip `<think>...</think>` reasoning blocks and return `(clean_text, reasoning)`."""
    if not text:
        return "", ""
    reasoning_parts: list[str] = []

    def _collect(match: re.Match[str]) -> str:
        inner = match.group(1).strip()
        if inner:
            reasoning_parts.append(inner)
        return ""

    cleaned = _THINK_BLOCK_RE.sub(_collect, text)
    # Handle an unclosed trailing <think> tag gracefully.
    unclosed = _UNCLOSED_THINK_RE.search(cleaned)
    if unclosed:
        inner = unclosed.group(1).strip()
        if inner:
            reasoning_parts.append(inner)
        cleaned = cleaned[: unclosed.start()]

    return cleaned.strip(), "\n\n".join(reasoning_parts)


# Approximate USD per 1M tokens (input, output). Override/update as pricing shifts.
_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "gpt-4o": (2.50, 10.00),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4.1": (2.00, 8.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "o3-mini": (1.10, 4.40),
    "claude-sonnet-4": (3.00, 15.00),
    "claude-3-5-sonnet": (3.00, 15.00),
    "claude-3-5-haiku": (0.80, 4.00),
    "gemini-2.5-pro": (1.25, 10.00),
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.0-flash": (0.10, 0.40),
    "mock": (0.0, 0.0),
    "vllm": (0.0, 0.0),
}


def estimate_cost(
    model: str,
    input_tokens: int,
    output_tokens: int,
    *,
    is_local: bool = False,
) -> float:
    if is_local:
        return 0.0
    low = model.lower()
    if low.startswith(_LOCAL_PREFIXES):
        return 0.0
    for key, (in_price, out_price) in _PRICING_PER_1M.items():
        if key in low:
            return (input_tokens * in_price + output_tokens * out_price) / 1_000_000.0
    # Conservative fallback estimate for unknown hosted models.
    return (input_tokens * 1.00 + output_tokens * 3.00) / 1_000_000.0


class LLMClient(ABC):
    model_name: str
    is_local: bool = False

    @abstractmethod
    def chat(
        self,
        messages: list[LLMMessage],
        temperature: float = 0.0,
        tools: list[dict[str, Any]] | None = None,
    ) -> LLMResponse:
        """Send chat messages (with optional OpenAI-style tool schemas) and return LLMResponse."""
