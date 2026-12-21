"""Unit tests for the composed SolaraEcho PredictionService (SE-MVP-S08)."""

from __future__ import annotations

import math

import pytest

from app.solaraecho import (
    GeographicCoordinates,
    ModelApplicabilityError,
    ModelCapabilities,
    ModelContractError,
    ModelRegistry,
    PathLossResult,
    PredictionRequest,
    PredictionService,
    PropagationPathInput,
    ReceiverInput,
    TransmitterInput,
    UnknownModelError,
    create_default_registry,
    watts_to_dbm,
)


def _five_km_tx_rx(power_dbm: float) -> tuple[TransmitterInput, ReceiverInput]:
    # ~5.00052 km WGS84 meridian separation near 45.5 deg N.
    tx = TransmitterInput(
        coordinates=GeographicCoordinates(latitude=45.5231, longitude=-122.6765),
        power_dbm=power_dbm,
        antenna_gain_dbi=0.0,
    )
    rx = ReceiverInput(
        coordinates=GeographicCoordinates(latitude=45.568092, longitude=-122.6765),
        antenna_gain_dbi=0.0,
    )
    return tx, rx


class _BrokenContractModel:
    """Stub model that intentionally returns a mismatched model_id to test service enforcement."""

    def __init__(self) -> None:
        self._capabilities = ModelCapabilities(
            model_id="broken_stub",
            version="0.1.0",
            display_name="Broken Stub",
            summary="Returns mismatched model_id.",
            category="analytical_physics",
            assumptions=("Test stub only.",),
            limitations=("Intentional contract violation.",),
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


class TestPredictionService:
    def test_default_registry_exposes_both_v0_1_models_deterministically(self) -> None:
        service = PredictionService()
        capabilities = service.list_models()
        assert [(c.model_id, c.version) for c in capabilities] == [
            ("fspl", "0.1.0"),
            ("log_distance", "0.1.0"),
        ]
        assert service.get_model_capabilities("fspl").model_id == "fspl"
        assert service.get_model_capabilities("log_distance").model_id == "log_distance"
        assert service.registry.list_model_ids() == ("fspl", "log_distance")

    def test_fspl_end_to_end_5w_146_52_mhz_5km_example(self) -> None:
        service = PredictionService()
        tx, rx = _five_km_tx_rx(power_dbm=watts_to_dbm(5.0))
        request = PredictionRequest(
            model_id="fspl",
            transmitter=tx,
            receiver=rx,
            frequency_mhz=146.52,
            additional_losses_db=0.0,
        )
        response = service.predict(request)

        assert response.schema_version == "0.1"
        assert response.provenance == "analytical_modeled"
        assert response.empirical_validation_status == "unvalidated_analytical_baseline"
        assert response.model.model_id == "fspl"
        assert response.model.version == "0.1.0"
        assert abs(response.distance_km - 5.0) < 0.002
        assert abs(response.path_loss_db - 89.74) <= 0.05
        assert abs(response.received_power_dbm - (-52.75)) <= 0.05
        assert response.assumptions
        assert response.warnings == ()

        unsupported = {metric.name: metric.supported for metric in response.unsupported_metrics}
        assert unsupported["terrain_clearance_m"] is False
        assert unsupported["hf_skywave_reachability"] is False
        assert unsupported["coverage_probability"] is False
        assert unsupported["angle_of_arrival_deg"] is False
        assert unsupported["empirical_confidence_interval_db"] is False

    def test_log_distance_end_to_end_deterministic_and_seeded_shadowing(self) -> None:
        service = PredictionService()
        tx, rx = _five_km_tx_rx(power_dbm=30.0)

        deterministic_request = PredictionRequest(
            model_id="log_distance",
            transmitter=tx,
            receiver=rx,
            frequency_mhz=915.0,
            additional_losses_db=2.0,
            model_parameters={
                "reference_distance_m": 100.0,
                "reference_loss_db": 60.0,
                "path_loss_exponent": 3.0,
            },
        )
        mean_response = service.predict(deterministic_request)
        expected_pl = 60.0 + 30.0 * math.log10(mean_response.distance_m / 100.0)
        assert math.isclose(mean_response.path_loss_db, expected_pl, abs_tol=1e-9)
        assert math.isclose(
            mean_response.received_power_dbm,
            30.0 - expected_pl - 2.0,
            abs_tol=1e-9,
        )
        assert mean_response.parameters_used["shadowing_sample_db"] == 0.0
        assert mean_response.warnings == ()

        seeded_request = PredictionRequest(
            model_id="log_distance",
            transmitter=tx,
            receiver=rx,
            frequency_mhz=915.0,
            additional_losses_db=2.0,
            model_parameters={
                "reference_distance_m": 100.0,
                "reference_loss_db": 60.0,
                "path_loss_exponent": 3.0,
                "shadowing_std_db": 4.0,
                "random_seed": 7,
            },
        )
        seeded_first = service.predict(seeded_request)
        seeded_second = service.predict(seeded_request)
        assert seeded_first == seeded_second
        assert seeded_first.path_loss_db != mean_response.path_loss_db
        assert any("shadowing" in warning.lower() for warning in seeded_first.warnings)

    def test_rejects_unknown_model_and_applicability_and_contract_violations(self) -> None:
        service = PredictionService(create_default_registry())
        tx, rx = _five_km_tx_rx(power_dbm=30.0)

        with pytest.raises(UnknownModelError) as unknown_err:
            service.predict(
                PredictionRequest(
                    model_id="itu_p1812",
                    transmitter=tx,
                    receiver=rx,
                    frequency_mhz=146.52,
                )
            )
        assert unknown_err.value.code == "unknown_model"

        # Reference distance 10 km > ~5 km separation triggers ModelApplicabilityError.
        with pytest.raises(ModelApplicabilityError) as app_err:
            service.predict(
                PredictionRequest(
                    model_id="log_distance",
                    transmitter=tx,
                    receiver=rx,
                    frequency_mhz=146.52,
                    model_parameters={
                        "reference_distance_m": 10_000.0,
                        "reference_loss_db": 90.0,
                        "path_loss_exponent": 2.5,
                    },
                )
            )
        assert app_err.value.code == "model_not_applicable"

        # Service enforces post-prediction contract check against custom models.
        custom_service = PredictionService(ModelRegistry([_BrokenContractModel()]))
        with pytest.raises(ModelContractError) as contract_err:
            custom_service.predict(
                PredictionRequest(
                    model_id="broken_stub",
                    transmitter=tx,
                    receiver=rx,
                    frequency_mhz=146.52,
                )
            )
        assert contract_err.value.code == "model_contract_violation"
