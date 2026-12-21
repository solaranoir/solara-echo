"""API error schemas and FastAPI exception handlers matching Radio Atlas conventions.

Mirrors ``radio-atlas/backend/app/api/errors.py`` without database dependencies so
SolaraEcho routes remain stateless and drop-in compatible with Radio Atlas (ADR-001).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any, cast

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import (
    RequestValidationError,
    ResponseValidationError,
)
from fastapi.responses import JSONResponse
from pydantic import BaseModel


class APIError(Exception):
    """Structured HTTP API error formatted as ``{"error": {"code": ..., "message": ...}}``."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
    ) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


class APIErrorDetail(BaseModel):
    code: str
    message: str


class APIErrorResponse(BaseModel):
    error: APIErrorDetail


class ValidationErrorDetail(APIErrorDetail):
    details: list[dict[str, object]]


class ValidationErrorResponse(BaseModel):
    error: ValidationErrorDetail


async def api_error_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    del request
    api_error = cast(APIError, exc)
    return JSONResponse(
        status_code=api_error.status_code,
        content={
            "error": {
                "code": api_error.code,
                "message": api_error.message,
            }
        },
    )


async def response_validation_error_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    del request
    if not isinstance(exc, ResponseValidationError):
        raise exc
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "response_validation_error",
                "message": "Response validation failed",
            }
        },
    )


def _sanitize_json_value(value: Any) -> Any:
    """Convert non-finite floats recursively so ``JSONResponse`` never fails with 500."""

    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {key: _sanitize_json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_json_value(item) for item in value]
    return value


def _json_safe_errors(errors: Sequence[Any]) -> list[Any]:
    """Serialize Pydantic validation errors safely for JSONResponse (exceptions and NaN/Inf)."""

    safe = []
    for error in errors:
        entry = dict(error)
        if isinstance(entry.get("ctx"), dict):
            entry["ctx"] = {key: str(value) for key, value in entry["ctx"].items()}
        safe.append(_sanitize_json_value(entry))
    return cast(list[Any], jsonable_encoder(safe))


async def request_validation_error_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    del request
    if not isinstance(exc, RequestValidationError):
        raise exc
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "validation_error",
                "message": "Request validation failed",
                "details": _json_safe_errors(exc.errors()),
            }
        },
    )
