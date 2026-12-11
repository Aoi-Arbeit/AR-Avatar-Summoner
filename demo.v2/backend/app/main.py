from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware

from . import catalog, errors
from .config import get_settings
from .db import init_engine
from .routers import characters


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_engine()
    yield


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="AR Avatar Summoner API", version="1.1.1", lifespan=lifespan,
                  docs_url="/api/docs" if s.environment != "production" else None, openapi_url="/api/openapi.json")
    errors.install(app)
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_list, allow_credentials=False,
                       allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Authorization", "Content-Type"])

    @app.get("/api/v1/presets")
    def presets(response: Response):
        response.headers["Cache-Control"] = "public, max-age=300"
        return catalog.public_catalog()

    @app.get("/api/v1/health")
    def health():
        return {"status": "ok"}

    app.include_router(characters.router, prefix="/api/v1")
    return app


app = create_app()
