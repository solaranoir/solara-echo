"""Unit tests for SolaraEcho prediction schemas and unit contracts (SE-MVP-S02)."""

from __future__ import annotations

import math
from typing import Any

import pytest
from pydantic import ValidationError

from app.solaraecho.schemas import (
    DEFAULT_UNSUPPORTED_METRICS,
    SCHEMA_VERSION,
    GeographicCoordinates,
    LinkBudgetSummary,
    ModelReference,
    PathLossResult,
    PredictionRequest,
    PredictionResponse,
    PropagationPathInput,
    ReceiverInput,
    TransmitterInput,
    UnitSemantics,
    UnsupportedMetric,
)


def _sample_tx() -> TransmitterInput:
    return TransmitterInput(
        coordinates=GeographicCoordinates(latitude=45.5231, longitude=-122.6765),
        power_dbm=36.99,
        antenna_gain_dbi=2.15,
    )


def _sample_rx() -> ReceiverInput:
    return ReceiverInput(
        coordinates=GeographicCoordinates(latitude=45.5681, longitude=-122.6765),
        antenna_gain_dbi=0.0,
    )


def _sample_request(**overrides: Any) -> PredictionRequest:
    payload: dict[str, Any] = {
        "model_id": "fspl",
        "transmitter": _sample_tx(),
        "receiver": _sample_rx(),
        "frequency_mhz": 146.52,
        "additional_losses_db": 1.5,
    }
    payload.update(overrides)
    return PredictionRequest.model_validate(payload)


class TestGeographicCoordinates:
    def test_accepts_valid_boundary_coordinates(self) -> None:
        south_west = GeographicCoordinates(latitude=-90.0, longitude=-180.0)
        north_east = GeographicCoordinates(latitude=90.0, longitude=180.0)
        assert south_west.latitude == -90.0
        assert north_east.longitude == 180.0

    @pytest.mark.parametrize(
        ("lat", "lon"),
        [
            (-90.0001, 0.0),
            (90.0001, 0.0),
            (0.0, -180.0001),
            (0.0, 180.0001),
            (math.nan, 0.0),
            (0.0, math.inf),
            (-math.inf, 0.0),
        ],
    )
    def test_rejects_out_of_range_and_nonfinite_coordinates(
        self,
        lat: float,
        lon: float,
    ) -> None:
        with pytest.raises(ValidationError):
            GeographicCoordinates(latitude=lat, longitude=lon)

    def test_rejects_booleans_and_extra_fields(self) -> None:
        with pytest.raises(ValidationError):
            GeographicCoordinates.model_validate({"latitude": True, "longitude": 0.0})
        with pytest.raises(ValidationError):
            GeographicCoordinates.model_validate(
                {"latitude": 10.0, "longitude": 20.0, "altitude_m": 100.0}
            )


