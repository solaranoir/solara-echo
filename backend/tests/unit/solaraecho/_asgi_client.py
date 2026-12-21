"""Minimal typed ASGI test helper for exercising FastAPI apps without httpx."""

from __future__ import annotations

import asyncio
import json
from collections.abc import MutableMapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

from fastapi import FastAPI


@dataclass(frozen=True)
class ASGIResponse:
    """Captured HTTP response returned from an in-process ASGI call."""

    status_code: int
    headers: dict[str, str]
    body: bytes

    def json(self) -> Any:
        return json.loads(self.body.decode("utf-8"))


class ASGITestClient:
    """Invoke a FastAPI ASGI application synchronously in-process."""

    def __init__(self, app: FastAPI) -> None:
        self._app = app

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        json_body: Any = None,
        raw_body: bytes | None = None,
        content_type: str = "application/json",
    ) -> ASGIResponse:
        return asyncio.run(
            self._send(
                method=method,
                path=path,
                params=params,
                json_body=json_body,
                raw_body=raw_body,
                content_type=content_type,
            )
        )

    def get(self, path: str, *, params: dict[str, str] | None = None) -> ASGIResponse:
        return self.request("GET", path, params=params)

    def post(
        self,
        path: str,
        *,
        json_body: Any = None,
        raw_body: bytes | None = None,
        content_type: str = "application/json",
    ) -> ASGIResponse:
        return self.request(
            "POST",
            path,
            json_body=json_body,
            raw_body=raw_body,
            content_type=content_type,
        )

    async def _send(
        self,
        *,
        method: str,
        path: str,
        params: dict[str, str] | None,
        json_body: Any,
        raw_body: bytes | None,
        content_type: str,
    ) -> ASGIResponse:
        if raw_body is not None:
            payload = raw_body
        elif json_body is not None:
            payload = json.dumps(json_body, allow_nan=True).encode("utf-8")
        else:
            payload = b""

        headers: list[tuple[bytes, bytes]] = [(b"host", b"testserver")]
        if payload:
            headers.append((b"content-type", content_type.encode("latin-1")))
            headers.append((b"content-length", str(len(payload)).encode("latin-1")))

        query_string = urlencode(params or {}).encode("latin-1")
        scope: dict[str, Any] = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": method.upper(),
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("latin-1"),
            "query_string": query_string,
            "headers": headers,
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
        }

        sent_body = False

        async def receive() -> dict[str, Any]:
            nonlocal sent_body
            if not sent_body:
                sent_body = True
                return {"type": "http.request", "body": payload, "more_body": False}
            return {"type": "http.disconnect"}

        status_code = 500
        response_headers: dict[str, str] = {}
        chunks: list[bytes] = []

        async def send(message: MutableMapping[str, Any]) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                for raw_name, raw_value in message.get("headers", []):
                    response_headers[raw_name.decode("latin-1").lower()] = raw_value.decode(
                        "latin-1"
                    )
            elif message["type"] == "http.response.body":
                chunks.append(bytes(message.get("body", b"")))

        await self._app(scope, receive, send)
        return ASGIResponse(
            status_code=status_code,
            headers=response_headers,
            body=b"".join(chunks),
        )
