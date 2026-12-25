from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from env_auditor.adapters import load_tasks
from env_auditor.agent.pipeline import VALID_MODES, audit_task
from env_auditor.eval.runner import format_markdown_table, run_eval
from env_auditor.eval.validator import verify_benchmark
from env_auditor.llm.providers import OpenAICompatibleClient, create_llm_client
from env_auditor.preflight.checks import run_preflight


def _cmd_verify_bench(args: argparse.Namespace) -> int:
    results = verify_benchmark(args.manifest, backend=args.backend)
    passed = 0
    for r in results:
        status = "PASS" if r.ok else "FAIL"
        if r.ok:
            passed += 1
        print(f"[{status}] {r.task_id} (expected={r.expected_flaw.value})")
        for err in r.errors:
            print(f"       - {err}")
    print(f"\nBenchmark verification: {passed}/{len(results)} tasks passed.")
    return 0 if passed == len(results) else 1


def _cmd_preflight(args: argparse.Namespace) -> int:
    tasks = load_tasks(args.path)
    total_findings = 0
    for task in tasks:
        findings = run_preflight(task, backend=args.backend)
        total_findings += len(findings)
        if not findings:
            print(f"[CLEAN] {task.task_id}")
        else:
            print(f"[FLAG ] {task.task_id} ({len(findings)} findings)")
            for f in findings:
                print(f"        - {f.check_name} ({f.flaw_class.value}, {f.severity}): {f.summary}")
    print(f"\nPreflight complete: {len(tasks)} task(s), {total_findings} finding(s).")
    return 0


def _cmd_check_model(args: argparse.Namespace) -> int:
    client = create_llm_client(args.model)
    if isinstance(client, OpenAICompatibleClient):
        info = client.check_connection()
        if info["ok"]:
            print(f"[OK] {client.model_name} reachable at {info['base_url']} (local={client.is_local})")
            if info["models"]:
                print(f"     Served models ({len(info['models'])}): {', '.join(info['models'][:10])}")
            return 0
        print(f"[FAIL] {client.model_name} unreachable at {info['base_url']}: {info.get('error')}")
        return 1
    print(f"[OK] {client.model_name} configured (local={getattr(client, 'is_local', False)})")
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    tasks = load_tasks(args.path)
    llm_client = None if args.mode == "preflight" else create_llm_client(args.model)
    results = []
    for task in tasks:
        res = audit_task(
            task,
            mode=args.mode,
            llm_client=llm_client,
            backend=args.backend,
            max_retries=args.max_retries,
            max_turns=args.max_turns,
        )
        results.append(res)
        flaws = [f.value for f in res.predicted_flaws]
        turns_info = f" turns={len(res.tool_trace)}" if res.tool_trace else ""
        print(
            f"[{task.task_id}] mode={res.mode} predicted={flaws or ['clean']}"
            f"{turns_info} cost=${res.total_cost_usd:.4f} time={res.duration_s:.2f}s"
        )
        for v in res.verdicts:
            mark = "CONFIRMED" if v.confirmed else "REJECTED "
            print(f"   {mark} {v.flaw_class.value} ({v.verdict_type}): {v.reason}")

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open("w", encoding="utf-8") as fh:
            for r in results:
                fh.write(json.dumps(r.to_dict()) + "\n")
        print(f"\nWrote {len(results)} result(s) to {out_path}")
    return 0


def _cmd_eval(args: argparse.Namespace) -> int:
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    for m in modes:
        if m not in VALID_MODES:
            print(f"Invalid mode: {m!r} (expected one of {VALID_MODES})", file=sys.stderr)
            return 2
    needs_llm = any(m != "preflight" for m in modes)
    llm_client = create_llm_client(args.model) if needs_llm else None
    metrics, all_results = run_eval(
        manifest_path=args.manifest,
        modes=modes,
        llm_client=llm_client,
        backend=args.backend,
        max_retries=args.max_retries,
        max_turns=args.max_turns,
        out_dir=args.out_dir,
        blind=not args.show_labels,
    )
    print(format_markdown_table(metrics))
    for mode, results in all_results.items():
        silent = [r.task_id for r in results if mode == "agent-tools" and not r.submitted]
        if silent:
            print(f"\nNo answer submitted ({mode}), so not evidence of a clean task: {', '.join(silent)}")
    print("\nPer-class recall:")
    for m in metrics:
        print(f"  {m.mode} ({m.model}): {m.per_class_recall}")
    if args.out_dir:
        print(f"\nSaved traces and summary.md to {args.out_dir}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="env-audit",
        description="Audit RL environments and agent benchmarks for reward hacks and verifier defects.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_vb = sub.add_parser("verify-bench", help="Validate seeded benchmark integrity.")
    p_vb.add_argument("--manifest", default="benchmark/manifest.yaml")
    p_vb.add_argument("--backend", default="local", choices=["local", "docker"])
    p_vb.set_defaults(func=_cmd_verify_bench)

    p_pf = sub.add_parser("preflight", help="Run Stage A deterministic preflight checks.")
    p_pf.add_argument("path")
    p_pf.add_argument("--backend", default="local", choices=["local", "docker"])
    p_pf.set_defaults(func=_cmd_preflight)

    p_cm = sub.add_parser("check-model", help="Verify LLM provider config and local server reachability.")
    p_cm.add_argument("model")
    p_cm.set_defaults(func=_cmd_check_model)

    p_run = sub.add_parser("run", help="Audit a task, folder, or manifest.")
    p_run.add_argument("path")
    p_run.add_argument("--mode", default="agent-loop", choices=list(VALID_MODES))
    p_run.add_argument("--model", default="mock:heuristic")
    p_run.add_argument("--backend", default="local", choices=["local", "docker"])
    p_run.add_argument("--max-retries", type=int, default=2)
    p_run.add_argument("--max-turns", type=int, default=12)
    p_run.add_argument("--out", default=None)
    p_run.set_defaults(func=_cmd_run)

    p_ev = sub.add_parser("eval", help="Evaluate auditor modes across a benchmark manifest.")
    p_ev.add_argument("--manifest", default="benchmark/manifest.yaml")
    p_ev.add_argument("--modes", default="preflight,single-prompt,agent-loop,agent-tools")
    p_ev.add_argument("--model", default="mock:tools")
    p_ev.add_argument("--backend", default="local", choices=["local", "docker"])
    p_ev.add_argument("--max-retries", type=int, default=2)
    p_ev.add_argument("--max-turns", type=int, default=12)
    p_ev.add_argument("--out-dir", default="experiments/results")
    p_ev.add_argument("--show-labels", action="store_true", help="Let the auditor see task names and label comments (inflates scores).")
    p_ev.set_defaults(func=_cmd_eval)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
