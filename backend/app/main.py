"""FastAPI application entry point with CORS, exception handlers, and lifecycle hooks.""" 

from contextlib import asynccontextmanager
 
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.generations import router as generations_router
from app.api.images import router as images_router
from app.config import get_settings
from app.database.session import init_db
from app.schemas.generation import HealthResponse
from app.utils.errors import AppError
from app.utils.logging import get_logger, setup_logging
from app.workers.job_manager import get_job_manager
 
setup_logging()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    await init_db()
    logger.info(
        "Instagram AI Image Generation Agent started (dev_mock_mode=%s, auth_mode=%s, cloudinary=%s, text_model=%s, image_model=%s)",
        settings.dev_mock_mode,
        settings.auth_mode,
        settings.has_cloudinary_config,
        settings.text_model,
        settings.image_model,
    )
    yield
    await get_job_manager().shutdown()


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title="Instagram AI Image Generation Agent",
        version="1.0.0",
        description="Production-structured MVP for generating Instagram Carousels & Stories.",
        lifespan=lifespan,
    )

    allowed_origins = [
        origin.strip()
        for origin in settings.frontend_origin.split(",")
        if origin.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        logger.warning("Handled AppError (%s): %s", exc.category.value, exc.message)
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": exc.user_message,
                "category": exc.category.value,
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server error: %s", exc)
        return JSONResponse(
            status_code=500,
            content={
                "error": "An unexpected internal server error occurred.",
                "category": "unknown",
            },
        )

    @app.get("/api/health", response_model=HealthResponse, tags=["health"])
    async def health_check() -> HealthResponse:
        cfg = get_settings()
        return HealthResponse(
            status="ok",
            app="Instagram AI Image Generation Agent",
            dev_mock_mode=cfg.dev_mock_mode,
            api_key_configured=cfg.has_auth_configured,
            cloudinary_configured=cfg.has_cloudinary_config,
            auth_mode=cfg.auth_mode,
            text_model=cfg.text_model,
            image_model=cfg.image_model,
            quality_review_model=cfg.quality_review_model,
        )

    app.include_router(generations_router)
    app.include_router(images_router)
    return app


app = create_app()
