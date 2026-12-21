"""Unit tests for the configurable log-distance path-loss baseline (SE-MVP-S06)."""

from __future__ import annotations

import math

import pytest

from app.solaraecho.errors import ModelApplicabilityError, ModelValidationError
from app.solaraecho.models.log_distance import (
    LogDistancePathLossModel,
    calculate_log_distance_db,
)
from app.solaraecho.protocol import PropagationModel, validate_path_loss_result
from app.solaraecho.schemas import (
    GeographicCoordinates,
    ModelParameterValue,
    PropagationPathInput,
    ReceiverInput,
    TransmitterInput,
)


def _path_input(
    *,
    distance_m: float = 1_000.0,
    frequency_hz: float = 146_520_000.0,
    model_parameters: dict[str, ModelParameterValue] | None = None,
) -> PropagationPathInput:
    params: dict[str, ModelParameterValue] = (
        {
            "reference_distance_m": 100.0,
            "reference_loss_db": 55.77,
            "path_loss_exponent": 3.0,
        }
        if model_parameters is None
        else model_parameters
    )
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
        model_parameters=params,
    )


class TestCalculateLogDistanceDb:
    def test_at_reference_distance_equals_reference_loss(self) -> None:
        loss_db, shadowing_db = calculate_log_distance_db(
            distance_m=100.0,
            reference_distance_m=100.0,
            reference_loss_db=55.77,
            path_loss_exponent=3.2,
        )
        assert math.isclose(loss_db, 55.77, abs_tol=1e-12)
        assert shadowing_db == 0.0

    @pytest.mark.parametrize("exponent", [1.8, 2.0, 2.7, 3.5, 4.0])
    def test_decade_distance_change_adds_10n_db(self, exponent: float) -> None:
        d0 = 100.0
        l0 = 50.0
        at_d0, _ = calculate_log_distance_db(
            distance_m=d0,
            reference_distance_m=d0,
            reference_loss_db=l0,
            path_loss_exponent=exponent,
        )
        at_10_d0, _ = calculate_log_distance_db(
            distance_m=10.0 * d0,
            reference_distance_m=d0,
            reference_loss_db=l0,
            path_loss_exponent=exponent,
        )
        at_100_d0, _ = calculate_log_distance_db(
            distance_m=100.0 * d0,
            reference_distance_m=d0,
            reference_loss_db=l0,
            path_loss_exponent=exponent,
        )
        assert math.isclose(at_10_d0 - at_d0, 10.0 * exponent, abs_tol=1e-9)
        assert math.isclose(at_100_d0 - at_d0, 20.0 * exponent, abs_tol=1e-9)

    def test_rejects_distance_below_reference_distance(self) -> None:
        with pytest.raises(ModelApplicabilityError) as exc_info:
            calculate_log_distance_db(
                distance_m=99.99,
                reference_distance_m=100.0,
                reference_loss_db=55.77,
                path_loss_exponent=3.0,
            )
        assert exc_info.value.code == "model_not_applicable"
        assert exc_info.value.model_id == "log_distance"

    def test_seeded_shadowing_is_repeatable_and_varies_across_seeds(self) -> None:
        first_loss, first_sample = calculate_log_distance_db(
            distance_m=1_000.0,
            reference_distance_m=100.0,
            reference_loss_db=55.77,
            path_loss_exponent=3.0,
            shadowing_std_db=4.0,
            random_seed=42,
        )
        second_loss, second_sample = calculate_log_distance_db(
            distance_m=1_000.0,
            reference_distance_m=100.0,
            reference_loss_db=55.77,
            path_loss_exponent=3.0,
            shadowing_std_db=4.0,
            random_seed=42,
        )
        other_loss, other_sample = calculate_log_distance_db(
            distance_m=1_000.0,
            reference_distance_m=100.0,
            reference_loss_db=55.77,
            path_loss_exponent=3.0,
            shadowing_std_db=4.0,
            random_seed=43,
        )
        assert first_loss == second_loss
        assert first_sample == second_sample
        assert first_sample != 0.0
        assert first_loss != other_loss
        assert first_sample != other_sample
        assert math.isclose(first_loss, 55.77 + 30.0 + first_sample, abs_tol=1e-12)


