import os
from contextlib import asynccontextmanager

# Load .env BEFORE importing any modules that read environment variables at
# import time (db client, ai service). Import order matters here.
from dotenv import load_dotenv

load_dotenv()

from fastapi import APIRouter, FastAPI  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402

from app.routes.interview import router as interview_router  # noqa: E402
from app.routes.webhook import router as webhook_router  # noqa: E402


# Routers registered with the app. Add new routers here — no other changes needed.
ROUTERS: list[APIRouter] = [
    interview_router,
    webhook_router,
]


def _cors_origins() -> list[str]:
    raw = os.getenv("CORS_ORIGINS", "*")
    return [o.strip() for o in raw.split(",") if o.strip()]


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup hooks (DB pools, warm caches, etc.) go here.
    yield
    # Shutdown hooks go here.


def create_app() -> FastAPI:
    app = FastAPI(
        title="AI Interview System",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    api_prefix = os.getenv("API_PREFIX", "")
    for router in ROUTERS:
        app.include_router(router, prefix=api_prefix)

    @app.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
