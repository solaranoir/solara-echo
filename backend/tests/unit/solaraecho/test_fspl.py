"""Unit tests for Free-Space Path Loss (FSPL) analytical model (SE-MVP-S05)."""

from __future__ import annotations

import math

import pytest

from app.solaraecho.errors import ModelValidationError
from app.solaraecho.models.fspl import (
    FSPL_CONSTANT_KM_MHZ,
    FreeSpacePathLossModel,
    calculate_fspl_db,
)
from app.solaraecho.protocol import PropagationModel, validate_path_loss_result
from app.solaraecho.schemas import (
    GeographicCoordinates,
    PropagationPathInput,
    ReceiverInput,
    TransmitterInput,
)


def _path_input(
    *,
    distance_m: float = 5_000.0,
    frequency_hz: float = 146_520_000.0,
    model_parameters: dict[str, bool | int | float | str] | None = None,
) -> PropagationPathInput:
    return PropagationPathInput(
        transmitter=TransmitterInput(
            coordinates=GeographicCoordinates(latitude=45.5231, longitude=-122.6765),
            power_dbm=36.99,
        ),
        receiver=ReceiverInput(
            coordinates=GeographicCoordinates(latitude=45.5681, longitude=-122.6765),
        ),
        distance_m=distance_m,
        frequency_hz=frequency_hz,
        model_parameters=model_parameters or {},
    )


class TestCalculateFsplDb:
    def test_5km_at_146_52_mhz_matches_acceptance_criterion(self) -> None:
        # SE-MVP-S05 acceptance criterion: 5 km at 146.52 MHz yields ~89.74 dB within 0.05 dB.
        loss_db = calculate_fspl_db(distance_km=5.0, frequency_mhz=146.52)
        assert abs(loss_db - 89.74) <= 0.05
        # Exact SI speed-of-light form yields 89.74513... dB (~89.75 dB in README).
        assert abs(loss_db - 89.74513) < 1e-4

    def test_doubling_distance_or_frequency_adds_approx_6_02_db(self) -> None:
        base = calculate_fspl_db(distance_km=5.0, frequency_mhz=146.52)
        double_dist = calculate_fspl_db(distance_km=10.0, frequency_mhz=146.52)
        double_freq = calculate_fspl_db(distance_km=5.0, frequency_mhz=293.04)

        expected_delta = 20.0 * math.log10(2.0)  # ~6.0205999 dB
        assert math.isclose(double_dist - base, expected_delta, abs_tol=1e-9)
        assert math.isclose(double_freq - base, expected_delta, abs_tol=1e-9)
        assert abs((double_dist - base) - 6.02) < 0.01

    def test_decade_scaling_adds_20_db(self) -> None:
        base = calculate_fspl_db(distance_km=1.0, frequency_mhz=100.0)
        assert math.isclose(
            calculate_fspl_db(distance_km=10.0, frequency_mhz=100.0) - base,
            20.0,
            abs_tol=1e-9,
        )
        assert math.isclose(
            calculate_fspl_db(distance_km=1.0, frequency_mhz=1_000.0) - base,
            20.0,
            abs_tol=1e-9,
        )
        assert math.isclose(FSPL_CONSTANT_KM_MHZ, 32.44778322, abs_tol=1e-6)

    @pytest.mark.parametrize("bad_value", [0.0, -1.0, math.nan, math.inf, -math.inf, True])
    def test_rejects_invalid_distance_or_frequency(self, bad_value: object) -> None:
        with pytest.raises(ModelValidationError):
            calculate_fspl_db(distance_km=bad_value, frequency_mhz=146.52)  # type: ignore[arg-type]
        with pytest.raises(ModelValidationError):
            calculate_fspl_db(distance_km=5.0, frequency_mhz=bad_value)  # type: ignore[arg-type]


class TestFreeSpacePathLossModel:
    def test_satisfies_protocol_and_exposes_assumptions_and_limitations(self) -> None:
        model = FreeSpacePathLossModel()
        assert isinstance(model, PropagationModel)
        caps = model.capabilities
        assert caps.model_id == "fspl"
        assert caps.version == "0.1.0"
        assert caps.deterministic_default is True
        assert caps.supports_terrain is False
        assert caps.supports_hf_skywave is False
        assert caps.is_empirically_calibrated is False
        assert any("far-field" in text.lower() for text in caps.assumptions)
        assert any("terrain" in text.lower() for text in caps.limitations)

    def test_predict_path_loss_passes_contract_verification(self) -> None:
        model = FreeSpacePathLossModel()
        result = model.predict_path_loss(
            _path_input(distance_m=5_000.0, frequency_hz=146_520_000.0)
        )
        verified = validate_path_loss_result(model, result)
        assert abs(verified.path_loss_db - 89.74) <= 0.05
        assert verified.warnings == ()

    def test_rejects_unexpected_model_parameters(self) -> None:
        model = FreeSpacePathLossModel()
        with pytest.raises(ModelValidationError) as exc_info:
            model.predict_path_loss(_path_input(model_parameters={"exponent": 2.0}))
        assert exc_info.value.code == "invalid_model_parameters"

    def test_emits_advisory_warnings_for_near_field_hf_and_long_paths(self) -> None:
        model = FreeSpacePathLossModel()

        # Near-field: 146.52 MHz wavelength ~2.05 m -> 5 m is < 10 wavelengths.
        near_field = model.predict_path_loss(
            _path_input(distance_m=5.0, frequency_hz=146_520_000.0)
        )
        assert any("near-field" in w.lower() for w in near_field.warnings)

        # HF (< 30 MHz) & long path (> 50 km).
        hf_long = model.predict_path_loss(
            _path_input(distance_m=120_000.0, frequency_hz=14_074_000.0)
        )
        assert any("skywave" in w.lower() for w in hf_long.warnings)
        assert any("50 km" in w.lower() for w in hf_long.warnings)