class TestLogDistancePathLossModel:
    def test_satisfies_protocol_and_declares_parameters(self) -> None:
        model = LogDistancePathLossModel()
        assert isinstance(model, PropagationModel)
        caps = model.capabilities
        assert caps.model_id == "log_distance"
        assert caps.version == "0.1.0"
        assert caps.deterministic_default is True
        assert caps.supports_seeded_stochasticity is True
        assert caps.is_empirically_calibrated is False
        param_names = {spec.name for spec in caps.parameters}
        assert param_names == {
            "reference_distance_m",
            "reference_loss_db",
            "path_loss_exponent",
            "shadowing_std_db",
            "random_seed",
        }

    def test_default_prediction_is_deterministic_mean_and_passes_contract_check(self) -> None:
        model = LogDistancePathLossModel()
        result = model.predict_path_loss(_path_input(distance_m=1_000.0))
        verified = validate_path_loss_result(model, result)
        assert math.isclose(verified.path_loss_db, 85.77, abs_tol=1e-12)
        assert verified.parameters_used["shadowing_std_db"] == 0.0
        assert verified.parameters_used["shadowing_sample_db"] == 0.0
        assert verified.warnings == ()

    def test_seeded_shadowing_emits_advisory_and_repeats(self) -> None:
        model = LogDistancePathLossModel()
        inputs = _path_input(
            distance_m=1_000.0,
            model_parameters={
                "reference_distance_m": 100.0,
                "reference_loss_db": 55.77,
                "path_loss_exponent": 3.0,
                "shadowing_std_db": 3.5,
                "random_seed": 2026,
            },
        )
        run1 = model.predict_path_loss(inputs)
        run2 = model.predict_path_loss(inputs)
        assert run1 == run2
        assert run1.parameters_used["random_seed"] == 2026
        assert any("shadowing" in w.lower() for w in run1.warnings)

    @pytest.mark.parametrize(
        "bad_params",
        [
            {},
            {"reference_distance_m": 0.0, "reference_loss_db": 50.0, "path_loss_exponent": 2.0},
            {"reference_distance_m": -10.0, "reference_loss_db": 50.0, "path_loss_exponent": 2.0},
            {"reference_distance_m": 100.0, "reference_loss_db": 50.0, "path_loss_exponent": 0.0},
            {"reference_distance_m": 100.0, "reference_loss_db": 50.0, "path_loss_exponent": -2.0},
            {
                "reference_distance_m": 100.0,
                "reference_loss_db": 50.0,
                "path_loss_exponent": 2.0,
                "shadowing_std_db": -1.0,
            },
            {
                "reference_distance_m": 100.0,
                "reference_loss_db": 50.0,
                "path_loss_exponent": 2.0,
                "shadowing_std_db": 2.5,
            },
            {
                "reference_distance_m": 100.0,
                "reference_loss_db": 50.0,
                "path_loss_exponent": 2.0,
                "shadowing_std_db": 2.5,
                "random_seed": True,
            },
            {
                "reference_distance_m": 100.0,
                "reference_loss_db": 50.0,
                "path_loss_exponent": 2.0,
                "unexpected_param": 1.0,
            },
        ],
    )
    def test_rejects_invalid_or_incomplete_parameters(
        self,
        bad_params: dict[str, ModelParameterValue],
    ) -> None:
        model = LogDistancePathLossModel()
        with pytest.raises(ModelValidationError) as exc_info:
            model.predict_path_loss(_path_input(distance_m=1_000.0, model_parameters=bad_params))
        assert exc_info.value.code == "invalid_model_parameters"

    def test_model_rejects_distance_below_reference_distance(self) -> None:
        model = LogDistancePathLossModel()
        with pytest.raises(ModelApplicabilityError):
            model.predict_path_loss(_path_input(distance_m=50.0))
