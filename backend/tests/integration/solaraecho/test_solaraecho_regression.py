"""End-to-end API, service, repeatability, and regression integration tests (SE-MVP-S13)."""

from __future__ import annotations

import math
import sys
from typing import Any

import pytest

from app.api.routes.solaraecho import ModelDiscoveryResponse
from app.main import create_app
from app.solaraecho import (
    PredictionResponse,
    PredictionService,
    watts_to_dbm,
)
from app.solaraecho.evaluation import (
    AnalyticalFixtureCase,
    BoundaryCaseFixture,
    evaluate_analytical_fixtures,
    load_analytical_fixtures,
)
from tests.unit.solaraecho._asgi_client import ASGITestClient

SUITE = load_analytical_fixtures()

pytestmark = pytest.mark.integration


class TestFixtureToApiParity:
    @pytest.mark.parametrize(
        "fixture",
        SUITE.prediction_fixtures,
        ids=lambda item: item.fixture_id,
    )
    def test_analytical_fixture_matches_through_http_api_and_service(
        self,
        fixture: AnalyticalFixtureCase,
    ) -> None:
        client = ASGITestClient(create_app())
        service = PredictionService()

        payload = fixture.request.model_dump(mode="json")
        http_response = client.post("/api/v1/solaraecho/predict", json_body=payload)
        assert http_response.status_code == 200

        api_result = PredictionResponse.model_validate(http_response.json())
        service_result = service.predict(fixture.request)

        assert api_result == service_result
        assert (
            abs(api_result.distance_m - fixture.expected_distance_m) <= fixture.distance_tolerance_m
        )
        assert (
            abs(api_result.path_loss_db - fixture.expected_path_loss_db)
            <= fixture.path_loss_tolerance_db
        )
        assert (
            abs(api_result.received_power_dbm - fixture.expected_received_power_dbm)
            <= fixture.received_power_tolerance_db
        )

    @pytest.mark.parametrize(
        "fixture",
        SUITE.boundary_cases,
        ids=lambda item: item.fixture_id,
    )
    def test_boundary_fixture_returns_predictable_422_over_http_api(
        self,
        fixture: BoundaryCaseFixture,
    ) -> None:
        client = ASGITestClient(create_app())
        response = client.post("/api/v1/solaraecho/predict", json_body=fixture.payload)

        assert response.status_code == 422
        body = response.json()
        assert body["error"]["code"] == fixture.expected_error_code
        assert isinstance(body["error"]["message"], str)
        assert body["error"]["message"]


