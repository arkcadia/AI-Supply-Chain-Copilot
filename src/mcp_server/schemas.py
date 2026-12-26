"""Strict Pydantic v2 input/output contracts for all 4 FastMCP supply chain tools."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from src.ml.predict import ShapContribution
from src.rag.retriever import RetrievedChunk
from src.signals.schemas import SignalSource


class SQLQueryInput(BaseModel):
    """Input schema for query_supply_chain_sql."""

    sql: str = Field(
        ...,
        min_length=6,
        max_length=4000,
        description="Read-only PostgreSQL SELECT query against supply chain tables.",
    )


class SQLQueryResult(BaseModel):
    """Output schema for query_supply_chain_sql."""

    executed_sql: str = Field(description="Sanitized SELECT query executed against readonly_user.")
    columns: list[str] = Field(description="Ordered result column names.")
    rows: list[dict[str, Any]] = Field(description="Returned result rows as JSON-safe dicts.")
    row_count: int = Field(ge=0, description="Number of rows returned.")
    truncated: bool = Field(description="Whether row count reached the enforced LIMIT cap.")


class DocSearchInput(BaseModel):
    """Input schema for search_supply_chain_docs."""

    query: str = Field(
        ...,
        min_length=2,
        max_length=1000,
        description="Natural language question for SLA/SOP/playbook semantic search.",
    )
    top_k: int = Field(default=4, ge=1, le=10, description="Number of chunks to retrieve.")


class DocSearchResult(BaseModel):
    """Output schema for search_supply_chain_docs."""

    query: str = Field(description="Original semantic search query.")
    hits: list[RetrievedChunk] = Field(description="Ranked document chunks with similarity scores.")
    citations: list[str] = Field(description="Deduplicated list of cited Markdown filenames.")


class SimulateScenarioInput(BaseModel):
    """Input schema for simulate_scenario (What-If carrier/mode switch)."""

    shipment_id: str = Field(
        ...,
        min_length=3,
        max_length=64,
        description="Existing shipment identifier (e.g., 'SHP-00001').",
    )
    new_carrier_id: str | None = Field(
        default=None,
        description="Optional alternative carrier_id (e.g., 'CAR-001').",
    )
    new_mode: Literal["Air", "Sea", "Road", "Rail"] | None = Field(
        default=None,
        description="Optional target transport mode when new_carrier_id is not specified.",
    )

    @model_validator(mode="after")
    def _require_carrier_or_mode(self) -> SimulateScenarioInput:
        if self.new_carrier_id is None and self.new_mode is None:
            raise ValueError("Provide at least one of 'new_carrier_id' or 'new_mode'.")
        return self


class ScenarioSnapshot(BaseModel):
    """Predicted cost, delay risk, and SHAP explanation for a single scenario arm."""

    carrier_id: str
    carrier_name: str
    mode: Literal["Air", "Sea", "Road", "Rail"]
    shipping_cost_usd: float = Field(gt=0.0)
    delay_probability: float = Field(ge=0.0, le=1.0)
    risk_tier: Literal["low", "medium", "high"]
    top_shap_factors: list[ShapContribution]


class SimulationResult(BaseModel):
    """Output schema for simulate_scenario comparing baseline vs. alternative routing."""

    shipment_id: str
    supplier_name: str
    warehouse_name: str
    weight_kg: float = Field(gt=0.0)
    distance_km: float = Field(gt=0.0)
    baseline: ScenarioSnapshot
    alternative: ScenarioSnapshot
    cost_delta_usd: float = Field(
        description="Alternative cost minus baseline cost (positive = more expensive)."
    )
    delay_probability_delta: float = Field(
        description="Alternative minus baseline delay probability (negative = risk reduction)."
    )
    approval_level: Literal[
        "auto_approved",
        "regional_ops_manager",
        "vp_supply_chain",
        "not_recommended",
    ] = Field(description="Policy approval tier from sop_expedite_mode_switching.md.")
    recommendation: str = Field(description="Actionable summary for supply chain operations.")


class LiveSignalsQueryInput(BaseModel):
    """Input schema for get_live_world_signals."""

    source: SignalSource | None = Field(
        default=None,
        description="Optional source filter ('gdacs', 'open_meteo', 'gdelt', 'portwatch').",
    )
    limit: int = Field(
        default=25,
        ge=1,
        le=100,
        description="Maximum number of active real-world signals to return.",
    )
