"""Contract and error-mapping tests for POST /api/v1/solaraecho/predict (SE-MVP-S10)."""

from __future__ import annotations

import math
import sys
from typing import Any

import pytest

from app.api.routes.solaraecho import get_prediction_service
from app.main import create_app
from app.solaraecho import (
    ModelCapabilities,
    ModelRegistry,
    PathLossResult,
    PredictionResponse,
    PredictionService,
    PropagationPathInput,
    watts_to_dbm,
)
from tests.unit.solaraecho._asgi_client import ASGITestClient


def _fspl_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema_version": "0.1",
        "model_id": "fspl",
        "transmitter": {
            "coordinates": {"latitude": 45.5231, "longitude": -122.6765},
            "power_dbm": watts_to_dbm(5.0),
            "antenna_gain_dbi": 0.0,
        },
        "receiver": {
            "coordinates": {"latitude": 45.568092, "longitude": -122.6765},
            "antenna_gain_dbi": 0.0,
        },
        "frequency_mhz": 146.52,
        "additional_losses_db": 0.0,
        "model_parameters": {},
    }
    payload.update(overrides)
    return payload


def _log_distance_payload(**overrides: Any) -> dict[str, Any]:
    payload = _fspl_payload(
        model_id="log_distance",
        frequency_mhz=915.0,
        additional_losses_db=2.0,
        model_parameters={
            "reference_distance_m": 100.0,
            "reference_loss_db": 60.0,
            "path_loss_exponent": 3.0,
        },
    )
    payload["transmitter"]["power_dbm"] = 30.0
    payload.update(overrides)
    return payload


class _BrokenContractModel:
    """Stub model violating its output contract to verify HTTP 500 error mapping."""

    def __init__(self) -> None:
        self._capabilities = ModelCapabilities(
            model_id="broken_stub",
            version="0.1.0",
            display_name="Broken Stub",
            summary="Intentionally returns wrong model_id.",
            category="analytical_physics",
            assumptions=("Test stub only.",),
            limitations=("Contract violation test stub.",),
        )

    @property
    def capabilities(self) -> ModelCapabilities:
        return self._capabilities

    def check_applicability(self, inputs: PropagationPathInput) -> tuple[str, ...]:
        return ()

    def predict_path_loss(self, inputs: PropagationPathInput) -> PathLossResult:
        return PathLossResult(
            model_id="wrong_id",
            model_version="0.1.0",
            path_loss_db=80.0,
            assumptions=("Test stub only.",),
        )


