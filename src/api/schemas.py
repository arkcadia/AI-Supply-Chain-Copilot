"""Pydantic v2 request and response schemas for the FastAPI gateway."""

from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Response model for GET /health."""

    status: Literal["ok", "degraded"] = Field(description="Overall gateway status.")
    service: str = Field(description="Service name.")
    version: str = Field(description="Semantic application version.")
    environment: str = Field(description="Deployment environment name.")
    llm_provider: str = Field(description="Configured LLM provider (ollama or openai).")
    llm_model: str = Field(description="Configured LLM model identifier.")
    database_connected: bool = Field(description="Whether PostgreSQL responded to SELECT 1.")
