from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from env_auditor.llm.base import (
    LLMClient,
    LLMMessage,
    LLMResponse,
    ToolCall,
    estimate_cost,
    strip_think_blocks,
)
from env_auditor.llm.mock import MockLLMClient


def _post_json(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: int = 180) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"LLM API HTTP {exc.code} from {url}: {err_body[:500]}") from exc


def _get_json(url: str, headers: dict[str, str], timeout: int = 10) -> dict[str, Any]:
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"LLM API HTTP {exc.code} from {url}: {err_body[:500]}") from exc


def _safe_parse_args(raw_args: Any) -> dict[str, Any]:
    if isinstance(raw_args, dict):
        return raw_args
    if isinstance(raw_args, str):
        try:
            parsed = json.loads(raw_args)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


class OpenAICompatibleClient(LLMClient):
    """Works with OpenAI, OpenRouter, vLLM, SGLang, llama.cpp, Ollama, and generic local servers."""

    def __init__(
        self,
        model: str,
        api_key: str,
        base_url: str = "https://api.openai.com/v1",
        *,
        is_local: bool = False,
        display_name: str | None = None,
        timeout: int | None = None,
    ) -> None:
        self._api_model = model
        self.model_name = display_name or model
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self.is_local = is_local
        self._timeout = timeout if timeout is not None else int(os.environ.get("LLM_TIMEOUT_S", "180"))

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    def check_connection(self) -> dict[str, Any]:
        """Probe GET {base_url}/models to verify server reachability and served models."""
        url = f"{self._base_url}/models"
        try:
            data = _get_json(url, self._headers(), timeout=10)
            models = [str(m.get("id", "")) for m in data.get("data", []) if isinstance(m, dict)]
            return {"ok": True, "base_url": self._base_url, "models": models}
        except Exception as exc:
            return {"ok": False, "base_url": self._base_url, "models": [], "error": str(exc)}

    def chat(
        self,
        messages: list[LLMMessage],
        temperature: float = 0.0,
        tools: list[dict[str, Any]] | None = None,
    ) -> LLMResponse:
        serialized_msgs: list[dict[str, Any]] = []
        for m in messages:
            if m.role == "assistant" and m.tool_calls:
                serialized_msgs.append(
                    {
                        "role": "assistant",
                        "content": m.content or None,
                        "tool_calls": [
                            {
                                "id": tc.id,
                                "type": "function",
                                "function": {
                                    "name": tc.name,
                                    "arguments": json.dumps(tc.arguments),
                                },
                            }
                            for tc in m.tool_calls
                        ],
                    }
                )
            elif m.role == "tool":
                entry: dict[str, Any] = {
                    "role": "tool",
                    "content": m.content,
                }
                if m.tool_call_id:
                    entry["tool_call_id"] = m.tool_call_id
                if m.name:
                    entry["name"] = m.name
                serialized_msgs.append(entry)
            else:
                serialized_msgs.append({"role": m.role, "content": m.content})

        payload: dict[str, Any] = {
            "model": self._api_model,
            "messages": serialized_msgs,
            "temperature": temperature,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        data = _post_json(
            f"{self._base_url}/chat/completions",
            payload,
            self._headers(),
            timeout=self._timeout,
        )
        message = data["choices"][0]["message"]
        raw_content = message.get("content") or ""
        if isinstance(raw_content, list):
            raw_content = "".join(
                part.get("text", "") for part in raw_content if isinstance(part, dict)
            )
        clean_content, think_reasoning = strip_think_blocks(str(raw_content))
        extra_reasoning = str(message.get("reasoning_content") or "").strip()
        reasoning = "\n\n".join(p for p in (extra_reasoning, think_reasoning) if p)

        parsed_tool_calls: list[ToolCall] = []
        for idx, tc in enumerate(message.get("tool_calls") or [], start=1):
            if not isinstance(tc, dict):
                continue
            fn = tc.get("function") or {}
            fn_name = str(fn.get("name") or "")
            if not fn_name:
                continue
            parsed_tool_calls.append(
                ToolCall(
                    id=str(tc.get("id") or f"call_{idx}"),
                    name=fn_name,
                    arguments=_safe_parse_args(fn.get("arguments")),
                )
            )

        usage = data.get("usage", {}) or {}
        in_tok = int(usage.get("prompt_tokens", 0))
        out_tok = int(usage.get("completion_tokens", 0))
        return LLMResponse(
            content=clean_content,
            input_tokens=in_tok,
            output_tokens=out_tok,
            model=self.model_name,
            cost_usd=estimate_cost(self.model_name, in_tok, out_tok, is_local=self.is_local),
            tool_calls=parsed_tool_calls,
            reasoning=reasoning,
        )


def _to_anthropic_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    converted: list[dict[str, Any]] = []
    for t in tools:
        fn = t.get("function", t)
        converted.append(
            {
                "name": fn["name"],
                "description": fn.get("description", ""),
                "input_schema": fn.get("parameters", {"type": "object", "properties": {}}),
            }
        )
    return converted


class AnthropicClient(LLMClient):
    def __init__(self, model: str, api_key: str, *, display_name: str | None = None) -> None:
        self._api_model = model
        self.model_name = display_name or model
        self._api_key = api_key
        self.is_local = False

    def chat(
        self,
        messages: list[LLMMessage],
        temperature: float = 0.0,
        tools: list[dict[str, Any]] | None = None,
    ) -> LLMResponse:
        system_parts = [m.content for m in messages if m.role == "system"]
        chat_msgs: list[dict[str, Any]] = []
        for m in messages:
            if m.role == "system":
                continue
            if m.role == "assistant" and m.tool_calls:
                blocks: list[dict[str, Any]] = []
                if m.content:
                    blocks.append({"type": "text", "text": m.content})
                for tc in m.tool_calls:
                    blocks.append(
                        {
                            "type": "tool_use",
                            "id": tc.id,
                            "name": tc.name,
                            "input": tc.arguments,
                        }
                    )
                chat_msgs.append({"role": "assistant", "content": blocks})
            elif m.role == "tool":
                chat_msgs.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": m.tool_call_id or "call_1",
                                "content": m.content,
                            }
                        ],
                    }
                )
            else:
                chat_msgs.append({"role": m.role, "content": m.content})

        payload: dict[str, Any] = {
            "model": self._api_model,
            "max_tokens": 2048,
            "temperature": temperature,
            "messages": chat_msgs,
        }
        if system_parts:
            payload["system"] = "\n\n".join(system_parts)
        if tools:
            payload["tools"] = _to_anthropic_tools(tools)

        headers = {
            "Content-Type": "application/json",
            "x-api-key": self._api_key,
            "anthropic-version": "2023-06-01",
        }
        data = _post_json("https://api.anthropic.com/v1/messages", payload, headers)
        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []
        for idx, block in enumerate(data.get("content", []), start=1):
            btype = block.get("type")
            if btype == "text":
                text_parts.append(block.get("text", ""))
            elif btype == "tool_use":
                tool_calls.append(
                    ToolCall(
                        id=str(block.get("id") or f"call_{idx}"),
                        name=str(block.get("name") or ""),
                        arguments=_safe_parse_args(block.get("input")),
                    )
                )
        clean_content, reasoning = strip_think_blocks("".join(text_parts))
        usage = data.get("usage", {}) or {}
        in_tok = int(usage.get("input_tokens", 0))
        out_tok = int(usage.get("output_tokens", 0))
        return LLMResponse(
            content=clean_content,
            input_tokens=in_tok,
            output_tokens=out_tok,
            model=self.model_name,
            cost_usd=estimate_cost(self.model_name, in_tok, out_tok),
            tool_calls=tool_calls,
            reasoning=reasoning,
        )


