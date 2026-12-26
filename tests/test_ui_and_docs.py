"""Milestone 6 tests: thin-UI architecture boundary, API client contract, and README checks."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import httpx

from ui.api_client import CopilotAPIClient

FORBIDDEN_UI_PREFIXES: tuple[str, ...] = (
    "sqlalchemy",
    "xgboost",
    "shap",
    "mlflow",
    "langgraph",
    "langchain",
    "sentence_transformers",
    "sqlglot",
    "src.",
    "data.",
)


def _extract_imported_modules(py_file: Path) -> set[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def test_streamlit_ui_is_strictly_thin_client() -> None:
    """Enforce architectural rule: ui/ files must ONLY call FastAPI via HTTP."""
    ui_files = sorted(Path("ui").glob("*.py"))
    assert len(ui_files) >= 2

    for py_file in ui_files:
        imports = _extract_imported_modules(py_file)
        for mod in imports:
            assert not mod.startswith(FORBIDDEN_UI_PREFIXES), (
                f"Thin-UI architecture violation: {py_file} directly imports '{mod}'."
            )


def test_ui_api_client_contracts() -> None:
    """Verify CopilotAPIClient sends exact REST requests to FastAPI routes."""
    seen_calls: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_calls.append((request.method, request.url.path))
        if request.url.path == "/health":
            return httpx.Response(
                200,
                json={"status": "ok", "llm_provider": "ollama", "database_connected": True},
            )
        if request.url.path == "/api/v1/predict":
            body = json.loads(request.content)
            assert body["carrier_mode"] == "Sea"
            return httpx.Response(
                200,
                json={"delay_probability": 0.82, "risk_tier": "high", "top_shap_factors": []},
            )
        if request.url.path == "/api/v1/chat":
            return httpx.Response(
                200,
                json={"answer": "Grounded reply", "tools_invoked": ["query_supply_chain_sql"]},
            )
        if request.url.path == "/api/v1/simulate":
            return httpx.Response(
                200,
                json={"shipment_id": "SHP-00055", "cost_delta_usd": 1200.0},
            )
        return httpx.Response(404, json={"detail": "Not found"})

    client = CopilotAPIClient(
        base_url="http://test-api",
        transport=httpx.MockTransport(handler),
    )

    assert client.health()["status"] == "ok"
    assert client.predict({"carrier_mode": "Sea"})["risk_tier"] == "high"
    assert client.chat("Top suppliers")["tools_invoked"] == ["query_supply_chain_sql"]
    assert client.simulate(shipment_id="SHP-00055", new_mode="Air")["cost_delta_usd"] == 1200.0
    assert seen_calls == [
        ("GET", "/health"),
        ("POST", "/api/v1/predict"),
        ("POST", "/api/v1/chat"),
        ("POST", "/api/v1/simulate"),
    ]


def test_src_internal_layer_boundaries() -> None:
    """Enforce internal src/ layering rules to prevent circular or inverted dependencies."""
    layer_forbidden: dict[str, tuple[str, ...]] = {
        "src/core": ("src.ml", "src.rag", "src.signals", "src.mcp_server", "src.agent", "src.api"),
        "src/signals": ("src.ml", "src.rag", "src.mcp_server", "src.agent", "src.api"),
        "src/ml": ("src.rag", "src.mcp_server", "src.agent", "src.api"),
        "src/rag": ("src.ml", "src.mcp_server", "src.agent", "src.api"),
        "src/mcp_server": ("src.agent", "src.api"),
        "src/agent": ("src.api",),
    }

    for folder, forbidden_prefixes in layer_forbidden.items():
        for py_file in sorted(Path(folder).rglob("*.py")):
            imports = _extract_imported_modules(py_file)
            for mod in imports:
                assert not mod.startswith(forbidden_prefixes), (
                    f"Layering violation: {py_file} imports forbidden module '{mod}'."
                )


def test_readme_contains_core_sections() -> None:
    readme = Path("README.md").read_text(encoding="utf-8")
    for section in [
        "## System architecture",
        "## Design and guardrails",
        "## API and MCP surface",
        "## Quickstart",
        "## Benchmarks",
        "## Known limitations",
        "## Project structure",
        "```mermaid",
        "docker compose up --build -d",
        "readonly_user",
        "sqlglot",
    ]:
        assert section in readme
