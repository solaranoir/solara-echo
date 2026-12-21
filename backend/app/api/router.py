"""Top-level API v1 router matching Radio Atlas conventions (ADR-001)."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.routes.solaraecho import router as solaraecho_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(solaraecho_router)
