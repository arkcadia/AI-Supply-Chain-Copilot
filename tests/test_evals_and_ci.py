"""Milestone 5 tests: golden evaluation dataset, benchmark runner, and GitHub Actions CI YAML."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from evals.run_benchmark import DEFAULT_DATASET_PATH, run_benchmark


def test_golden_dataset_coverage_and_schema() -> None:
    cases = json.loads(DEFAULT_DATASET_PATH.read_text(encoding="utf-8"))
    assert 15 <= len(cases) <= 20

    categories = {c["category"] for c in cases}
    assert {"sql", "rag", "ml", "whatif", "multi_tool", "refusal"}.issubset(categories)

    seen_ids = set()
    for case in cases:
        assert case["id"] not in seen_ids
        seen_ids.add(case["id"])
        assert isinstance(case["prompt"], str) and len(case["prompt"]) >= 10
        assert isinstance(case["expected_tools"], list)


async def test_mock_benchmark_meets_non_regression_thresholds(tmp_path: Path) -> None:
    report_file = tmp_path / "latest_report.md"
    json_file = tmp_path / "summary.json"
    summary = await run_benchmark(mode="mock", report_path=report_file, json_out=json_file)

    assert summary.total_cases == 18
    assert summary.tool_selection_accuracy >= 0.95
    assert summary.sql_validity_rate >= 0.95
    assert summary.groundedness_rate >= 0.95
    assert summary.hallucination_rate <= 0.05
    assert summary.p95_latency_ms >= summary.p50_latency_ms >= 0.0

    report_md = report_file.read_text(encoding="utf-8")
    assert "Tool-Selection Accuracy" in report_md
    assert "SQL Execution Validity" in report_md
    assert "Groundedness Rate" in report_md
    assert "Hallucination Rate" in report_md
    assert "## Category Breakdown" in report_md
    assert "EVAL-18" in report_md

    exported = json.loads(json_file.read_text(encoding="utf-8"))
    assert exported["total_cases"] == 18
    assert len(exported["category_breakdown"]) == 6


def test_github_actions_ci_workflow_is_valid() -> None:
    ci_path = Path(".github/workflows/ci.yml")
    workflow = yaml.safe_load(ci_path.read_text(encoding="utf-8"))

    assert "jobs" in workflow
    steps = workflow["jobs"]["quality-and-evals"]["steps"]
    commands = "\n".join(str(step.get("run", "")) for step in steps)

    assert "ruff check ." in commands
    assert "pytest -q" in commands
    assert "src.ml.train" in commands
    assert "evals.run_benchmark" in commands
    assert "docker compose config" in commands

    assert "frontend-ci" in workflow["jobs"]
    fe_steps = workflow["jobs"]["frontend-ci"]["steps"]
    fe_commands = "\n".join(str(step.get("run", "")) for step in fe_steps)
    assert "npm ci" in fe_commands
    assert "npm test" in fe_commands
    assert "npm run build" in fe_commands

    assert "frontend-e2e" in workflow["jobs"]
    e2e_steps = workflow["jobs"]["frontend-e2e"]["steps"]
    e2e_commands = "\n".join(str(step.get("run", "")) for step in e2e_steps)
    assert "playwright install" in e2e_commands
    assert "npm run test:e2e" in e2e_commands
