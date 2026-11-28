"""Chat endpoint exposing the LangGraph Supply Chain Copilot (/api/v1/chat)."""

from __future__ import annotations

from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException

from src.agent.graph import SupplyChainCopilotAgent
from src.agent.schemas import ChatRequest, ChatResponse

router = APIRouter(prefix="/api/v1", tags=["copilot"])


@lru_cache(maxsize=1)
def _default_agent() -> SupplyChainCopilotAgent:
    return SupplyChainCopilotAgent()


def get_copilot_agent_dep() -> SupplyChainCopilotAgent:
    """FastAPI dependency providing the active SupplyChainCopilotAgent."""
    return _default_agent()


@router.post("/chat", response_model=ChatResponse)
async def chat_with_copilot(
    request: ChatRequest,
    agent: SupplyChainCopilotAgent = Depends(get_copilot_agent_dep),
) -> ChatResponse:
    """Process a natural-language supply chain query via LangGraph + MCP tools."""
    try:
        return await agent.ainvoke(request.message)
    except Exception as exc:  # pragma: no cover - defensive gateway guard
        raise HTTPException(status_code=500, detail=f"Copilot execution failed: {exc}") from exc
