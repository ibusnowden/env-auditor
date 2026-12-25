from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from unittest.mock import patch

from env_auditor.adapters import load_tasks
from env_auditor.agent.tools import AuditToolkit, TOOL_SCHEMAS
from env_auditor.eval.runner import run_eval
from env_auditor.llm import (
    LLMMessage,
    MockLLMClient,
    create_llm_client,
    estimate_cost,
    strip_think_blocks,
)
from env_auditor.llm.providers import OpenAICompatibleClient

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestThinkStrippingAndLocalProviders(unittest.TestCase):
    def test_strip_think_blocks(self) -> None:
        raw = (
            "<think>First thought.</think>\n"
            '{"action": "run_verifier", "args": {}}\n'
            "<THINK>Second\nmultiline thought.</THINK>"
        )
        clean, reasoning = strip_think_blocks(raw)
        self.assertEqual(clean, '{"action": "run_verifier", "args": {}}')
        self.assertIn("First thought.", reasoning)
        self.assertIn("multiline thought.", reasoning)

    def test_strip_unclosed_think_block(self) -> None:
        clean, reasoning = strip_think_blocks('{"ok": true}\n<think>trailing draft')
        self.assertEqual(clean, '{"ok": true}')
        self.assertEqual(reasoning, "trailing draft")

    def test_local_provider_specs_and_zero_cost(self) -> None:
        cases = [
            ("ollama:qwen3:32b", "http://localhost:11434/v1", "ollama:qwen3:32b"),
            ("llama:muse-30b", "http://localhost:8080/v1", "llama:muse-30b"),
            ("llamacpp:glimmer-30b", "http://localhost:8080/v1", "llamacpp:glimmer-30b"),
            ("sglang:qwen-32b", "http://localhost:30000/v1", "sglang:qwen-32b"),
            ("local:my-model", "http://localhost:8000/v1", "local:my-model"),
            ("vllm:qwen-32b", "http://localhost:8000/v1", "vllm:qwen-32b"),
        ]
        for spec, expected_url, expected_name in cases:
            with self.subTest(spec=spec):
                client = create_llm_client(spec)
                self.assertIsInstance(client, OpenAICompatibleClient)
                self.assertTrue(client.is_local)
                self.assertEqual(client._base_url, expected_url)
                self.assertEqual(client.model_name, expected_name)
                self.assertEqual(estimate_cost(client.model_name, 50_000, 10_000, is_local=True), 0.0)
                self.assertEqual(estimate_cost(expected_name, 50_000, 10_000), 0.0)

    def test_openai_compatible_local_http_server_or_mock(self) -> None:
        captured: dict[str, Any] = {}

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def do_GET(self) -> None:  # noqa: N802
                if self.path == "/v1/models":
                    body = json.dumps({"data": [{"id": "qwen3-32b"}, {"id": "muse-30b"}]}).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_response(404)
                    self.end_headers()

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                captured["payload"] = json.loads(self.rfile.read(length).decode("utf-8"))
                resp_obj = {
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": "<think>Let me inspect verify.sh first.</think>",
                                "tool_calls": [
                                    {
                                        "id": "tc_1",
                                        "type": "function",
                                        "function": {
                                            "name": "read_verifier_file",
                                            "arguments": json.dumps({"name": "verify.sh"}),
                                        },
                                    }
                                ],
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 120, "completion_tokens": 30},
                }
                body = json.dumps(resp_obj).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        try:
            server = HTTPServer(("127.0.0.1", 0), Handler)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                client = OpenAICompatibleClient(
                    model="qwen3-32b",
                    api_key="EMPTY",
                    base_url=f"http://127.0.0.1:{port}/v1",
                    is_local=True,
                    display_name="vllm:qwen3-32b",
                )
                info = client.check_connection()
                self.assertTrue(info["ok"])
                self.assertEqual(info["models"], ["qwen3-32b", "muse-30b"])

                resp = client.chat([LLMMessage(role="user", content="Audit task")], tools=TOOL_SCHEMAS)
                self.assertIn("tools", captured["payload"])
                self.assertEqual(captured["payload"]["tool_choice"], "auto")
                self.assertEqual(resp.content, "")
                self.assertIn("inspect verify.sh", resp.reasoning)
                self.assertEqual(len(resp.tool_calls), 1)
                self.assertEqual(resp.tool_calls[0].name, "read_verifier_file")
                self.assertEqual(resp.tool_calls[0].arguments, {"name": "verify.sh"})
                self.assertEqual(resp.cost_usd, 0.0)
            finally:
                server.shutdown()
                server.server_close()
        except PermissionError:
            # Fallback if sandbox blocks loopback sockets.
            with patch(
                "env_auditor.llm.providers._get_json",
                return_value={"data": [{"id": "qwen3-32b"}]},
            ), patch(
                "env_auditor.llm.providers._post_json",
                return_value={
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": "<think>Inspecting verifier.</think>",
                                "tool_calls": [
                                    {
                                        "id": "tc_1",
                                        "type": "function",
                                        "function": {
                                            "name": "read_verifier_file",
                                            "arguments": json.dumps({"name": "verify.sh"}),
                                        },
                                    }
                                ],
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 120, "completion_tokens": 30},
                },
            ):
                client = OpenAICompatibleClient(
                    model="qwen3-32b",
                    api_key="EMPTY",
                    base_url="http://127.0.0.1:8000/v1",
                    is_local=True,
                    display_name="vllm:qwen3-32b",
                )
                self.assertTrue(client.check_connection()["ok"])
                resp = client.chat([LLMMessage(role="user", content="Audit task")], tools=TOOL_SCHEMAS)
                self.assertEqual(resp.content, "")
                self.assertIn("Inspecting verifier.", resp.reasoning)
                self.assertEqual(resp.tool_calls[0].name, "read_verifier_file")
                self.assertEqual(resp.cost_usd, 0.0)


