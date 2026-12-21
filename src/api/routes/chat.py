"""Chat endpoints exposing the LangGraph Supply Chain Copilot (/chat and /chat/stream)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from src.agent.graph import SupplyChainCopilotAgent
from src.agent.schemas import ChatRequest, ChatResponse, ResumeChatRequest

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
        return await agent.ainvoke(request.message, thread_id=request.thread_id)
    except Exception as exc:  # pragma: no cover - defensive gateway guard
        raise HTTPException(status_code=500, detail=f"Copilot execution failed: {exc}") from exc


@router.post("/chat/resume", response_model=ChatResponse)
async def resume_copilot_thread(
    request: ResumeChatRequest,
    agent: SupplyChainCopilotAgent = Depends(get_copilot_agent_dep),
) -> ChatResponse:
    """Resume a paused HITL LangGraph thread after operator approval or rejection."""
    try:
        return await agent.aresume(
            request.thread_id,
            {
                "proposal_id": request.proposal_id,
                "status": request.decision,
                "decided_by": request.decided_by,
                "decision_note": request.decision_note,
            },
        )
    except Exception as exc:  # pragma: no cover - defensive gateway guard
        raise HTTPException(status_code=500, detail=f"Copilot resume failed: {exc}") from exc


def _format_sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@router.post("/chat/stream")
async def stream_chat_with_copilot(
    request: ChatRequest,
    agent: SupplyChainCopilotAgent = Depends(get_copilot_agent_dep),
) -> StreamingResponse:
    """Stream live LangGraph tool steps, SQL/citations, and answer chunks over SSE."""

    async def event_generator() -> AsyncIterator[str]:
        try:
            async for frame in agent.astream_events(
                request.message,
                thread_id=request.thread_id,
            ):
                yield _format_sse(frame["event"], frame["data"])
        except Exception as exc:  # pragma: no cover - defensive SSE error frame
            yield _format_sse("error", {"detail": f"Copilot streaming failed: {exc}"})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