class TestRepeatabilityAndDeterminism:
    def test_model_discovery_is_deterministic_across_fresh_app_instances(self) -> None:
        first = ASGITestClient(create_app()).get("/api/v1/solaraecho/models")
        second = ASGITestClient(create_app()).get("/api/v1/solaraecho/models")

        assert first.status_code == 200
        assert second.status_code == 200
        assert first.body == second.body

        discovery = ModelDiscoveryResponse.model_validate(first.json())
        assert [(m.model_id, m.version) for m in discovery.models] == [
            ("fspl", "0.1.0"),
            ("log_distance", "0.1.0"),
        ]

    def test_deterministic_and_seeded_predictions_repeat_identically_over_api(self) -> None:
        client = ASGITestClient(create_app())

        # Deterministic FSPL repeats byte-for-byte.
        fspl_payload = SUITE.prediction_fixtures[0].request.model_dump(mode="json")
        run_a = client.post("/api/v1/solaraecho/predict", json_body=fspl_payload)
        run_b = client.post("/api/v1/solaraecho/predict", json_body=fspl_payload)
        assert run_a.status_code == 200
        assert run_a.body == run_b.body

        # Seeded log-distance repeats byte-for-byte with identical seed and differs with new seed.
        seeded_payload: dict[str, Any] = {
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
        seeded_a = client.post("/api/v1/solaraecho/predict", json_body=seeded_payload)
        seeded_b = client.post("/api/v1/solaraecho/predict", json_body=seeded_payload)
        assert seeded_a.status_code == 200
        assert seeded_a.body == seeded_b.body

        different_seed = {
            **seeded_payload,
            "model_parameters": {**seeded_payload["model_parameters"], "random_seed": 2027},
        }
        seeded_c = client.post("/api/v1/solaraecho/predict", json_body=different_seed)
        assert seeded_c.status_code == 200
        assert seeded_c.json()["path_loss_db"] != seeded_a.json()["path_loss_db"]

    def test_evaluation_harness_report_is_repeatable(self) -> None:
        first = evaluate_analytical_fixtures()
        second = evaluate_analytical_fixtures()
        assert first == second


class TestFrontendScenarioContractIntegration:
    def test_bundled_frontend_demonstration_scenarios_succeed_end_to_end(self) -> None:
        """Verify EXP-001..EXP-005 payloads produced by frontend validation against the real API."""

        client = ASGITestClient(create_app())
        base_tx = {"coordinates": {"latitude": 36.1, "longitude": -115.2}, "antenna_gain_dbi": 0.0}
        base_rx = {
            "coordinates": {"latitude": 36.145, "longitude": -115.2},
            "antenna_gain_dbi": 0.0,
        }

        exp_001 = client.post(
            "/api/v1/solaraecho/predict",
            json_body={
                "schema_version": "0.1",
                "model_id": "fspl",
                "transmitter": {**base_tx, "power_dbm": watts_to_dbm(5.0)},
                "receiver": base_rx,
                "frequency_mhz": 146.52,
                "additional_losses_db": 0.0,
                "model_parameters": {},
            },
        )
        exp_002 = client.post(
            "/api/v1/solaraecho/predict",
            json_body={
                "schema_version": "0.1",
                "model_id": "fspl",
                "transmitter": {**base_tx, "power_dbm": watts_to_dbm(5.0)},
                "receiver": base_rx,
                "frequency_mhz": 446.0,
                "additional_losses_db": 0.0,
                "model_parameters": {},
            },
        )
        exp_003 = client.post(
            "/api/v1/solaraecho/predict",
            json_body={
                "schema_version": "0.1",
                "model_id": "fspl",
                "transmitter": {**base_tx, "power_dbm": watts_to_dbm(50.0)},
                "receiver": base_rx,
                "frequency_mhz": 146.52,
                "additional_losses_db": 0.0,
                "model_parameters": {},
            },
        )
        exp_004 = client.post(
            "/api/v1/solaraecho/predict",
            json_body={
                "schema_version": "0.1",
                "model_id": "fspl",
                "transmitter": {
                    **base_tx,
                    "power_dbm": watts_to_dbm(5.0),
                    "antenna_gain_dbi": 3.0,
                },
                "receiver": base_rx,
                "frequency_mhz": 146.52,
                "additional_losses_db": 0.0,
                "model_parameters": {},
            },
        )
        exp_005 = client.post(
            "/api/v1/solaraecho/predict",
            json_body={
                "schema_version": "0.1",
                "model_id": "log_distance",
                "transmitter": {**base_tx, "power_dbm": watts_to_dbm(5.0)},
                "receiver": base_rx,
                "frequency_mhz": 146.52,
                "additional_losses_db": 0.0,
                "model_parameters": {
                    "reference_distance_m": 100.0,
                    "reference_loss_db": 55.77,
                    "path_loss_exponent": 3.0,
                    "shadowing_std_db": 0.0,
                },
            },
        )

        for response in (exp_001, exp_002, exp_003, exp_004, exp_005):
            assert response.status_code == 200

        r1 = PredictionResponse.model_validate(exp_001.json())
        r2 = PredictionResponse.model_validate(exp_002.json())
        r3 = PredictionResponse.model_validate(exp_003.json())
        r4 = PredictionResponse.model_validate(exp_004.json())
        r5 = PredictionResponse.model_validate(exp_005.json())

        # EXP-002 (446 MHz) has higher FSPL than EXP-001 (146.52 MHz).
        assert r2.path_loss_db > r1.path_loss_db
        # EXP-003 (50 W vs 5 W) raises received power by +10 dB with identical path loss.
        assert math.isclose(r3.path_loss_db, r1.path_loss_db, abs_tol=1e-9)
        assert math.isclose(r3.received_power_dbm - r1.received_power_dbm, 10.0, abs_tol=1e-9)
        # EXP-004 (+3 dBi TX gain) raises received power by +3 dB with identical path loss.
        assert math.isclose(r4.received_power_dbm - r1.received_power_dbm, 3.0, abs_tol=1e-9)
        # EXP-005 (log_distance n=3) exceeds FSPL over ~5 km.
        assert r5.path_loss_db > r1.path_loss_db

        # Confirm stateless runtime: no database libraries imported.
        assert "sqlalchemy" not in sys.modules
        assert "psycopg" not in sys.modules
