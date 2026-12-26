"""FastAPI application factory, health check, versioned API routers, and optional SPA mount."""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from src.api.routes.chat import router as chat_router
from src.api.routes.disruptions import router as disruptions_router
from src.api.routes.optimize import router as optimize_router
from src.api.routes.predict import router as predict_router
from src.api.routes.proposals import router as proposals_router
from src.api.routes.signals import router as signals_router
from src.api.routes.simulate import router as simulate_router
from src.api.schemas import HealthResponse
from src.core.config import Settings, get_settings
from src.core.db import check_database_health
from src.core.logging import configure_logging


def _mount_frontend_spa(app: FastAPI, dist_dir: Path) -> None:
    """Serve the built React Control Tower SPA from FastAPI for single-container deploys."""
    resolved_dist = dist_dir.resolve()
    index_file = resolved_dist / "index.html"
    if not index_file.is_file():
        return

    assets_dir = resolved_dist / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

    @app.get("/", include_in_schema=False)
    def serve_spa_root() -> FileResponse:
        return FileResponse(index_file)

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa_fallback(full_path: str) -> FileResponse:
        if full_path.startswith(("api/", "docs", "redoc", "openapi.json")):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (resolved_dist / full_path).resolve()
        if candidate.is_file() and candidate.is_relative_to(resolved_dist):
            return FileResponse(candidate)
        return FileResponse(index_file)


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
    app.include_router(optimize_router)
    app.include_router(signals_router)

    @app.get("/health", response_model=HealthResponse, tags=["system"])
    def health(check_db: bool = False) -> HealthResponse:
        """Liveness and optional dependency health check."""
        db_ok = check_database_health(cfg) if check_db else False
        if cfg.demo_mode and not (cfg.llm_provider == "openai" and cfg.openai_api_key):
            active_model = "deterministic-demo"
        elif cfg.llm_provider == "ollama":
            active_model = cfg.ollama_model
        else:
            active_model = cfg.openai_model
        return HealthResponse(
            status="ok",
            service=cfg.app_name,
            version=cfg.app_version,
            environment=cfg.app_env,
            llm_provider=cfg.llm_provider,
            llm_model=active_model,
            database_connected=db_ok,
        )

    if cfg.serve_frontend_dir is not None:
        _mount_frontend_spa(app, cfg.serve_frontend_dir)

    return app


app = create_app()
