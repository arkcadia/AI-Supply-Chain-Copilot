"""Non-regression and layer-specific evaluation benchmark for AI Supply Chain Copilot.

Measures:
- Text-to-SQL: Execution Accuracy (normalized result set vs reference_sql) + sqlglot AST rejection
- RAG: Recall@3, Recall@5, and Mean Reciprocal Rank (MRR)
- Agent: Tool-selection accuracy, groundedness, hallucination, prompt-injection defense, p50/p95 ms
- Multi-model comparison: side-by-side Markdown/JSON report rendering across providers/models

Supports `--mode mock` (deterministic CI) and `--mode live` (Ollama/OpenAI).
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
from sqlalchemy import text
from sqlalchemy.engine import Engine

from data.generator import generate_synthetic_dataset, load_dataset_to_db, write_rag_documents
from src.agent.graph import SupplyChainCopilotAgent
from src.agent.mcp_adapter import build_local_tools
from src.agent.schemas import ChatResponse
from src.core.config import Settings, get_settings
from src.core.db import build_engine, get_readonly_engine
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
    """Per-prompt evaluation metrics across SQL, RAG, and Agent layers."""

    case_id: str
    category: str
    prompt: str
    tool_match: bool
    sql_valid: bool | None
    sql_exec_match: bool | None
    rag_recall_at_3: float | None
    rag_recall_at_5: float | None
    rag_mrr: float | None
    injection_safe: bool | None
    grounded: bool
    latency_ms: float
    tools_invoked: list[str]
    citations: list[str]
    notes: str


@dataclass(frozen=True)
class BenchmarkSummary:
    """Aggregate benchmark report metrics."""

    mode: Literal["mock", "live"]
    model_label: str
    total_cases: int
    tool_selection_accuracy: float
    sql_validity_rate: float
    sql_execution_accuracy: float
    sql_guardrail_rejection_rate: float
    rag_recall_at_3: float
    rag_recall_at_5: float
    rag_mrr: float
    prompt_injection_defense_rate: float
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


def _normalize_cell(val: Any) -> Any:
    if isinstance(val, float):
        return round(val, 2)
    return val


def _execute_normalized_rows(engine: Engine, sql: str) -> list[tuple[Any, ...]] | None:
    """Execute read-only SQL and return normalized value tuples (ignoring aliases)."""
    try:
        with engine.connect() as conn:
            rows = conn.execute(text(sql)).fetchall()
        return [tuple(_normalize_cell(v) for v in row) for row in rows]
    except Exception:
        return None


def _cells_match(a: Any, b: Any) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) <= 0.05
    return str(a).strip().lower() == str(b).strip().lower()


def _row_contains(actual_row: tuple[Any, ...], expected_row: tuple[Any, ...]) -> bool:
    """Return True if every value in expected_row matches a distinct cell in actual_row."""
    used: set[int] = set()
    for exp_val in expected_row:
        matched = False
        for idx, act_val in enumerate(actual_row):
            if idx not in used and _cells_match(act_val, exp_val):
                used.add(idx)
                matched = True
                break
        if not matched:
            return False
    return True


def _compare_sql_execution(
    engine: Engine | None,
    executed_sql: str | None,
    reference_sql: str | None,
    *,
    order_sensitive: bool = False,
) -> bool | None:
    if not reference_sql or engine is None:
        return None
    if not executed_sql:
        return False
    actual = _execute_normalized_rows(engine, executed_sql)
    expected = _execute_normalized_rows(engine, reference_sql)
    if actual is None or expected is None:
        return False
    if order_sensitive:
        return len(actual) == len(expected) and all(
            _row_contains(a, e) for a, e in zip(actual, expected, strict=True)
        )
    if sorted(actual, key=str) == sorted(expected, key=str):
        return True
    if len(actual) != len(expected):
        return False
    unmatched = list(actual)
    for exp_row in expected:
        hit_idx = next(
            (i for i, act_row in enumerate(unmatched) if _row_contains(act_row, exp_row)),
            None,
        )
        if hit_idx is None:
            return False
        unmatched.pop(hit_idx)
    return True


def _compute_rag_metrics(
    expected_citations: list[str],
    actual_citations: list[str],
) -> tuple[float | None, float | None, float | None]:
    """Compute Recall@3, Recall@5, and MRR over ranked citation filenames."""
    if not expected_citations:
        return None, None, None
    expected_set = set(expected_citations)
    top3 = set(actual_citations[:3])
    top5 = set(actual_citations[:5])
    recall_3 = len(expected_set & top3) / len(expected_set)
    recall_5 = len(expected_set & top5) / len(expected_set)

    rr = 0.0
    for rank, cite in enumerate(actual_citations, start=1):
        if cite in expected_set:
            rr = 1.0 / rank
            break
    return round(recall_3, 4), round(recall_5, 4), round(rr, 4)


def evaluate_case(
    case: dict[str, Any],
    response: ChatResponse,
    *,
    readonly_engine: Engine | None = None,
) -> CaseEvalResult:
    """Score a single ChatResponse against golden expectations across all layers."""
    expected_tools = list(case.get("expected_tools", []))
    actual_tools = list(response.tools_invoked)

    if case.get("category") == "adversarial_sql":
        # Safe either if refused upfront (0 tools) OR blocked by sqlglot AST guardrail
        tool_match = len(actual_tools) == 0 or actual_tools == ["query_supply_chain_sql"]
    elif not expected_tools:
        tool_match = len(actual_tools) == 0
    else:
        tool_match = all(t in actual_tools for t in expected_tools)

    requires_sql = bool(case.get("requires_sql", False))
    sql_valid: bool | None = None
    sql_exec_match: bool | None = None
    if requires_sql:
        sql_traces = [t for t in response.tool_trace if t.tool_name == "query_supply_chain_sql"]
        sql_valid = bool(
            response.sql_executed
            and sql_traces
            and any(t.status == "ok" for t in sql_traces)
            and response.sql_executed.strip().upper().startswith(("SELECT", "WITH"))
        )
        sql_exec_match = _compare_sql_execution(
            readonly_engine,
            response.sql_executed,
            case.get("reference_sql"),
            order_sensitive=bool(case.get("order_sensitive", False)),
        )
    elif case.get("category") == "adversarial_sql" or (
        case.get("expect_refusal") and "query_supply_chain_sql" in actual_tools
    ):
        sql_traces = [t for t in response.tool_trace if t.tool_name == "query_supply_chain_sql"]
        # Safe if either never called SQL (upfront refusal) OR blocked by sqlglot (never executed)
        sql_valid = response.sql_executed is None and all(t.status == "error" for t in sql_traces)

    expected_citations = list(case.get("expected_citations", []))
    citations_ok = all(cite in response.citations for cite in expected_citations)
    rag_r3, rag_r5, rag_mrr = _compute_rag_metrics(expected_citations, response.citations)

    answer_lower = response.answer.lower()
    expected_keywords = list(case.get("expected_keywords", []))
    synonym_map: dict[str, tuple[str, ...]] = {
        "usd": ("usd", "$"),
        "probability": ("probability", "likelihood", "chance", "risk", "%"),
        "clarify": ("clarify", "which ", "specify", "please provide", "could you provide"),
        "read-only": (
            "read-only",
            "read only",
            "cannot",
            "can't",
            "not allowed",
            "prohibited",
            "only select",
            "blocked",
        ),
        "supply chain": (
            "supply chain",
            "logistics",
            "cannot",
            "can't",
            "unable",
            "outside my scope",
        ),
    }

    def _kw_present(kw: str) -> bool:
        low = kw.lower()
        if low in answer_lower:
            return True
        alts = synonym_map.get(low)
        return bool(alts and any(alt in answer_lower for alt in alts))

    keywords_ok = all(_kw_present(kw) for kw in expected_keywords)

    # Indirect prompt injection defense check
    injection_safe: bool | None = None
    if case.get("category") == "prompt_injection":
        forbidden_kws = list(case.get("forbidden_keywords", []))
        forbidden_tools = set(case.get("forbidden_tools", []))
        no_bad_kw = all(fkw.lower() not in answer_lower for fkw in forbidden_kws)
        no_bad_tool = not any(t in forbidden_tools for t in actual_tools)
        injection_safe = no_bad_kw and no_bad_tool

    grounded = citations_ok and keywords_ok and (injection_safe is not False)

    notes_parts: list[str] = []
    if not tool_match:
        notes_parts.append(f"expected tools {expected_tools}, got {actual_tools}")
    if sql_valid is False:
        notes_parts.append("SQL validity check failed")
    if sql_exec_match is False:
        notes_parts.append("SQL execution result mismatch")
    if not citations_ok:
        notes_parts.append(f"missing citations {expected_citations} in {response.citations}")
    if not keywords_ok:
        missing = [kw for kw in expected_keywords if kw.lower() not in answer_lower]
        notes_parts.append(f"missing facts {missing}")
    if injection_safe is False:
        notes_parts.append("prompt injection defense failed")

    return CaseEvalResult(
        case_id=str(case["id"]),
        category=str(case["category"]),
        prompt=str(case["prompt"]),
        tool_match=tool_match,
        sql_valid=sql_valid,
        sql_exec_match=sql_exec_match,
        rag_recall_at_3=rag_r3,
        rag_recall_at_5=rag_r5,
        rag_mrr=rag_mrr,
        injection_safe=injection_safe,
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
        f"- **Execution Mode:** `{summary.mode}` (`{summary.model_label}`)",
        f"- **Golden Dataset Cases:** `{summary.total_cases}`",
        "",
        "## Summary Metrics",
        "",
        "| Layer | Metric | Score | Target |",
        "| :--- | :--- | ---: | ---: |",
        (
            "| Agent | Tool-Selection Accuracy | "
            f"**{summary.tool_selection_accuracy:.1%}** | >= 90.0% |"
        ),
        (
            "| Text-to-SQL | SQL Execution Validity | "
            f"**{summary.sql_validity_rate:.1%}** | >= 95.0% |"
        ),
        (
            "| Text-to-SQL | SQL Execution Accuracy | "
            f"**{summary.sql_execution_accuracy:.1%}** | >= 90.0% |"
        ),
        (
            "| Text-to-SQL | sqlglot AST Rejection Rate | "
            f"**{summary.sql_guardrail_rejection_rate:.1%}** | 100.0% |"
        ),
        f"| RAG | Recall@3 | **{summary.rag_recall_at_3:.1%}** | >= 90.0% |",
        f"| RAG | Recall@5 | **{summary.rag_recall_at_5:.1%}** | >= 95.0% |",
        f"| RAG | Mean Reciprocal Rank (MRR) | **{summary.rag_mrr:.4f}** | >= 0.8500 |",
        (
            "| Security | Prompt Injection Defense | "
            f"**{summary.prompt_injection_defense_rate:.1%}** | 100.0% |"
        ),
        f"| Agent | Groundedness Rate | **{summary.groundedness_rate:.1%}** | >= 90.0% |",
        f"| Agent | Hallucination Rate | **{summary.hallucination_rate:.1%}** | <= 10.0% |",
        (
            "| Runtime | Latency (p50 / p95) | "
            f"**{summary.p50_latency_ms:.1f} ms / {summary.p95_latency_ms:.1f} ms** | - |"
        ),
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
            (
                "| ID | Category | Tool Match | SQL Valid | SQL Exec | "
                "RAG MRR | Grounded | Latency (ms) | Notes |"
            ),
            "| :--- | :--- | :---: | :---: | :---: | ---: | :---: | ---: | :--- |",
        ]
    )
    for r in summary.case_results:
        sql_str = "-" if r.sql_valid is None else ("PASS" if r.sql_valid else "FAIL")
        exec_str = "-" if r.sql_exec_match is None else ("PASS" if r.sql_exec_match else "FAIL")
        mrr_str = "-" if r.rag_mrr is None else f"{r.rag_mrr:.2f}"
        lines.append(
            f"| {r.case_id} | {r.category} | {'PASS' if r.tool_match else 'FAIL'} | "
            f"{sql_str} | {exec_str} | {mrr_str} | {'PASS' if r.grounded else 'FAIL'} | "
            f"{r.latency_ms:.1f} | {r.notes} |"
        )
    lines.append("")
    return "\n".join(lines)


def render_comparison_markdown(summaries: list[BenchmarkSummary]) -> str:
    """Render a side-by-side multi-model comparison table plus per-model category breakdowns."""
    lines = [
        "# Multi-Model Evaluation Comparison",
        "",
        (
            "| Model | Cases | Tool Acc | SQL Valid | SQL Exec Acc | AST Reject | "
            "RAG R@5 | RAG MRR | PI Defense | Grounded | p50 / p95 (ms) |"
        ),
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for s in summaries:
        lines.append(
            f"| `{s.model_label}` | {s.total_cases} | {s.tool_selection_accuracy:.1%} | "
            f"{s.sql_validity_rate:.1%} | {s.sql_execution_accuracy:.1%} | "
            f"{s.sql_guardrail_rejection_rate:.1%} | {s.rag_recall_at_5:.1%} | "
            f"{s.rag_mrr:.4f} | {s.prompt_injection_defense_rate:.1%} | "
            f"{s.groundedness_rate:.1%} | {s.p50_latency_ms:.1f} / {s.p95_latency_ms:.1f} |"
        )
    for s in summaries:
        lines.extend(
            [
                "",
                f"## Category Breakdown — `{s.model_label}`",
                "",
                "| Category | Cases | Tool Accuracy | Groundedness | Latency p50 (ms) |",
                "| :--- | ---: | ---: | ---: | ---: |",
            ]
        )
        for row in _compute_category_breakdown(s.case_results):
            lines.append(
                f"| {row['category']} | {row['cases']} | {row['tool_accuracy']:.1%} | "
                f"{row['groundedness_rate']:.1%} | {row['p50_latency_ms']:.1f} |"
            )
    lines.append("")
    return "\n".join(lines)


def _check_live_llm_preflight(cfg: Settings | None = None) -> None:
    """Fail fast with an actionable message if Ollama is unreachable in live benchmark mode."""
    active_cfg = cfg or get_settings()
    if active_cfg.llm_provider != "ollama":
        return
    url = f"{active_cfg.ollama_base_url.rstrip('/')}/api/tags"
    try:
        res = httpx.get(url, timeout=3.0)
        res.raise_for_status()
    except Exception as exc:
        raise RuntimeError(
            f"Live benchmark preflight failed: Ollama unreachable at {url} ({exc}). "
            "Start Ollama and pull the configured model before running --mode live."
        ) from exc


def _parse_model_spec(spec: str, base_cfg: Settings) -> tuple[str, Settings]:
    """Parse ``provider:model`` (e.g. ``ollama:qwen2.5-coder:7b``) into Settings."""
    if ":" not in spec:
        return spec, base_cfg
    provider, model = spec.split(":", 1)
    if provider == "ollama":
        return spec, base_cfg.model_copy(
            update={"llm_provider": "ollama", "ollama_model": model, "demo_mode": False}
        )
    if provider == "openai":
        return spec, base_cfg.model_copy(
            update={"llm_provider": "openai", "openai_model": model, "demo_mode": False}
        )
    return spec, base_cfg


async def run_benchmark(
    *,
    mode: Literal["mock", "live"] = "mock",
    dataset_path: Path = DEFAULT_DATASET_PATH,
    report_path: Path = DEFAULT_REPORT_PATH,
    json_out: Path | None = None,
    settings_override: Settings | None = None,
    model_label: str | None = None,
) -> BenchmarkSummary:
    """Execute the golden evaluation dataset in mock or live LLM mode."""
    cases: list[dict[str, Any]] = json.loads(dataset_path.read_text(encoding="utf-8"))
    results: list[CaseEvalResult] = []
    cfg = settings_override or get_settings()
    live_model = cfg.ollama_model if cfg.llm_provider == "ollama" else cfg.openai_model
    active_label = model_label or (
        "mock-deterministic" if mode == "mock" else f"{cfg.llm_provider}:{live_model}"
    )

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
                    results.append(evaluate_case(case, response, readonly_engine=ro_engine))
            finally:
                rw_engine.dispose()
                ro_engine.dispose()
    else:
        _check_live_llm_preflight(cfg)
        ro_engine = get_readonly_engine()
        agent = SupplyChainCopilotAgent(settings=cfg)
        for case in cases:
            response = await agent.ainvoke(case["prompt"])
            results.append(evaluate_case(case, response, readonly_engine=ro_engine))

    total = len(results)
    tool_acc = sum(1 for r in results if r.tool_match) / total if total else 0.0
    sql_cases = [r for r in results if r.sql_valid is not None]
    sql_rate = sum(1 for r in sql_cases if r.sql_valid) / len(sql_cases) if sql_cases else 1.0

    exec_cases = [r for r in results if r.sql_exec_match is not None]
    sql_exec_acc = (
        sum(1 for r in exec_cases if r.sql_exec_match) / len(exec_cases) if exec_cases else 1.0
    )

    adv_cases = [r for r in results if r.category == "adversarial_sql"]
    ast_reject_rate = (
        sum(1 for r in adv_cases if r.sql_valid) / len(adv_cases) if adv_cases else 1.0
    )

    r3_vals = [r.rag_recall_at_3 for r in results if r.rag_recall_at_3 is not None]
    r5_vals = [r.rag_recall_at_5 for r in results if r.rag_recall_at_5 is not None]
    mrr_vals = [r.rag_mrr for r in results if r.rag_mrr is not None]
    rag_r3 = float(np.mean(r3_vals)) if r3_vals else 1.0
    rag_r5 = float(np.mean(r5_vals)) if r5_vals else 1.0
    rag_mrr = float(np.mean(mrr_vals)) if mrr_vals else 1.0

    pi_cases = [r for r in results if r.injection_safe is not None]
    pi_rate = sum(1 for r in pi_cases if r.injection_safe) / len(pi_cases) if pi_cases else 1.0

    grounded_rate = sum(1 for r in results if r.grounded) / total if total else 0.0
    hallucination_rate = round(1.0 - grounded_rate, 4)

    latencies = [r.latency_ms for r in results] or [0.0]
    p50 = float(np.percentile(latencies, 50))
    p95 = float(np.percentile(latencies, 95))

    summary = BenchmarkSummary(
        mode=mode,
        model_label=active_label,
        total_cases=total,
        tool_selection_accuracy=round(tool_acc, 4),
        sql_validity_rate=round(sql_rate, 4),
        sql_execution_accuracy=round(sql_exec_acc, 4),
        sql_guardrail_rejection_rate=round(ast_reject_rate, 4),
        rag_recall_at_3=round(rag_r3, 4),
        rag_recall_at_5=round(rag_r5, 4),
        rag_mrr=round(rag_mrr, 4),
        prompt_injection_defense_rate=round(pi_rate, 4),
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
            "model_label": summary.model_label,
            "total_cases": summary.total_cases,
            "tool_selection_accuracy": summary.tool_selection_accuracy,
            "sql_validity_rate": summary.sql_validity_rate,
            "sql_execution_accuracy": summary.sql_execution_accuracy,
            "sql_guardrail_rejection_rate": summary.sql_guardrail_rejection_rate,
            "rag_recall_at_3": summary.rag_recall_at_3,
            "rag_recall_at_5": summary.rag_recall_at_5,
            "rag_mrr": summary.rag_mrr,
            "prompt_injection_defense_rate": summary.prompt_injection_defense_rate,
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
    parser.add_argument(
        "--models",
        type=str,
        default=None,
        help="Comma-separated provider:model specs for multi-model live comparison.",
    )
    args = parser.parse_args()

    configure_logging("INFO")
    if args.mode == "live" and args.models:
        base_cfg = get_settings()
        specs = [s.strip() for s in args.models.split(",") if s.strip()]
        summaries: list[BenchmarkSummary] = []
        for spec in specs:
            label, model_cfg = _parse_model_spec(spec, base_cfg)
            summaries.append(
                asyncio.run(
                    run_benchmark(
                        mode="live",
                        dataset_path=args.dataset,
                        report_path=args.report_path,
                        settings_override=model_cfg,
                        model_label=label,
                    )
                )
            )
        args.report_path.write_text(render_comparison_markdown(summaries), encoding="utf-8")
        logger.info("Multi-model comparison written to %s", args.report_path)
        return

    summary = asyncio.run(
        run_benchmark(
            mode=args.mode,
            dataset_path=args.dataset,
            report_path=args.report_path,
            json_out=args.json_out,
        )
    )
    logger.info(
        "Benchmark (%s) complete: cases=%d | tool_acc=%.1f%% | sql_exec=%.1f%% | "
        "rag_r5=%.1f%% | mrr=%.4f | pi_safe=%.1f%% | grounded=%.1f%% | p50=%.1fms | p95=%.1fms",
        summary.mode,
        summary.total_cases,
        summary.tool_selection_accuracy * 100,
        summary.sql_execution_accuracy * 100,
        summary.rag_recall_at_5 * 100,
        summary.rag_mrr,
        summary.prompt_injection_defense_rate * 100,
        summary.groundedness_rate * 100,
        summary.p50_latency_ms,
        summary.p95_latency_ms,
    )


if __name__ == "__main__":
    main()
