"""FastAPI application factory, health check, and versioned API routers."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.routes.chat import router as chat_router
from src.api.routes.disruptions import router as disruptions_router
from src.api.routes.predict import router as predict_router
from src.api.routes.proposals import router as proposals_router
from src.api.routes.simulate import router as simulate_router
from src.api.schemas import HealthResponse
from src.core.config import Settings, get_settings
from src.core.db import check_database_health
from src.core.logging import configure_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI gateway application."""
    cfg = settings or get_settings()
    configure_logging(cfg.log_level)

    app = FastAPI(
        title=cfg.app_name,
        version=cfg.app_version,
        description=(
            "Local-first AI Supply Chain Copilot combining XGBoost+SHAP, "
            "FastMCP guardrailed tools, LangGraph orchestration, and pgvector RAG."
        ),
    )

    if cfg.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cfg.cors_origin_list,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
            allow_headers=["*"],
        )

    app.include_router(predict_router)
    app.include_router(chat_router)
    app.include_router(simulate_router)
    app.include_router(proposals_router)
    app.include_router(disruptions_router)

    @app.get("/health", response_model=HealthResponse, tags=["system"])
    def health(check_db: bool = False) -> HealthResponse:
        """Liveness and optional dependency health check."""
        db_ok = check_database_health(cfg) if check_db else False
        active_model = cfg.ollama_model if cfg.llm_provider == "ollama" else cfg.openai_model
        return HealthResponse(
            status="ok",
            service=cfg.app_name,
            version=cfg.app_version,
            environment=cfg.app_env,
            llm_provider=cfg.llm_provider,
            llm_model=active_model,
            database_connected=db_ok,
        )

    return app


app = create_app()
