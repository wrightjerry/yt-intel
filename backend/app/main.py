from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.channels import router as channels_router
from app.api.routes.comments import router as comments_router
from app.api.routes.discovery import router as discovery_router
from app.api.routes.frameworks import router as frameworks_router
from app.api.routes.market import router as market_router
from app.api.routes.opportunities import router as opportunities_router
from app.api.routes.production import router as production_router
from app.api.routes.thumbnails import router as thumbnails_router
from app.config import get_settings
from app.jobs.worker import start_worker, stop_worker
from app.logging import configure_logging


def create_app() -> FastAPI:
    configure_logging()
    settings = get_settings()
    app = FastAPI(title="yt-intel", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(channels_router, prefix="/api")
    app.include_router(comments_router, prefix="/api")
    app.include_router(frameworks_router, prefix="/api")
    app.include_router(thumbnails_router, prefix="/api")
    app.include_router(market_router, prefix="/api")
    app.include_router(opportunities_router, prefix="/api")
    app.include_router(discovery_router, prefix="/api")
    app.include_router(production_router, prefix="/api")

    @app.get("/")
    def root():
        return {
            "name": "yt-intel",
            "status": "ok",
            "docs": "/docs",
            "health": "/api/health",
            "ui": "http://localhost:3000",
        }

    @app.on_event("startup")
    def _start():
        start_worker()

    @app.on_event("shutdown")
    def _stop():
        stop_worker()

    return app


app = create_app()