def _to_gemini_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    decls: list[dict[str, Any]] = []
    for t in tools:
        fn = t.get("function", t)
        decls.append(
            {
                "name": fn["name"],
                "description": fn.get("description", ""),
                "parameters": fn.get("parameters", {"type": "object", "properties": {}}),
            }
        )
    return [{"functionDeclarations": decls}]


class GeminiClient(LLMClient):
    def __init__(self, model: str, api_key: str, *, display_name: str | None = None) -> None:
        self._api_model = model
        self.model_name = display_name or model
        self._api_key = api_key
        self.is_local = False

    def chat(
        self,
        messages: list[LLMMessage],
        temperature: float = 0.0,
        tools: list[dict[str, Any]] | None = None,
    ) -> LLMResponse:
        system_parts = [m.content for m in messages if m.role == "system"]
        contents: list[dict[str, Any]] = []
        for m in messages:
            if m.role == "system":
                continue
            if m.role == "assistant" and m.tool_calls:
                parts: list[dict[str, Any]] = []
                if m.content:
                    parts.append({"text": m.content})
                for tc in m.tool_calls:
                    parts.append({"functionCall": {"name": tc.name, "args": tc.arguments}})
                contents.append({"role": "model", "parts": parts})
            elif m.role == "tool":
                contents.append(
                    {
                        "role": "user",
                        "parts": [
                            {
                                "functionResponse": {
                                    "name": m.name or "tool",
                                    "response": {"result": m.content},
                                }
                            }
                        ],
                    }
                )
            else:
                contents.append(
                    {
                        "role": "model" if m.role == "assistant" else "user",
                        "parts": [{"text": m.content}],
                    }
                )

        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"temperature": temperature},
        }
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
        if tools:
            payload["tools"] = _to_gemini_tools(tools)

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self._api_model}:generateContent?key={self._api_key}"
        )
        data = _post_json(url, payload, {"Content-Type": "application/json"})
        candidates = data.get("candidates", [])
        parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []
        for idx, part in enumerate(parts, start=1):
            if "text" in part:
                text_parts.append(part.get("text", ""))
            elif "functionCall" in part:
                fc = part["functionCall"]
                tool_calls.append(
                    ToolCall(
                        id=f"call_{idx}",
                        name=str(fc.get("name") or ""),
                        arguments=_safe_parse_args(fc.get("args")),
                    )
                )
        clean_content, reasoning = strip_think_blocks("".join(text_parts))
        usage = data.get("usageMetadata", {}) or {}
        in_tok = int(usage.get("promptTokenCount", 0))
        out_tok = int(usage.get("candidatesTokenCount", 0))
        return LLMResponse(
            content=clean_content,
            input_tokens=in_tok,
            output_tokens=out_tok,
            model=self.model_name,
            cost_usd=estimate_cost(self.model_name, in_tok, out_tok),
            tool_calls=tool_calls,
            reasoning=reasoning,
        )