class TestPredictEndpoint:
    def test_valid_fspl_request_returns_versioned_prediction(self) -> None:
        client = ASGITestClient(create_app())
        response = client.post("/api/v1/solaraecho/predict", json_body=_fspl_payload())

        assert response.status_code == 200
        result = PredictionResponse.model_validate(response.json())
        assert result.schema_version == "0.1"
        assert result.provenance == "analytical_modeled"
        assert result.empirical_validation_status == "unvalidated_analytical_baseline"
        assert result.model.model_id == "fspl"
        assert result.model.version == "0.1.0"
        assert abs(result.distance_km - 5.0) < 0.002
        assert abs(result.path_loss_db - 89.74) <= 0.05
        assert abs(result.received_power_dbm - (-52.75)) <= 0.05
        assert result.assumptions
        assert all(metric.supported is False for metric in result.unsupported_metrics)

    def test_valid_log_distance_deterministic_and_seeded_requests(self) -> None:
        client = ASGITestClient(create_app())
        mean_resp = client.post("/api/v1/solaraecho/predict", json_body=_log_distance_payload())
        assert mean_resp.status_code == 200
        mean = PredictionResponse.model_validate(mean_resp.json())
        expected_pl = 60.0 + 30.0 * math.log10(mean.distance_m / 100.0)
        assert math.isclose(mean.path_loss_db, expected_pl, abs_tol=1e-9)
        assert mean.parameters_used["shadowing_sample_db"] == 0.0

        seeded_payload = _log_distance_payload(
            model_parameters={
                "reference_distance_m": 100.0,
                "reference_loss_db": 60.0,
                "path_loss_exponent": 3.0,
                "shadowing_std_db": 3.5,
                "random_seed": 42,
            }
        )
        first = client.post("/api/v1/solaraecho/predict", json_body=seeded_payload)
        second = client.post("/api/v1/solaraecho/predict", json_body=seeded_payload)
        assert first.status_code == 200
        assert second.status_code == 200
        assert first.json() == second.json()
        assert first.json()["path_loss_db"] != mean.path_loss_db

    def test_unknown_model_and_unknown_version_return_422_unknown_model(self) -> None:
        client = ASGITestClient(create_app())

        unknown_id = client.post(
            "/api/v1/solaraecho/predict",
            json_body=_fspl_payload(model_id="itu_p1812"),
        )
        assert unknown_id.status_code == 422
        assert unknown_id.json()["error"]["code"] == "unknown_model"

        unknown_ver = client.post(
            "/api/v1/solaraecho/predict",
            json_body=_fspl_payload(model_version="9.9.9"),
        )
        assert unknown_ver.status_code == 422
        assert unknown_ver.json()["error"]["code"] == "unknown_model"

    def test_invalid_model_parameters_return_422_invalid_model_parameters(self) -> None:
        client = ASGITestClient(create_app())

        missing_params = client.post(
            "/api/v1/solaraecho/predict",
            json_body=_log_distance_payload(model_parameters={}),
        )
        assert missing_params.status_code == 422
        assert missing_params.json()["error"]["code"] == "invalid_model_parameters"

        unexpected_fspl_param = client.post(
            "/api/v1/solaraecho/predict",
            json_body=_fspl_payload(model_parameters={"exponent": 2.0}),
        )
        assert unexpected_fspl_param.status_code == 422
        assert unexpected_fspl_param.json()["error"]["code"] == "invalid_model_parameters"

    def test_distance_below_reference_returns_422_model_not_applicable(self) -> None:
        client = ASGITestClient(create_app())
        response = client.post(
            "/api/v1/solaraecho/predict",
            json_body=_log_distance_payload(
                model_parameters={
                    "reference_distance_m": 10_000.0,
                    "reference_loss_db": 90.0,
                    "path_loss_exponent": 2.5,
                }
            ),
        )
        assert response.status_code == 422
        body = response.json()
        assert body["error"]["code"] == "model_not_applicable"
        assert "reference_distance_m" in body["error"]["message"]

    @pytest.mark.parametrize(
        "bad_payload",
        [
            _fspl_payload(frequency_mhz=0.0),
            _fspl_payload(frequency_mhz=-146.52),
            _fspl_payload(frequency_mhz=True),
            _fspl_payload(additional_losses_db=-1.0),
            _fspl_payload(
                receiver={
                    "coordinates": {"latitude": 45.5231, "longitude": -122.6765},
                    "antenna_gain_dbi": 0.0,
                }
            ),
            _fspl_payload(
                transmitter={
                    "coordinates": {"latitude": 95.0, "longitude": 0.0},
                    "power_dbm": 30.0,
                    "antenna_gain_dbi": 0.0,
                }
            ),
            _fspl_payload(extra_field="not-allowed"),
        ],
    )
    def test_schema_validation_errors_return_422_with_json_safe_details(
        self,
        bad_payload: dict[str, Any],
    ) -> None:
        client = ASGITestClient(create_app())
        response = client.post("/api/v1/solaraecho/predict", json_body=bad_payload)

        assert response.status_code == 422
        body = response.json()
        assert body["error"]["code"] == "validation_error"
        assert body["error"]["message"] == "Request validation failed"
        assert isinstance(body["error"]["details"], list)
        assert body["error"]["details"]

    def test_nonfinite_json_and_malformed_json_return_422_validation_error(self) -> None:
        client = ASGITestClient(create_app())

        nan_response = client.post(
            "/api/v1/solaraecho/predict",
            raw_body=b'{"model_id":"fspl","frequency_mhz":NaN}',
        )
        assert nan_response.status_code == 422
        assert nan_response.json()["error"]["code"] == "validation_error"

        malformed = client.post("/api/v1/solaraecho/predict", raw_body=b"{not-json")
        assert malformed.status_code == 422
        assert malformed.json()["error"]["code"] == "validation_error"

    def test_contract_violation_returns_500_model_contract_violation(self) -> None:
        app = create_app()
        custom_service = PredictionService(ModelRegistry((_BrokenContractModel(),)))
        app.dependency_overrides[get_prediction_service] = lambda: custom_service
        client = ASGITestClient(app)

        response = client.post(
            "/api/v1/solaraecho/predict",
            json_body=_fspl_payload(model_id="broken_stub"),
        )
        assert response.status_code == 500
        assert response.json()["error"]["code"] == "model_contract_violation"

    def test_openapi_documents_predict_endpoint_and_no_database_is_imported(self) -> None:
        client = ASGITestClient(create_app())
        schema = client.get("/openapi.json").json()

        predict_op = schema["paths"]["/api/v1/solaraecho/predict"]["post"]
        assert predict_op["summary"]
        assert predict_op["description"]
        assert "solaraecho" in predict_op["tags"]

        req_ref = predict_op["requestBody"]["content"]["application/json"]["schema"]["$ref"]
        resp_ref = predict_op["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
        assert req_ref == "#/components/schemas/PredictionRequest"
        assert resp_ref == "#/components/schemas/PredictionResponse"
        assert "422" in predict_op["responses"]
        assert "500" in predict_op["responses"]

        assert "sqlalchemy" not in sys.modules
        assert "psycopg" not in sys.modules

    def test_terrain_provider_and_inline_profile_surface_fresnel_and_warnings(self) -> None:
        client = ASGITestClient(create_app())

        # 1. Provider-backed terrain profile activates terrain_clearance_m
        provider_payload = _fspl_payload(
            terrain={"provider_id": "fixture_flat_earth", "sample_count": 17},
        )
        provider_payload["transmitter"]["antenna_height_m"] = 60.0
        provider_payload["receiver"]["antenna_height_m"] = 60.0
        ok_resp = client.post("/api/v1/solaraecho/predict", json_body=provider_payload)
        assert ok_resp.status_code == 200
        parsed = PredictionResponse.model_validate(ok_resp.json())
        assert parsed.fresnel_clearance is not None
        assert parsed.terrain_clearance_m == parsed.fresnel_clearance.min_clearance_m
        assert parsed.fresnel_clearance.clearance_status == "clear"
        assert "terrain_clearance_m" not in {m.name for m in parsed.unsupported_metrics}

        # 2. Inline obstructed knife-edge profile triggers LOS obstruction warning
        inline_payload = _fspl_payload(
            terrain={
                "profile": {
                    "samples": [
                        {"distance_m": 0.0, "elevation_m": 50.0},
                        {"distance_m": 2500.0, "elevation_m": 120.0},
                        {"distance_m": 5000.0, "elevation_m": 50.0},
                    ],
                    "provenance": {
                        "source_id": "api_ridge_test",
                        "source_kind": "inline_profile",
                    },
                }
            }
        )
        inline_payload["transmitter"]["antenna_height_m"] = 10.0
        inline_payload["receiver"]["antenna_height_m"] = 10.0
        obstructed = client.post("/api/v1/solaraecho/predict", json_body=inline_payload)
        assert obstructed.status_code == 200
        obs_parsed = PredictionResponse.model_validate(obstructed.json())
        assert obs_parsed.fresnel_clearance is not None
        assert obs_parsed.fresnel_clearance.line_of_sight_obstructed is True
        assert obs_parsed.terrain_clearance_m is not None
        assert obs_parsed.terrain_clearance_m < 0.0
        assert any("line-of-sight obstruction" in w.lower() for w in obs_parsed.warnings)

    def test_unknown_terrain_provider_and_mismatched_profile_return_422(self) -> None:
        client = ASGITestClient(create_app())

        unknown = client.post(
            "/api/v1/solaraecho/predict",
            json_body=_fspl_payload(terrain={"provider_id": "missing_dem_provider"}),
        )
        assert unknown.status_code == 422
        assert unknown.json()["error"]["code"] == "unknown_terrain_provider"

        mismatched = client.post(
            "/api/v1/solaraecho/predict",
            json_body=_fspl_payload(
                terrain={
                    "profile": {
                        "samples": [
                            {"distance_m": 0.0, "elevation_m": 0.0},
                            {"distance_m": 250.0, "elevation_m": 0.0},
                        ],
                        "provenance": {
                            "source_id": "short_profile",
                            "source_kind": "inline_profile",
                        },
                    }
                }
            ),
        )
        assert mismatched.status_code == 422
        assert mismatched.json()["error"]["code"] == "invalid_terrain_profile"

    def test_beyond_radio_horizon_request_returns_200_with_horizon_warning(self) -> None:
        client = ASGITestClient(create_app())
        payload = _fspl_payload()
        payload["transmitter"]["antenna_height_m"] = 5.0
        payload["receiver"]["coordinates"] = {"latitude": 45.8830, "longitude": -122.6765}
        payload["receiver"]["antenna_height_m"] = 5.0

        resp = client.post("/api/v1/solaraecho/predict", json_body=payload)
        assert resp.status_code == 200
        parsed = PredictionResponse.model_validate(resp.json())
        assert parsed.terrain_clearance_m is None
        assert any("radio horizon" in w.lower() for w in parsed.warnings)
