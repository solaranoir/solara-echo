"""Stateless end-to-end release smoke check for SolaraEcho v0.1 (SE-MVP-S18).

Exercises the FastAPI ASGI application directly (model discovery, FSPL prediction,
log-distance deterministic + seeded repeatability, unknown-model 422 handling),
runs the analytical fixture evaluation harness, and asserts zero database imports.

Usage:
    cd backend && python scripts/smoke_test.py
"""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import MutableMapping
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import create_app  # noqa: E402
from app.solaraecho import PredictionResponse, watts_to_dbm  # noqa: E402
from app.solaraecho.evaluation import evaluate_analytical_fixtures  # noqa: E402


async def _asgi_request(
    method: str,
    path: str,
    *,
    json_body: dict[str, Any] | None = None,
) -> tuple[int, dict[str, Any]]:
    app = create_app()
    payload = json.dumps(json_body).encode("utf-8") if json_body is not None else b""
    headers: list[tuple[bytes, bytes]] = [(b"host", b"smoke.local")]
    if payload:
        headers.append((b"content-type", b"application/json"))
        headers.append((b"content-length", str(len(payload)).encode("latin-1")))

    scope: dict[str, Any] = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("latin-1"),
        "query_string": b"",
        "headers": headers,
        "client": ("127.0.0.1", 0),
        "server": ("smoke.local", 80),
    }

    sent = False

    async def receive() -> dict[str, Any]:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": payload, "more_body": False}
        return {"type": "http.disconnect"}

    status_code = 500
    chunks: list[bytes] = []

    async def send(message: MutableMapping[str, Any]) -> None:
        nonlocal status_code
        if message["type"] == "http.response.start":
            status_code = int(message["status"])
        elif message["type"] == "http.response.body":
            chunks.append(bytes(message.get("body", b"")))

    await app(scope, receive, send)
    body = json.loads(b"".join(chunks).decode("utf-8"))
    return status_code, body


