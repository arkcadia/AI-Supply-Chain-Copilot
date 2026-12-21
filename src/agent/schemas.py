"""Strict Pydantic v2 schemas for the LangGraph Copilot chat and HITL resume boundaries."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    """Input payload for POST /api/v1/chat and POST /api/v1/chat/stream."""

    message: str = Field(
        ...,
        min_length=2,
        max_length=2000,
        description="User question or instruction for the Supply Chain Copilot.",
    )
    thread_id: str | None = Field(
        default=None,
        max_length=128,
        description="Optional conversation thread identifier for checkpoint persistence.",
    )


class ResumeChatRequest(BaseModel):
    """Input payload for POST /api/v1/chat/resume after operator approval/rejection."""

    thread_id: str = Field(..., min_length=1, max_length=128)
    proposal_id: str = Field(..., min_length=3, max_length=64)
    decision: Literal["approved", "rejected"]
    decided_by: str = Field(default="Operations Approver", min_length=1, max_length=100)
    decision_note: str | None = Field(default=None, max_length=500)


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
    status: Literal["completed", "pending_approval"] = Field(
        default="completed",
        description="Execution state; 'pending_approval' when paused on LangGraph interrupt().",
    )
    thread_id: str | None = Field(
        default=None,
        description="Checkpoint thread identifier used to resume paused HITL workflows.",
    )
    pending_proposal_ids: list[str] = Field(
        default_factory=list,
        description="Proposal IDs staged in reroute_proposals awaiting human sign-off.",
    )
    interrupt_payload: dict[str, Any] | None = Field(
        default=None,
        description="Structured LangGraph interrupt payload when status is 'pending_approval'.",
    )
