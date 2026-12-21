"""Stateless FastAPI application entrypoint for SolaraEcho (SE-MVP-E03).

Mirrors Radio Atlas's ``backend/app/main.py`` structure and exception handlers
without requiring database connectivity or background ingestion workers.
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.exceptions import (
    RequestValidationError,
    ResponseValidationError,
)

from app.api.errors import (
    APIError,
    api_error_handler,
    request_validation_error_handler,
    response_validation_error_handler,
)
from app.api.router import api_router


def create_app() -> FastAPI:
    """Create a stateless FastAPI app serving the versioned SolaraEcho API."""

    application = FastAPI(
        title="SolaraEcho API",
        version="0.1.0",
        description=(
            "Stateless terrestrial radio propagation prediction and model-discovery API "
            "for SolaraSphere: Radio Atlas (v0.1)."
        ),
    )

    application.include_router(api_router)
    application.add_exception_handler(APIError, api_error_handler)
    application.add_exception_handler(RequestValidationError, request_validation_error_handler)
    application.add_exception_handler(ResponseValidationError, response_validation_error_handler)
    return application


app = create_app()
