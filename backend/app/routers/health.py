"""Liveness and readiness endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Request, Response
from sqlalchemy import text

from app.db import is_postgres

router = APIRouter(tags=["health"])


@router.get("/health")
def health():
    return {"status": "ok", "service": "studypilot-backend"}


@router.get("/health/ready")
def ready(request: Request, response: Response):
    settings = request.app.state.settings
    engine = request.app.state.engine
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        response.status_code = 503
        return {"status": "unavailable", "database": "error"}
    if not request.app.state.storage.root.is_dir():
        response.status_code = 503
        return {"status": "unavailable", "database": "ok", "storage": "error"}
    return {
        "status": "ready",
        "database": "ok",
        "storage": "ok",
        "pgvector": bool(settings.pgvector_enabled and is_postgres(engine)),
    }
