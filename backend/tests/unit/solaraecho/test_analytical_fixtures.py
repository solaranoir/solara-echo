"""Verification tests for the independent SolaraEcho analytical fixture suite (SE-MVP-S11)."""

from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from app.solaraecho import (
    PredictionRequest,
    PredictionService,
    SolaraEchoError,
    watts_to_dbm,
)
from app.solaraecho.evaluation.fixtures import load_analytical_fixtures

SUITE = load_analytical_fixtures()


class TestAnalyticalFixtureSuiteMetadata:
    def test_suite_is_explicitly_labeled_synthetic_and_unvalidated(self) -> None:
        assert SUITE.schema_version == "0.1"
        assert SUITE.dataset_kind == "synthetic_analytical"
        assert SUITE.empirical_accuracy_claimed is False
        assert SUITE.provenance_summary
        assert len(SUITE.power_conversion_fixtures) >= 5
        assert len(SUITE.prediction_fixtures) >= 12
        assert len(SUITE.boundary_cases) >= 9

        # Unique fixture IDs across every category.
        all_ids = (
            [item.fixture_id for item in SUITE.power_conversion_fixtures]
            + [item.fixture_id for item in SUITE.prediction_fixtures]
            + [item.fixture_id for item in SUITE.boundary_cases]
        )
        assert len(all_ids) == len(set(all_ids))


class TestPowerConversionFixtures:
    @pytest.mark.parametrize(
        "fixture",
        SUITE.power_conversion_fixtures,
        ids=lambda item: item.fixture_id,
    )
    def test_watts_to_dbm_matches_independent_fixture(
        self,
        fixture: object,
    ) -> None:
        from app.solaraecho.evaluation.fixtures import PowerConversionFixture

        assert isinstance(fixture, PowerConversionFixture)
        actual_dbm = watts_to_dbm(fixture.power_watts)
        assert abs(actual_dbm - fixture.expected_dbm) <= fixture.tolerance_db


class TestAnalyticalPredictionFixtures:
    @pytest.mark.parametrize(
        "fixture",
        SUITE.prediction_fixtures,
        ids=lambda item: item.fixture_id,
    )
    def test_prediction_service_reproduces_independent_fixture_within_tolerance(
        self,
        fixture: object,
    ) -> None:
        from app.solaraecho.evaluation.fixtures import AnalyticalFixtureCase

        assert isinstance(fixture, AnalyticalFixtureCase)
        service = PredictionService()
        response = service.predict(fixture.request)

        assert (
            abs(response.distance_m - fixture.expected_distance_m) <= fixture.distance_tolerance_m
        )
        assert (
            abs(response.path_loss_db - fixture.expected_path_loss_db)
            <= fixture.path_loss_tolerance_db
        )
        assert (
            abs(response.received_power_dbm - fixture.expected_received_power_dbm)
            <= fixture.received_power_tolerance_db
        )
        assert response.provenance == "analytical_modeled"
        assert response.empirical_validation_status == "unvalidated_analytical_baseline"

    def test_scaling_invariants_across_paired_fixtures(self) -> None:
        by_id = {item.fixture_id: item for item in SUITE.prediction_fixtures}
        service = PredictionService()

        vhf = service.predict(by_id["fspl_vhf_5km_5w"].request)
        double_freq = service.predict(by_id["fspl_doubling_frequency_293mhz"].request)
        double_dist = service.predict(by_id["fspl_doubling_distance_10km"].request)
        expected_double_db = 20.0 * math.log10(2.0)

        assert abs((double_freq.path_loss_db - vhf.path_loss_db) - expected_double_db) < 1e-6
        assert abs((double_dist.path_loss_db - vhf.path_loss_db) - expected_double_db) < 1e-3

        at_d0 = service.predict(by_id["log_distance_at_reference_d0"].request)
        one_decade = service.predict(by_id["log_distance_one_decade_n3"].request)
        assert abs((one_decade.path_loss_db - at_d0.path_loss_db) - 30.0) < 1e-6


class TestBoundaryCaseFixtures:
    @pytest.mark.parametrize(
        "fixture",
        SUITE.boundary_cases,
        ids=lambda item: item.fixture_id,
    )
    def test_boundary_case_fails_at_expected_stage_and_error_code(
        self,
        fixture: object,
    ) -> None:
        from app.solaraecho.evaluation.fixtures import BoundaryCaseFixture

        assert isinstance(fixture, BoundaryCaseFixture)
        service = PredictionService()

        if fixture.expected_stage == "schema":
            with pytest.raises(ValidationError):
                PredictionRequest.model_validate(fixture.payload)
        else:
            request = PredictionRequest.model_validate(fixture.payload)
            with pytest.raises(SolaraEchoError) as exc_info:
                service.predict(request)
            assert exc_info.value.code == fixture.expected_error_code
