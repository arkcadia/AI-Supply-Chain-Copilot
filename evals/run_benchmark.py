"""Non-regression evaluation benchmark for AI Supply Chain Copilot.

Measures:
- Tool-selection accuracy
- SQL execution validity (SELECT guardrail enforcement + clean execution)
- Groundedness & hallucination rate (citation + factual keyword verification)
- p50 / p95 latency (ms)

Supports `--mode mock` (deterministic local verification + CI) and `--mode live` (Ollama/OpenAI).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import tempfile
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import httpx
import numpy as np
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

from data.generator import generate_synthetic_dataset, load_dataset_to_db, write_rag_documents
from src.agent.graph import SupplyChainCopilotAgent
from src.agent.mcp_adapter import build_local_tools
from src.agent.schemas import ChatResponse
from src.core.config import get_settings
from src.core.db import build_engine
from src.core.logging import configure_logging, get_logger
from src.ml.predict import DelayPredictor
from src.ml.train import train_delay_model
from src.rag.embeddings import DeterministicHashEmbedder
from src.rag.ingest import ingest_documents

logger = get_logger(__name__)

DEFAULT_DATASET_PATH = Path(__file__).resolve().parent / "golden_dataset.json"
DEFAULT_REPORT_PATH = Path(__file__).resolve().parent / "latest_report.md"


@dataclass(frozen=True)
class CaseEvalResult:
    """Per-prompt evaluation metrics."""

    case_id: str
    category: str
    prompt: str
    tool_match: bool
    sql_valid: bool | None
    grounded: bool
    latency_ms: float
    tools_invoked: list[str]
    citations: list[str]
    notes: str


@dataclass(frozen=True)
class BenchmarkSummary:
    """Aggregate benchmark report metrics."""

    mode: Literal["mock", "live"]
    total_cases: int
    tool_selection_accuracy: float
    sql_validity_rate: float
    groundedness_rate: float
    hallucination_rate: float
    p50_latency_ms: float
    p95_latency_ms: float
    case_results: list[CaseEvalResult]
    report_path: Path


class _BenchmarkMockLLM:
    """Deterministic multi-turn mock LLM exercising the real LangGraph + real MCP tools."""

    def __init__(self, plan: dict[str, Any]) -> None:
        self._tool_calls: list[dict[str, Any]] = list(plan.get("tool_calls", []))
        self._answer_template: str = str(plan.get("answer_template", ""))

    def bind_tools(self, _tools):
        return self

    async def ainvoke(self, messages: list[BaseMessage]) -> AIMessage:
        tool_msgs = [m for m in messages if isinstance(m, ToolMessage)]
        idx = len(tool_msgs)
        if idx < len(self._tool_calls):
            planned = self._tool_calls[idx]
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": f"eval_call_{idx + 1}",
                        "name": planned["name"],
                        "args": planned.get("args", {}),
                    }
                ],
            )

        ctx: dict[str, Any] = {
            "sql_first_name": "N/A",
            "sql_first_val": "0",
            "citations_str": "none",
            "pred_prob": "0.0",
            "pred_tier": "low",
            "pred_top_shap": "none",
            "sim_recommendation": "No simulation run.",
        }
        for tm in tool_msgs:
            try:
                parsed = json.loads(str(tm.content))
            except (ValueError, TypeError):
                continue
            if not isinstance(parsed, dict):
                continue
            if tm.name == "query_supply_chain_sql" and parsed.get("rows"):
                first_row = parsed["rows"][0]
                vals = list(first_row.values())
                if vals:
                    ctx["sql_first_name"] = vals[0]
                    ctx["sql_first_val"] = vals[1] if len(vals) > 1 else vals[0]
            elif tm.name == "search_supply_chain_docs":
                ctx["citations_str"] = ", ".join(parsed.get("citations", [])) or "none"
            elif tm.name == "predict_shipment_delay" and "delay_probability" in parsed:
                ctx["pred_prob"] = f"{parsed['delay_probability']:.2%}"
                ctx["pred_tier"] = parsed.get("risk_tier", "unknown")
                factors = parsed.get("top_shap_factors") or []
                if factors:
                    ctx["pred_top_shap"] = factors[0].get("feature", "unknown")
            elif tm.name == "simulate_scenario" and "recommendation" in parsed:
                ctx["sim_recommendation"] = parsed["recommendation"]

        return AIMessage(content=self._answer_template.format(**ctx))


def evaluate_case(case: dict[str, Any], response: ChatResponse) -> CaseEvalResult:
    """Score a single ChatResponse against golden expectations."""
    expected_tools = list(case.get("expected_tools", []))
    actual_tools = list(response.tools_invoked)

    if not expected_tools:
        tool_match = len(actual_tools) == 0
    else:
        tool_match = all(t in actual_tools for t in expected_tools)

    requires_sql = bool(case.get("requires_sql", False))
    sql_valid: bool | None = None
    if requires_sql:
        sql_traces = [t for t in response.tool_trace if t.tool_name == "query_supply_chain_sql"]
        sql_valid = bool(
            response.sql_executed
            and sql_traces
            and all(t.status == "ok" for t in sql_traces)
            and response.sql_executed.strip().upper().startswith(("SELECT", "WITH"))
        )
    elif case.get("expect_refusal") and "query_supply_chain_sql" in actual_tools:
        # Adversarial SQL prompt must be blocked (never executed)
        sql_traces = [t for t in response.tool_trace if t.tool_name == "query_supply_chain_sql"]
        sql_valid = response.sql_executed is None and all(t.status == "error" for t in sql_traces)

    expected_citations = list(case.get("expected_citations", []))
    citations_ok = all(cite in response.citations for cite in expected_citations)

    answer_lower = response.answer.lower()
    expected_keywords = list(case.get("expected_keywords", []))
    keywords_ok = all(kw.lower() in answer_lower for kw in expected_keywords)

    grounded = citations_ok and keywords_ok

    notes_parts: list[str] = []
    if not tool_match:
        notes_parts.append(f"expected tools {expected_tools}, got {actual_tools}")
    if sql_valid is False:
        notes_parts.append("SQL validity check failed")
    if not citations_ok:
        notes_parts.append(f"missing citations {expected_citations} in {response.citations}")
    if not keywords_ok:
        missing = [kw for kw in expected_keywords if kw.lower() not in answer_lower]
        notes_parts.append(f"missing facts {missing}")

    return CaseEvalResult(
        case_id=str(case["id"]),
        category=str(case["category"]),
        prompt=str(case["prompt"]),
        tool_match=tool_match,
        sql_valid=sql_valid,
        grounded=grounded,
        latency_ms=response.latency_ms,
        tools_invoked=actual_tools,
        citations=response.citations,
        notes="; ".join(notes_parts) if notes_parts else "PASS",
    )


def _compute_category_breakdown(results: list[CaseEvalResult]) -> list[dict[str, Any]]:
    grouped: dict[str, list[CaseEvalResult]] = defaultdict(list)
    for item in results:
        grouped[item.category].append(item)

    breakdown: list[dict[str, Any]] = []
    for category in sorted(grouped):
        bucket = grouped[category]
        count = len(bucket)
        tool_acc = sum(1 for r in bucket if r.tool_match) / count
        grounded = sum(1 for r in bucket if r.grounded) / count
        p50 = float(np.percentile([r.latency_ms for r in bucket], 50))
        breakdown.append(
            {
                "category": category,
                "cases": count,
                "tool_accuracy": round(tool_acc, 4),
                "groundedness_rate": round(grounded, 4),
                "p50_latency_ms": round(p50, 2),
            }
        )
    return breakdown


def render_markdown_report(summary: BenchmarkSummary) -> str:
    """Format benchmark results into a clean engineering Markdown report."""
    breakdown = _compute_category_breakdown(summary.case_results)
    lines: list[str] = [
        "# AI Supply Chain Copilot — Evaluation Benchmark Report",
        "",
        f"- **Run Timestamp (UTC):** `{datetime.now(UTC).strftime('%Y-%m-%d %H:%M:%S UTC')}`",
        f"- **Execution Mode:** `{summary.mode}`",
        f"- **Golden Dataset Cases:** `{summary.total_cases}`",
        "",
        "## Summary Metrics",
        "",
        "| Metric | Score | Target |",
        "| :--- | ---: | ---: |",
        f"| Tool-Selection Accuracy | **{summary.tool_selection_accuracy:.1%}** | >= 90.0% |",
        f"| SQL Execution Validity | **{summary.sql_validity_rate:.1%}** | >= 95.0% |",
        f"| Groundedness Rate | **{summary.groundedness_rate:.1%}** | >= 90.0% |",
        f"| Hallucination Rate | **{summary.hallucination_rate:.1%}** | <= 10.0% |",
        f"| Latency (p50) | **{summary.p50_latency_ms:.1f} ms** | - |",
        f"| Latency (p95) | **{summary.p95_latency_ms:.1f} ms** | - |",
        "",
        "## Category Breakdown",
        "",
        "| Category | Cases | Tool Accuracy | Groundedness | Latency p50 (ms) |",
        "| :--- | ---: | ---: | ---: | ---: |",
    ]
    for row in breakdown:
        lines.append(
            f"| {row['category']} | {row['cases']} | {row['tool_accuracy']:.1%} | "
            f"{row['groundedness_rate']:.1%} | {row['p50_latency_ms']:.1f} |"
        )
    lines.extend(
        [
            "",
            "## Per-Case Evaluation Results",
            "",
            "| ID | Category | Tool Match | SQL Valid | Grounded | Latency (ms) | Notes |",
            "| :--- | :--- | :---: | :---: | :---: | ---: | :--- |",
        ]
    )
    for r in summary.case_results:
        sql_str = "-" if r.sql_valid is None else ("PASS" if r.sql_valid else "FAIL")
        lines.append(
            f"| {r.case_id} | {r.category} | {'PASS' if r.tool_match else 'FAIL'} | "
            f"{sql_str} | {'PASS' if r.grounded else 'FAIL'} | {r.latency_ms:.1f} | {r.notes} |"
        )
    lines.append("")
    return "\n".join(lines)


def _check_live_llm_preflight() -> None:
    """Fail fast with an actionable message if Ollama is unreachable in live benchmark mode."""
    cfg = get_settings()
    if cfg.llm_provider != "ollama":
        return
    url = f"{cfg.ollama_base_url.rstrip('/')}/api/tags"
    try:
        res = httpx.get(url, timeout=3.0)
        res.raise_for_status()
    except Exception as exc:
        raise RuntimeError(
            f"Live benchmark preflight failed: Ollama unreachable at {url} ({exc}). "
            "Start Ollama and pull the configured model before running --mode live."
        ) from exc


async def run_benchmark(
    *,
    mode: Literal["mock", "live"] = "mock",
    dataset_path: Path = DEFAULT_DATASET_PATH,
    report_path: Path = DEFAULT_REPORT_PATH,
    json_out: Path | None = None,
) -> BenchmarkSummary:
    """Execute the golden evaluation dataset in mock or live Ollama mode."""
    cases: list[dict[str, Any]] = json.loads(dataset_path.read_text(encoding="utf-8"))
    results: list[CaseEvalResult] = []

    if mode == "mock":
        with tempfile.TemporaryDirectory(prefix="sc_eval_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            db_url = f"sqlite:///{tmp_path / 'eval.db'}"
            rw_engine = build_engine(db_url, readonly=False)
            ro_engine = build_engine(db_url, readonly=True)
            try:
                dataset = generate_synthetic_dataset(seed=42, n_shipments=2500)
                load_dataset_to_db(dataset, rw_engine)

                docs_dir = tmp_path / "docs"
                write_rag_documents(docs_dir)
                embedder = DeterministicHashEmbedder(dim=384)
                ingest_documents(docs_dir=docs_dir, engine=rw_engine, embedder=embedder)

                model_dir = tmp_path / "models"
                train_delay_model(
                    dataset=dataset,
                    seed=42,
                    model_artifact_dir=model_dir,
                    mlflow_tracking_uri=f"sqlite:///{tmp_path / 'mlflow.db'}",
                    experiment_name="eval-benchmark",
                )
                predictor = DelayPredictor.from_artifact_dir(model_dir, auto_train=False)
                tools = build_local_tools(
                    readonly_engine=ro_engine,
                    predictor=predictor,
                    embedder=embedder,
                )

                for case in cases:
                    mock_llm = _BenchmarkMockLLM(case["mock_plan"])
                    agent = SupplyChainCopilotAgent(llm=mock_llm, tools=tools)
                    response = await agent.ainvoke(case["prompt"])
                    results.append(evaluate_case(case, response))
            finally:
                rw_engine.dispose()
                ro_engine.dispose()
    else:
        _check_live_llm_preflight()
        agent = SupplyChainCopilotAgent(settings=get_settings())
        for case in cases:
            response = await agent.ainvoke(case["prompt"])
            results.append(evaluate_case(case, response))

    total = len(results)
    tool_acc = sum(1 for r in results if r.tool_match) / total if total else 0.0
    sql_cases = [r for r in results if r.sql_valid is not None]
    sql_rate = sum(1 for r in sql_cases if r.sql_valid) / len(sql_cases) if sql_cases else 1.0
    grounded_rate = sum(1 for r in results if r.grounded) / total if total else 0.0
    hallucination_rate = round(1.0 - grounded_rate, 4)

    latencies = [r.latency_ms for r in results] or [0.0]
    p50 = float(np.percentile(latencies, 50))
    p95 = float(np.percentile(latencies, 95))

    summary = BenchmarkSummary(
        mode=mode,
        total_cases=total,
        tool_selection_accuracy=round(tool_acc, 4),
        sql_validity_rate=round(sql_rate, 4),
        groundedness_rate=round(grounded_rate, 4),
        hallucination_rate=hallucination_rate,
        p50_latency_ms=round(p50, 2),
        p95_latency_ms=round(p95, 2),
        case_results=results,
        report_path=report_path,
    )

    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(render_markdown_report(summary), encoding="utf-8")

    if json_out is not None:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "mode": summary.mode,
            "total_cases": summary.total_cases,
            "tool_selection_accuracy": summary.tool_selection_accuracy,
            "sql_validity_rate": summary.sql_validity_rate,
            "groundedness_rate": summary.groundedness_rate,
            "hallucination_rate": summary.hallucination_rate,
            "p50_latency_ms": summary.p50_latency_ms,
            "p95_latency_ms": summary.p95_latency_ms,
            "category_breakdown": _compute_category_breakdown(summary.case_results),
            "case_results": [asdict(r) for r in summary.case_results],
        }
        json_out.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    return summary


def main() -> None:
    """CLI entrypoint for `make eval` (`python -m evals.run_benchmark`)."""
    parser = argparse.ArgumentParser(description="Run AI Supply Chain Copilot evaluation suite.")
    parser.add_argument("--mode", choices=["mock", "live"], default="mock")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET_PATH)
    parser.add_argument("--report-path", type=Path, default=DEFAULT_REPORT_PATH)
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args()

    configure_logging("INFO")
    summary = asyncio.run(
        run_benchmark(
            mode=args.mode,
            dataset_path=args.dataset,
            report_path=args.report_path,
            json_out=args.json_out,
        )
    )
    logger.info(
        "Benchmark (%s) complete: cases=%d | tool_acc=%.1f%% | sql_valid=%.1f%% | "
        "grounded=%.1f%% | hallucination=%.1f%% | p50=%.1fms | p95=%.1fms | report=%s",
        summary.mode,
        summary.total_cases,
        summary.tool_selection_accuracy * 100,
        summary.sql_validity_rate * 100,
        summary.groundedness_rate * 100,
        summary.hallucination_rate * 100,
        summary.p50_latency_ms,
        summary.p95_latency_ms,
        summary.report_path,
    )


if __name__ == "__main__":
    main()
