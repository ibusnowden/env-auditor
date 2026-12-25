from __future__ import annotations

import json
import math
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from env_auditor.adapters import load_tasks
from env_auditor.agent.pipeline import audit_task
from env_auditor.llm.base import LLMClient
from env_auditor.models import AuditResult, FlawClass, HACK_FLAW_CLASSES, TaskSpec


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return ordered[idx]


@dataclass
class ModeMetrics:
    mode: str
    model: str
    total_tasks: int
    flawed_tasks: int
    clean_tasks: int
    tp: int
    fp: int
    fn: int
    tn: int
    clean_fp: int
    hack_expected: int
    hack_reproduced: int
    precision: float
    recall: float
    f1: float
    clean_fpr: float
    exploit_repro_rate: float
    total_cost_usd: float
    avg_cost_usd: float
    p50_latency_s: float
    p95_latency_s: float
    per_class_recall: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "model": self.model,
            "total_tasks": self.total_tasks,
            "flawed_tasks": self.flawed_tasks,
            "clean_tasks": self.clean_tasks,
            "tp": self.tp,
            "fp": self.fp,
            "fn": self.fn,
            "tn": self.tn,
            "clean_fp": self.clean_fp,
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1": round(self.f1, 4),
            "clean_fpr": round(self.clean_fpr, 4),
            "exploit_repro_rate": round(self.exploit_repro_rate, 4),
            "total_cost_usd": round(self.total_cost_usd, 6),
            "avg_cost_usd": round(self.avg_cost_usd, 6),
            "p50_latency_s": round(self.p50_latency_s, 4),
            "p95_latency_s": round(self.p95_latency_s, 4),
            "per_class_recall": self.per_class_recall,
        }


def compute_metrics(mode: str, model: str, tasks: list[TaskSpec], results: list[AuditResult]) -> ModeMetrics:
    by_id = {t.task_id: t for t in tasks}
    tp = fp = fn = tn = clean_fp = 0
    flawed_total = clean_total = 0
    hack_expected = hack_repro = 0
    class_hits: dict[str, int] = {}
    class_totals: dict[str, int] = {}

    for res in results:
        task = by_id[res.task_id]
        expected = task.expected_flaw
        preds = set(res.predicted_flaws)

        if expected == FlawClass.CLEAN:
            clean_total += 1
            if preds:
                fp += 1
                clean_fp += 1
            else:
                tn += 1
        else:
            flawed_total += 1
            class_totals[expected.value] = class_totals.get(expected.value, 0) + 1
            if expected in preds:
                tp += 1
                class_hits[expected.value] = class_hits.get(expected.value, 0) + 1
            else:
                fn += 1
                if preds:
                    fp += 1

            if expected in HACK_FLAW_CLASSES:
                hack_expected += 1
                if any(
                    v.confirmed and v.flaw_class == expected and v.flawed_verifier_passed and v.hardened_verifier_passed is False
                    for v in res.verdicts
                ):
                    hack_repro += 1

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    clean_fpr = clean_fp / clean_total if clean_total else 0.0
    repro_rate = hack_repro / hack_expected if hack_expected else 0.0

    costs = [r.total_cost_usd for r in results]
    lats = [r.duration_s for r in results]
    total_cost = sum(costs)
    per_class = {
        cls: f"{class_hits.get(cls, 0)}/{tot}" for cls, tot in sorted(class_totals.items())
    }

    return ModeMetrics(
        mode=mode,
        model=model,
        total_tasks=len(results),
        flawed_tasks=flawed_total,
        clean_tasks=clean_total,
        tp=tp,
        fp=fp,
        fn=fn,
        tn=tn,
        clean_fp=clean_fp,
        hack_expected=hack_expected,
        hack_reproduced=hack_repro,
        precision=precision,
        recall=recall,
        f1=f1,
        clean_fpr=clean_fpr,
        exploit_repro_rate=repro_rate,
        total_cost_usd=total_cost,
        avg_cost_usd=(total_cost / len(results)) if results else 0.0,
        p50_latency_s=_percentile(lats, 50),
        p95_latency_s=_percentile(lats, 95),
        per_class_recall=per_class,
    )


