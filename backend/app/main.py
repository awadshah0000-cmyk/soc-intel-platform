"""SOC Intel Platform — FastAPI Backend Entry Point."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from sqlalchemy import text

from api import decision_router, entity_router, ingest_router, investigation_router
from core.config import settings
from core.logging import setup_logging
from db.session import engine, init_db


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    """Startup and shutdown lifecycle."""
    setup_logging(debug=settings.debug)
    # Startup: create tables if they don't exist (dev-friendly)
    await init_db()
    yield
    # Shutdown: dispose the DB engine
    await engine.dispose()


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="Enterprise-grade SOC Intelligence Platform",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.cors_origins],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Register API routes ───────────────────────────────────────────────
app.include_router(ingest_router)
app.include_router(investigation_router)
app.include_router(decision_router)
app.include_router(entity_router)


@app.get("/health")
async def health_check():
    """Health check endpoint — verifies the service and DB are reachable."""
    db_ok = False
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
            db_ok = True
    except Exception:
        db_ok = False

    return {
        "status": "ok" if db_ok else "degraded",
        "database": "connected" if db_ok else "unreachable",
    }
