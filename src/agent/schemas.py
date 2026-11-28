"""Strict Pydantic v2 schemas for the LangGraph Copilot chat boundary."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    """Input payload for POST /api/v1/chat."""

    message: str = Field(
        ...,
        min_length=2,
        max_length=2000,
        description="User question or instruction for the Supply Chain Copilot.",
    )
    thread_id: str | None = Field(
        default=None,
        max_length=128,
        description="Optional conversation thread identifier for client tracking.",
    )


class ToolTraceItem(BaseModel):
    """Audit record of a single MCP tool execution within an agent turn."""

    tool_name: str = Field(description="Invoked MCP tool name.")
    arguments: dict[str, Any] = Field(default_factory=dict, description="Validated tool arguments.")
    status: Literal["ok", "error"] = Field(
        description="Whether the tool succeeded or returned an error."
    )
    summary: str = Field(description="Compact human-readable summary of tool output or error.")


class ChatResponse(BaseModel):
    """Structured response returned by SupplyChainCopilotAgent and POST /api/v1/chat."""

    answer: str = Field(description="Grounded natural language response from the Copilot.")
    tools_invoked: list[str] = Field(
        default_factory=list,
        description="Ordered list of MCP tool names invoked during this turn.",
    )
    tool_trace: list[ToolTraceItem] = Field(
        default_factory=list,
        description="Detailed per-tool execution trace for transparency.",
    )
    sql_executed: str | None = Field(
        default=None,
        description="Last sanitized read-only SQL query executed via query_supply_chain_sql.",
    )
    citations: list[str] = Field(
        default_factory=list,
        description="Deduplicated SLA/SOP/playbook filenames cited from RAG retrieval.",
    )
    latency_ms: float = Field(
        ge=0.0,
        description="End-to-end wall-clock agent execution latency in milliseconds.",
    )
