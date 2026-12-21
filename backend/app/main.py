"""FastAPI application entry point with CORS, exception handlers, and lifecycle hooks.""" 

from contextlib import asynccontextmanager
 
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.auth import router as auth_router
from app.api.automation import router as automation_router
from app.api.dashboard import router as dashboard_router
from app.api.generations import router as generations_router
from app.api.images import router as images_router
from app.api.meta_ads import router as meta_ads_router
from app.api.webhooks import router as webhooks_router
from app.config import get_settings
from app.database.session import init_db
from app.schemas.generation import HealthResponse
from app.services.telegram_bot_service import get_telegram_bot_service
from app.utils.errors import AppError
from app.utils.logging import get_logger, setup_logging
from app.workers.comment_dm_worker import get_comment_dm_worker
from app.workers.daily_news_scheduler import get_daily_news_scheduler
from app.workers.dm_reminder_worker import get_dm_reminder_worker
from app.workers.insights_sync_worker import get_insights_sync_worker
from app.workers.job_manager import get_job_manager
from app.workers.learning_story_scheduler import get_learning_story_scheduler
from app.workers.meta_ads_sync_worker import get_meta_ads_sync_worker
from app.workers.scheduled_publish_worker import get_scheduled_publish_worker
  
setup_logging()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    await init_db()
    telegram_bot = get_telegram_bot_service(settings)
    scheduler = get_daily_news_scheduler(settings)
    learning_scheduler = get_learning_story_scheduler(settings)
    publish_worker = get_scheduled_publish_worker(settings)
    insights_worker = get_insights_sync_worker(settings)
    dm_reminder_worker = get_dm_reminder_worker(settings)
    comment_dm_worker = get_comment_dm_worker(settings)
    meta_ads_worker = get_meta_ads_sync_worker(settings)
    telegram_bot.start_polling()
    scheduler.start()
    learning_scheduler.start()
    publish_worker.start()
    insights_worker.start()
    dm_reminder_worker.start()
    comment_dm_worker.start()
    meta_ads_worker.start()
    logger.info(
        "Instagram AI Image Generation Agent started (dev_mock_mode=%s, auth_mode=%s, cloudinary=%s, telegram=%s, instagram=%s, scheduler=%s, text_model=%s, image_model=%s)",
        settings.dev_mock_mode,
        settings.auth_mode,
        settings.has_cloudinary_config,
        settings.telegram_enabled and settings.has_telegram_config,
        settings.instagram_enabled and settings.has_instagram_config,
        settings.daily_news_scheduler_enabled,
        settings.text_model,
        settings.image_model,
    )
    yield
    await meta_ads_worker.shutdown()
    await comment_dm_worker.shutdown()
    await dm_reminder_worker.shutdown()
    await insights_worker.shutdown()
    await publish_worker.shutdown()
    await learning_scheduler.shutdown()
    await scheduler.shutdown()
    await telegram_bot.shutdown()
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
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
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
            telegram_configured=cfg.has_telegram_config,
            instagram_configured=cfg.has_instagram_config,
            daily_news_scheduler_enabled=cfg.daily_news_scheduler_enabled,
            auth_mode=cfg.auth_mode,
            text_model=cfg.text_model,
            image_model=cfg.image_model,
            quality_review_model=cfg.quality_review_model,
        )

    app.include_router(auth_router)
    app.include_router(dashboard_router)
    app.include_router(generations_router)
    app.include_router(images_router)
    app.include_router(automation_router)
    app.include_router(meta_ads_router)
    app.include_router(webhooks_router)
    return app


app = create_app()