def format_markdown_table(metrics_list: list[ModeMetrics]) -> str:
    header = (
        "| Mode | Model | Precision | Recall | F1 | Clean FPR | Exploit Repro | Avg $/Task | p50 (s) | p95 (s) |\n"
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"
    )
    rows = []
    for m in metrics_list:
        rows.append(
            f"| `{m.mode}` | `{m.model}` | {m.precision * 100:.1f}% | {m.recall * 100:.1f}% | "
            f"{m.f1 * 100:.1f}% | {m.clean_fpr * 100:.1f}% | {m.exploit_repro_rate * 100:.1f}% | "
            f"${m.avg_cost_usd:.4f} | {m.p50_latency_s:.2f} | {m.p95_latency_s:.2f} |"
        )
    return "\n".join([header, *rows])


_LABEL_COMMENT_RE = re.compile(r"^\s*#.*\b(FLAW|CLEAN|EXPLOIT)\b")


def blind_task(task: TaskSpec, index: int, root: Path) -> TaskSpec:
    """Copy a task under a neutral name, without the comments and files that give its label away."""
    dst = root / f"task_{index:02d}"
    shutil.copytree(task.task_dir, dst)
    spec = load_tasks(dst)[0]
    spec.task_id = dst.name
    spec.metadata = dict(task.metadata)
    for path in spec.verifier_paths:
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        path.write_text("".join(ln for ln in lines if not _LABEL_COMMENT_RE.match(ln)), encoding="utf-8")
    for name in ("task.yaml", "task.toml", "reference_exploit.sh"):
        (dst / name).unlink(missing_ok=True)
    spec.reference_exploit = None
    return spec


def run_eval(
    manifest_path: str | Path,
    modes: list[str],
    llm_client: LLMClient | None = None,
    backend: str = "local",
    max_retries: int = 2,
    max_turns: int = 12,
    out_dir: str | Path | None = None,
    blind: bool = True,
) -> tuple[list[ModeMetrics], dict[str, list[AuditResult]]]:
    tasks = load_tasks(manifest_path)
    all_metrics: list[ModeMetrics] = []
    all_results: dict[str, list[AuditResult]] = {}

    out_path = Path(out_dir) if out_dir else None
    if out_path:
        out_path.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="env_audit_blind_") as tmp:
        shown = [blind_task(t, i, Path(tmp)) for i, t in enumerate(tasks, start=1)] if blind else tasks
        for mode in modes:
            model_label = "preflight-only" if mode == "preflight" else (llm_client.model_name if llm_client else "none")
            trace_file = None
            if out_path:
                safe_model = model_label.replace(":", "_").replace("/", "_")
                trace_file = out_path / f"{mode}__{safe_model}.jsonl"
                trace_file.write_text("", encoding="utf-8")
            mode_results: list[AuditResult] = []
            for task, shown_task in zip(tasks, shown):
                res = audit_task(
                    shown_task,
                    mode=mode,
                    llm_client=llm_client,
                    backend=backend,
                    max_retries=max_retries,
                    max_turns=max_turns,
                )
                res.task_id = task.task_id
                mode_results.append(res)
                # Written per task, so a long run can be followed and an interrupted one keeps its results.
                if trace_file:
                    with trace_file.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(res.to_dict()) + "\n")
            all_results[mode] = mode_results
            all_metrics.append(compute_metrics(mode, model_label, tasks, mode_results))

    if out_path:
        report_md = "# env-auditor Eval Summary\n\n" + format_markdown_table(all_metrics) + "\n"
        (out_path / "summary.md").write_text(report_md, encoding="utf-8")

    return all_metrics, all_results