class TestPredictionRequest:
    def test_valid_request_defaults_and_frequency_conversion(self) -> None:
        request = _sample_request()
        assert request.schema_version == SCHEMA_VERSION == "0.1"
        assert request.model_id == "fspl"
        assert request.model_version is None
        assert request.frequency_mhz == 146.52
        assert math.isclose(request.frequency_hz, 146_520_000.0)
        assert request.additional_losses_db == 1.5
        assert request.model_parameters == {}

    def test_allows_negative_tx_power_and_antenna_gains(self) -> None:
        tx = TransmitterInput(
            coordinates=GeographicCoordinates(latitude=0.0, longitude=0.0),
            power_dbm=-10.0,
            antenna_gain_dbi=-3.0,
        )
        rx = ReceiverInput(
            coordinates=GeographicCoordinates(latitude=0.0, longitude=0.1),
            antenna_gain_dbi=-2.5,
        )
        request = PredictionRequest(
            model_id="fspl",
            transmitter=tx,
            receiver=rx,
            frequency_mhz=433.92,
        )
        assert request.transmitter.power_dbm == -10.0
        assert request.transmitter.antenna_gain_dbi == -3.0
        assert request.receiver.antenna_gain_dbi == -2.5

    @pytest.mark.parametrize("frequency_mhz", [0.0, -1.0, -146.52, math.nan, math.inf, -math.inf])
    def test_rejects_non_positive_or_nonfinite_frequency(self, frequency_mhz: float) -> None:
        with pytest.raises(ValidationError):
            _sample_request(frequency_mhz=frequency_mhz)

    def test_rejects_boolean_frequency_power_gains_and_losses(self) -> None:
        with pytest.raises(ValidationError):
            _sample_request(frequency_mhz=True)
        with pytest.raises(ValidationError):
            _sample_request(additional_losses_db=False)
        with pytest.raises(ValidationError):
            TransmitterInput.model_validate(
                {
                    "coordinates": {"latitude": 0.0, "longitude": 0.0},
                    "power_dbm": True,
                }
            )

    @pytest.mark.parametrize("losses", [-0.01, -5.0, math.nan, math.inf])
    def test_rejects_negative_or_nonfinite_additional_losses(self, losses: float) -> None:
        with pytest.raises(ValidationError):
            _sample_request(additional_losses_db=losses)

    @pytest.mark.parametrize(
        ("tx_coords", "rx_coords"),
        [
            (
                GeographicCoordinates(latitude=45.5, longitude=-122.6),
                GeographicCoordinates(latitude=45.5, longitude=-122.6),
            ),
            (
                GeographicCoordinates(latitude=90.0, longitude=0.0),
                GeographicCoordinates(latitude=90.0, longitude=145.0),
            ),
            (
                GeographicCoordinates(latitude=-90.0, longitude=-45.0),
                GeographicCoordinates(latitude=-90.0, longitude=135.0),
            ),
            (
                GeographicCoordinates(latitude=12.5, longitude=-180.0),
                GeographicCoordinates(latitude=12.5, longitude=180.0),
            ),
        ],
    )
    def test_rejects_coincident_endpoints_including_poles_and_antimeridian(
        self,
        tx_coords: GeographicCoordinates,
        rx_coords: GeographicCoordinates,
    ) -> None:
        with pytest.raises(ValidationError, match="coincident"):
            PredictionRequest(
                model_id="fspl",
                transmitter=TransmitterInput(coordinates=tx_coords, power_dbm=30.0),
                receiver=ReceiverInput(coordinates=rx_coords),
                frequency_mhz=146.52,
            )

    @pytest.mark.parametrize("bad_model_id", ["", "   ", "FSPL", "1fspl", "bad model", "fspl/v1"])
    def test_rejects_invalid_model_id(self, bad_model_id: str) -> None:
        with pytest.raises(ValidationError):
            _sample_request(model_id=bad_model_id)

    def test_rejects_nonfinite_or_blank_model_parameters(self) -> None:
        with pytest.raises(ValidationError):
            _sample_request(model_parameters={"exponent": math.nan})
        with pytest.raises(ValidationError):
            _sample_request(model_parameters={"exponent": math.inf})
        with pytest.raises(ValidationError):
            _sample_request(model_parameters={"   ": 2.0})

    def test_rejects_unknown_schema_version_and_extra_fields(self) -> None:
        with pytest.raises(ValidationError):
            _sample_request(schema_version="2.0")
        with pytest.raises(ValidationError):
            _sample_request(unexpected_field=123)

    def test_request_is_immutable(self) -> None:
        request = _sample_request()
        with pytest.raises(ValidationError):
            request.frequency_mhz = 440.0  # type: ignore[misc]


class TestPropagationPathInput:
    def test_from_request_converts_to_canonical_si_units(self) -> None:
        request = _sample_request(model_parameters={"path_loss_exponent": 2.7})
        path_input = PropagationPathInput.from_request(request, distance_m=5_000.0)
        assert path_input.distance_m == 5_000.0
        assert math.isclose(path_input.distance_km, 5.0)
        assert math.isclose(path_input.frequency_hz, 146_520_000.0)
        assert math.isclose(path_input.frequency_mhz, 146.52)
        assert path_input.model_parameters == {"path_loss_exponent": 2.7}

    @pytest.mark.parametrize("distance_m", [0.0, -10.0, math.nan, math.inf])
    def test_rejects_non_positive_or_nonfinite_distance(self, distance_m: float) -> None:
        request = _sample_request()
        with pytest.raises(ValidationError):
            PropagationPathInput.from_request(request, distance_m=distance_m)