def run_smoke_checks() -> dict[str, Any]:
    """Run all v0.1 release smoke checks and return a structured evidence summary."""

    # 1. Model & terrain-provider discovery.
    models_status, models_body = asyncio.run(_asgi_request("GET", "/api/v1/solaraecho/models"))
    if models_status != 200:
        raise RuntimeError(f"GET /models returned HTTP {models_status}")
    model_ids = [item["model_id"] for item in models_body["models"]]
    if model_ids != ["fspl", "log_distance"]:
        raise RuntimeError(f"Unexpected model discovery list: {model_ids}")
    terrain_provider_ids = [
        item["provider_id"] for item in models_body.get("terrain_providers", [])
    ]
    if "fixture_flat_earth" not in terrain_provider_ids:
        raise RuntimeError(f"Missing default fixture terrain provider: {terrain_provider_ids}")

    # 2. FSPL prediction (~5 km @ 146.52 MHz, 5 W) — v0.1 stateless payload without terrain.
    fspl_status, fspl_body = asyncio.run(
        _asgi_request(
            "POST",
            "/api/v1/solaraecho/predict",
            json_body={
                "schema_version": "0.1",
                "model_id": "fspl",
                "transmitter": {
                    "coordinates": {"latitude": 36.1, "longitude": -115.2},
                    "power_dbm": watts_to_dbm(5.0),
                    "antenna_gain_dbi": 0.0,
                },
                "receiver": {
                    "coordinates": {"latitude": 36.145, "longitude": -115.2},
                    "antenna_gain_dbi": 0.0,
                },
                "frequency_mhz": 146.52,
                "additional_losses_db": 0.0,
                "model_parameters": {},
            },
        )
    )
    if fspl_status != 200:
        raise RuntimeError(f"POST /predict (fspl) returned HTTP {fspl_status}")
    fspl_resp = PredictionResponse.model_validate(fspl_body)
    if abs(fspl_resp.path_loss_db - 89.7334) > 0.01:
        raise RuntimeError(f"Unexpected FSPL path loss: {fspl_resp.path_loss_db}")

    # 2b. FSPL prediction with antenna heights and deterministic terrain fixture.
    terrain_status, terrain_body = asyncio.run(
        _asgi_request(
            "POST",
            "/api/v1/solaraecho/predict",
            json_body={
                "schema_version": "0.1",
                "model_id": "fspl",
                "transmitter": {
                    "coordinates": {"latitude": 36.1, "longitude": -115.2},
                    "power_dbm": watts_to_dbm(5.0),
                    "antenna_gain_dbi": 0.0,
                    "antenna_height_m": 60.0,
                },
                "receiver": {
                    "coordinates": {"latitude": 36.145, "longitude": -115.2},
                    "antenna_gain_dbi": 0.0,
                    "antenna_height_m": 60.0,
                },
                "frequency_mhz": 146.52,
                "terrain": {"provider_id": "fixture_flat_earth", "sample_count": 17},
            },
        )
    )
    if terrain_status != 200:
        raise RuntimeError(f"POST /predict (terrain) returned HTTP {terrain_status}")
    terrain_resp = PredictionResponse.model_validate(terrain_body)
    if (
        terrain_resp.fresnel_clearance is None
        or terrain_resp.terrain_clearance_m is None
        or terrain_resp.fresnel_clearance.clearance_status != "clear"
    ):
        raise RuntimeError("Terrain Fresnel clearance smoke check failed")

    # 3. Log-distance prediction with reproducible seeded shadowing.
    log_payload: dict[str, Any] = {
        "schema_version": "0.1",
        "model_id": "log_distance",
        "transmitter": {
            "coordinates": {"latitude": 0.0, "longitude": 0.0},
            "power_dbm": watts_to_dbm(5.0),
            "antenna_gain_dbi": 0.0,
        },
        "receiver": {
            "coordinates": {"latitude": 0.0, "longitude": 0.008983152841195215},
            "antenna_gain_dbi": 0.0,
        },
        "frequency_mhz": 146.52,
        "additional_losses_db": 0.0,
        "model_parameters": {
            "reference_distance_m": 100.0,
            "reference_loss_db": 55.77,
            "path_loss_exponent": 3.0,
            "shadowing_std_db": 3.5,
            "random_seed": 2026,
        },
    }
    log_status_1, log_body_1 = asyncio.run(
        _asgi_request("POST", "/api/v1/solaraecho/predict", json_body=log_payload)
    )
    log_status_2, log_body_2 = asyncio.run(
        _asgi_request("POST", "/api/v1/solaraecho/predict", json_body=log_payload)
    )
    if log_status_1 != 200 or log_status_2 != 200 or log_body_1 != log_body_2:
        raise RuntimeError("Seeded log_distance smoke check failed repeatability")

    # 4. Unknown model rejection.
    err_status, err_body = asyncio.run(
        _asgi_request(
            "POST",
            "/api/v1/solaraecho/predict",
            json_body={
                "schema_version": "0.1",
                "model_id": "unknown_baseline",
                "transmitter": {
                    "coordinates": {"latitude": 0.0, "longitude": 0.0},
                    "power_dbm": 30.0,
                },
                "receiver": {
                    "coordinates": {"latitude": 0.0, "longitude": 0.01},
                },
                "frequency_mhz": 146.52,
            },
        )
    )
    if err_status != 422 or err_body.get("error", {}).get("code") != "unknown_model":
        raise RuntimeError(f"Unknown model check failed: {err_status} {err_body}")

    # 5. Synthetic analytical fixture evaluation harness.
    report = evaluate_analytical_fixtures()
    if (
        report.dataset_kind != "synthetic_analytical"
        or report.empirical_accuracy_claimed is not False
        or report.failed_samples != 0
        or report.overall_path_loss_metrics.mae_db is None
        or report.overall_path_loss_metrics.mae_db >= 1e-4
    ):
        raise RuntimeError("Analytical fixture evaluation harness smoke check failed")

    # 6. Statelessness assertion (no database driver or ORM imported).
    for forbidden in ("sqlalchemy", "psycopg", "asyncpg"):
        if forbidden in sys.modules:
            raise RuntimeError(f"Unexpected database module imported: {forbidden}")

    return {
        "status": "passed",
        "models_discovered": model_ids,
        "terrain_providers_discovered": terrain_provider_ids,
        "fspl_path_loss_db": round(fspl_resp.path_loss_db, 4),
        "fspl_received_power_dbm": round(fspl_resp.received_power_dbm, 4),
        "terrain_clearance_m": round(terrain_resp.terrain_clearance_m, 4),
        "evaluation_samples": report.evaluated_samples,
        "evaluation_mae_db": report.overall_path_loss_metrics.mae_db,
        "evaluation_rmse_db": report.overall_path_loss_metrics.rmse_db,
        "evaluation_signed_bias_db": report.overall_path_loss_metrics.signed_bias_db,
        "empirical_accuracy_claimed": report.empirical_accuracy_claimed,
    }


def main() -> int:
    summary = run_smoke_checks()
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