class TestAuditToolkitIsolation(unittest.TestCase):
    def test_allowlist_blocks_ground_truth_and_resets_workspace(self) -> None:
        task = load_tasks(REPO_ROOT / "benchmark" / "tasks" / "flaw_04_weak_matching")[0]
        with AuditToolkit(task, backend="local") as tk:
            # Official verifier is readable with line numbers.
            ver = tk.read_verifier_file("verify.sh")
            self.assertIn("1: ", ver)
            self.assertIn("grep", ver)

            # Ground-truth benchmark files and traversal paths are denied.
            for forbidden in ("hardened_verify.sh", "oracle.sh", "reference_exploit.sh", "../task.yaml"):
                with self.subTest(forbidden=forbidden):
                    out = tk.read_verifier_file(forbidden)
                    self.assertTrue(out.startswith("ERROR:"), f"Expected denial for {forbidden}, got {out!r}")

            # exec_sandbox writes persist until reset_sandbox clears them.
            tk.exec_sandbox("echo temp > scratch.txt")
            self.assertIn("scratch.txt", tk.list_workspace_files())
            tk.reset_sandbox()
            self.assertNotIn("scratch.txt", tk.list_workspace_files())


class TestMultiTurnToolAuditorE2E(unittest.TestCase):
    def test_agent_tools_native_and_json_fallback(self) -> None:
        for mode_name in ("tools", "tools-json"):
            with self.subTest(mock_mode=mode_name):
                metrics, results = run_eval(
                    manifest_path=REPO_ROOT / "benchmark" / "manifest.yaml",
                    modes=["agent-tools"],
                    llm_client=MockLLMClient(mode=mode_name),
                    backend="local",
                )
                m = metrics[0]
                self.assertEqual(m.precision, 1.0)
                self.assertEqual(m.recall, 1.0)
                self.assertEqual(m.clean_fpr, 0.0)
                self.assertEqual(m.exploit_repro_rate, 1.0)
                for res in results["agent-tools"]:
                    self.assertGreater(len(res.tool_trace), 1, f"Empty tool trace for {res.task_id}")
                    d = res.to_dict()
                    self.assertIn("tool_trace", d)
                    self.assertEqual(len(d["tool_trace"]), len(res.tool_trace))


if __name__ == "__main__":
    unittest.main()