class TestPathLossResultAndLinkBudget:
    def test_path_loss_result_requires_non_empty_assumptions(self) -> None:
        with pytest.raises(ValidationError, match="assumptions"):
            PathLossResult(
                model_id="fspl",
                model_version="0.1.0",
                path_loss_db=89.74,
                assumptions=(),
            )
        with pytest.raises(ValidationError, match="non-empty"):
            PathLossResult(
                model_id="fspl",
                model_version="0.1.0",
                path_loss_db=89.74,
                assumptions=("   ",),
            )

    def test_link_budget_enforces_exact_sign_convention(self) -> None:
        # 5 W (36.99 dBm), 2 dBi TX, 3 dBi RX, 89.74 dB PL, 1.25 dB loss -> -49.00 dBm
        budget = LinkBudgetSummary(
            tx_power_dbm=36.99,
            tx_antenna_gain_dbi=2.0,
            rx_antenna_gain_dbi=3.0,
            path_loss_db=89.74,
            additional_losses_db=1.25,
            received_power_dbm=-49.0,
        )
        assert budget.received_power_dbm == -49.0

        with pytest.raises(ValidationError, match="inconsistent"):
            LinkBudgetSummary(
                tx_power_dbm=36.99,
                tx_antenna_gain_dbi=2.0,
                rx_antenna_gain_dbi=3.0,
                path_loss_db=89.74,
                additional_losses_db=1.25,
                received_power_dbm=-40.0,
            )


class TestPredictionResponse:
    def _valid_response(self, **overrides: Any) -> PredictionResponse:
        tx = TransmitterInput(
            coordinates=GeographicCoordinates(latitude=45.5231, longitude=-122.6765),
            power_dbm=36.99,
            antenna_gain_dbi=0.0,
        )
        rx = ReceiverInput(
            coordinates=GeographicCoordinates(latitude=45.5681, longitude=-122.6765),
            antenna_gain_dbi=0.0,
        )
        budget = LinkBudgetSummary(
            tx_power_dbm=36.99,
            tx_antenna_gain_dbi=0.0,
            rx_antenna_gain_dbi=0.0,
            path_loss_db=89.74,
            additional_losses_db=0.0,
            received_power_dbm=-52.75,
        )
        payload: dict[str, Any] = {
            "model": ModelReference(
                model_id="fspl",
                version="0.1.0",
                display_name="Free-Space Path Loss",
            ),
            "transmitter": tx,
            "receiver": rx,
            "frequency_mhz": 146.52,
            "frequency_hz": 146_520_000.0,
            "distance_km": 5.0,
            "distance_m": 5_000.0,
            "path_loss_db": 89.74,
            "received_power_dbm": -52.75,
            "link_budget": budget,
            "assumptions": ("Unobstructed far-field free-space propagation.",),
        }
        payload.update(overrides)
        return PredictionResponse.model_validate(payload)

    def test_valid_response_includes_version_units_provenance_and_unsupported_metrics(
        self,
    ) -> None:
        response = self._valid_response()
        assert response.schema_version == "0.1"
        assert response.provenance == "analytical_modeled"
        assert response.empirical_validation_status == "unvalidated_analytical_baseline"
        assert response.units == UnitSemantics()
        assert response.unsupported_metrics == DEFAULT_UNSUPPORTED_METRICS
        unsupported_names = {metric.name for metric in response.unsupported_metrics}
        assert {
            "angle_of_arrival_deg",
            "terrain_clearance_m",
            "coverage_probability",
            "hf_skywave_reachability",
            "empirical_confidence_interval_db",
        }.issubset(unsupported_names)
        assert all(metric.supported is False for metric in response.unsupported_metrics)

    def test_json_round_trip_preserves_contract(self) -> None:
        response = self._valid_response(warnings=("Idealized baseline; terrain is not modeled.",))
        serialized = response.model_dump_json()
        restored = PredictionResponse.model_validate_json(serialized)
        assert restored == response

    def test_rejects_inconsistent_unit_conversions_and_link_budget_mismatch(self) -> None:
        with pytest.raises(ValidationError, match="frequency_hz"):
            self._valid_response(frequency_hz=146_000_000.0)
        with pytest.raises(ValidationError, match="distance_m"):
            self._valid_response(distance_m=4_900.0)
        with pytest.raises(ValidationError, match="path_loss_db"):
            self._valid_response(path_loss_db=90.0)
        with pytest.raises(ValidationError, match="received_power_dbm"):
            self._valid_response(received_power_dbm=-50.0)

    def test_unsupported_metric_cannot_claim_supported(self) -> None:
        with pytest.raises(ValidationError):
            UnsupportedMetric.model_validate(
                {"name": "angle_of_arrival_deg", "supported": True, "reason": "Not allowed"}
            )