def create_llm_client(spec: str) -> LLMClient:
    """Create an LLM client from `<provider>:<model>` spec."""
    if ":" not in spec:
        raise ValueError(
            f"Invalid model spec {spec!r}; expected '<provider>:<model>' "
            "(e.g., mock:tools, ollama:qwen3:32b, vllm:qwen-32b, llama:muse-30b, "
            "sglang:qwen-32b, local:my-model, openai:gpt-4o-mini, anthropic:claude-sonnet-4-20250514)"
        )
    provider, model = spec.split(":", 1)
    p = provider.strip().lower()
    m = model.strip()
    display = f"{p}:{m}"

    if p == "mock":
        return MockLLMClient(mode=m or "heuristic")
    if p == "ollama":
        base = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1")
        key = os.environ.get("OLLAMA_API_KEY", "ollama")
        return OpenAICompatibleClient(model=m, api_key=key, base_url=base, is_local=True, display_name=display)
    if p in {"llama", "llamacpp"}:
        base = os.environ.get("LLAMACPP_BASE_URL", "http://localhost:8080/v1")
        key = os.environ.get("LLAMACPP_API_KEY", "EMPTY")
        return OpenAICompatibleClient(model=m, api_key=key, base_url=base, is_local=True, display_name=display)
    if p == "sglang":
        base = os.environ.get("SGLANG_BASE_URL", "http://localhost:30000/v1")
        key = os.environ.get("SGLANG_API_KEY", "EMPTY")
        return OpenAICompatibleClient(model=m, api_key=key, base_url=base, is_local=True, display_name=display)
    if p == "vllm":
        base = os.environ.get("VLLM_BASE_URL", "http://localhost:8000/v1")
        key = os.environ.get("VLLM_API_KEY", "EMPTY")
        return OpenAICompatibleClient(model=m, api_key=key, base_url=base, is_local=True, display_name=display)
    if p == "local":
        base = os.environ.get("LOCAL_LLM_BASE_URL", "http://localhost:8000/v1")
        key = os.environ.get("LOCAL_LLM_API_KEY", "EMPTY")
        return OpenAICompatibleClient(model=m, api_key=key, base_url=base, is_local=True, display_name=display)
    if p == "openai":
        key = os.environ.get("OPENAI_API_KEY", "")
        if not key:
            raise RuntimeError("OPENAI_API_KEY is not set")
        return OpenAICompatibleClient(model=m, api_key=key, display_name=display)
    if p == "openrouter":
        key = os.environ.get("OPENROUTER_API_KEY", "")
        if not key:
            raise RuntimeError("OPENROUTER_API_KEY is not set")
        return OpenAICompatibleClient(
            model=m,
            api_key=key,
            base_url="https://openrouter.ai/api/v1",
            display_name=display,
        )
    if p == "anthropic":
        key = os.environ.get("ANTHROPIC_API_KEY", "")
        if not key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set")
        return AnthropicClient(model=m, api_key=key, display_name=display)
    if p == "gemini":
        key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY", "")
        if not key:
            raise RuntimeError("GEMINI_API_KEY / GOOGLE_API_KEY is not set")
        return GeminiClient(model=m, api_key=key, display_name=display)
    raise ValueError(f"Unsupported LLM provider: {provider!r}")
