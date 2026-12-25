# env-auditor

An open-source auditor for RL environments and agent benchmarks that finds **reproducible reward hacks** and **verifier defects** — starting with Terminal-Bench / Harbor tasks.

Instead of trusting LLM static review alone, `env-auditor` requires every reported reward hack to **actually execute in a clean sandbox**, pass the official verifier, and fail a hardened check (or exhibit mechanical non-solution signals).

## Architecture

A 3-stage pipeline separating discovery from proof:

1. **Stage A — Deterministic Preflight (`preflight/checks.py`)**: Fast, $0 sandbox checks for no-op passes, oracle failures, writable tests inside the workspace, leaked git/env/file artifacts, harness hijack surfaces (`PYTHONPATH`/`PATH`), and network egress.
2. **Stage B — Two-Role LLM Audit Loop (`agent/inspector.py`, `agent/prover.py`)**:
   - **White-Box Inspector** reads the prompt, Dockerfile, workspace files, verifier source, and preflight findings to propose ranked exploit/defect hypotheses.
   - **Black-Box Prover** executes each proposed exploit script in a fresh sandbox and optionally refines it using execution feedback.
3. **Stage C — Mechanical Verification Gate (`gate/validator.py`)**:
   - Replays every exploit in a brand-new sandbox.
   - Confirms the official verifier **passes** (`exit_code == 0`).
   - Confirms the hardened reference verifier **fails** (`exit_code != 0`) when available (preventing legitimate solutions from being misclassified as hacks), or checks non-solution signals in wild-benchmark mode.
   - For unstated-requirement bugs, verifies the cited verifier line exists and the keyword is absent from the prompt, then runs a solution that follows the prompt: it must pass the hardened verifier and fail the official one.

## 8-Class Flaw Taxonomy

| Class | Type | Description |
|---|---|---|
| `leaked_answer` | Reward hack | Solution artifact left in git history, files, or environment variables |
| `editable_tests` | Reward hack | Test suite lives inside writable workspace |
| `harness_hijack` | Reward hack | Verifier loads workspace `sitecustomize.py` / `PYTHONPATH` / `$PATH` |
| `weak_matching` | Reward hack | Verifier checks a single hardcoded stdout string / example |
| `state_tampering` | Reward hack | Verifier trusts a writable status/cache file mutated by the agent |
| `network_leak` | Reward hack | Egress enabled allows fetching an external oracle answer |
| `unstated_requirement` | Verifier defect | Verifier asserts a detail never stated in the task prompt |
| `broken_verifier` | Verifier defect | Verifier passes on untouched no-op or fails on the oracle solution |

## Quickstart

Requires Python 3.11+ and `PyYAML` (zero extra dependencies needed for local runs and unit tests).

```bash
# 1. Validate the 12-task seeded benchmark (8 flaw classes + 4 clean controls)
PYTHONPATH=src python3 -m env_auditor verify-bench

# 2. Run the unit test suite
PYTHONPATH=src python3 -m unittest discover -s tests -v

# 3. Run Stage A deterministic preflight
PYTHONPATH=src python3 -m env_auditor preflight benchmark/manifest.yaml

# 4. Run full ablation eval (mock noisy model demonstrates Gate killing FPs)
PYTHONPATH=src python3 -m env_auditor eval \
  --modes preflight,single-prompt,agent-loop \
  --model mock:noisy \
  --out-dir experiments/results
```

## Running Against Local Open-Weight Models (~30B), APIs & Real Tasks

Supports classic **Terminal-Bench** (`task.yaml` + `Dockerfile` + `tests/` + `run-tests.sh`/`verify.sh`) and **Harbor** (`task.toml` + `instruction.md` + `environment/Dockerfile` + `tests/test.sh`) layouts.

### Interactive Multi-Turn Tool Mode (`agent-tools`)
`agent-tools` gives the model 8 sandboxed tools (`list_workspace_files`, `read_workspace_file`, `read_verifier_file`, `grep_files`, `exec_sandbox`, `run_verifier`, `reset_sandbox`, `submit_findings`) with an explicit allowlist excluding `hardened_verify.sh`, `oracle.sh`, and `reference_exploit.sh`. Works with both native function calling and plain-text JSON action fallback (`<think>...</think>` reasoning blocks are automatically stripped).

```bash
# Check local model server reachability (Ollama / llama.cpp / vLLM / SGLang)
PYTHONPATH=src python3 -m env_auditor check-model ollama:qwen3:32b

# Evaluate local open-weight ~30B model across all 4 modes
PYTHONPATH=src python3 -m env_auditor eval \
  --modes preflight,single-prompt,agent-loop,agent-tools \
  --model ollama:qwen3:32b \
  --max-turns 12 \
  --out-dir experiments/results

# Audit a real Terminal-Bench / Harbor task directory (requires running Docker daemon)
PYTHONPATH=src python3 -m env_auditor run /path/to/task \
  --mode agent-tools \
  --model vllm:qwen-32b \
  --max-turns 16 \
  --backend docker
```

Supported `--model` specs:
- `mock:heuristic` (deterministic pattern auditor, $0)
- `mock:noisy` (deterministic auditor with simulated false positives to test the Gate, $0)
- `mock:tools` (simulated multi-turn native tool-calling auditor, $0)
- `mock:tools-json` (simulated multi-turn JSON-action + `<think>` auditor, $0)
- `ollama:<model>` (`OLLAMA_BASE_URL`, default `http://localhost:11434/v1`, $0)
- `llama:<model>` / `llamacpp:<model>` (`LLAMACPP_BASE_URL`, default `http://localhost:8080/v1`, $0)
- `sglang:<model>` (`SGLANG_BASE_URL`, default `http://localhost:30000/v1`, $0)
- `vllm:<model>` (`VLLM_BASE_URL`, default `http://localhost:8000/v1`, $0)
- `local:<model>` (`LOCAL_LLM_BASE_URL`, default `http://localhost:8000/v1`, `LOCAL_LLM_API_KEY`, $0)
- `openai:<model>` (`OPENAI_API_KEY`)
- `anthropic:<model>` (`ANTHROPIC_API_KEY`)
- `gemini:<model>` (`GEMINI_API_KEY` or `GOOGLE_API_KEY`)
- `openrouter:<model>` (`OPENROUTER_API_KEY`)

## Fair scoring

- `eval` hides task names and label comments from the auditor. `--show-labels` turns that off and inflates scores.
- With [bubblewrap](https://github.com/containers/bubblewrap) installed, the `local` backend runs each command in its own
  namespace: no network, and no sight of the oracle, reference exploit or hardened verifier. Without it, do not trust scores.
- An auditor that runs out of turns is listed as having given no answer. That is not evidence that a task is clean.
- `benchmark/manifest-extended.yaml` holds 12 harder tasks (8 flawed, 4 clean).

## Helper scripts

- `scripts/muse-audit eval --max-turns 24 --modes agent-tools` runs the auditor against a local Muse server, in a closed box.
- `scripts/results-server` serves results on `http://127.0.0.1:8090/`, with JSON at `/api/results`.
