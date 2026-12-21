"""Unit tests for SolaraEcho evaluation metrics and harness (SE-MVP-S12)."""

from __future__ import annotations

import math

import pytest

from app.solaraecho import (
    GeographicCoordinates,
    ModelValidationError,
    PredictionRequest,
    PredictionService,
    ReceiverInput,
    TransmitterInput,
)
from app.solaraecho.evaluation import (
    UNGROUPED_LABEL,
    EvaluationSample,
    compute_error_metrics,
    evaluate_analytical_fixtures,
    evaluate_dataset,
    samples_from_analytical_fixtures,
    split_by_geographic_group,
)


def _make_request(*, model_id: str = "fspl", lat_offset: float = 0.045) -> PredictionRequest:
    return PredictionRequest(
        model_id=model_id,
        transmitter=TransmitterInput(
            coordinates=GeographicCoordinates(latitude=36.1, longitude=-115.2),
            power_dbm=36.98970004336019,
        ),
        receiver=ReceiverInput(
            coordinates=GeographicCoordinates(latitude=36.1 + lat_offset, longitude=-115.2),
        ),
        frequency_mhz=146.52,
    )


class TestComputeErrorMetrics:
    def test_hand_calculated_zero_bias_residuals(self) -> None:
        # Residuals: [+2, -4, +2, 0] -> bias = 0.0, MAE = (2+4+2+0)/4 = 2.0,
        # RMSE = sqrt((4+16+4+0)/4) = sqrt(6) ≈ 2.44948974278, max_abs = 4.0.
        summary = compute_error_metrics([2.0, -4.0, 2.0, 0.0])
        assert summary.is_empty is False
        assert summary.sample_count == 4
        assert summary.skipped_count == 0
        assert summary.signed_bias_db is not None
        assert summary.mae_db is not None
        assert summary.rmse_db is not None
        assert summary.max_abs_error_db is not None
        assert math.isclose(summary.signed_bias_db, 0.0, abs_tol=1e-12)
        assert math.isclose(summary.mae_db, 2.0, abs_tol=1e-12)
        assert math.isclose(summary.rmse_db, math.sqrt(6.0), abs_tol=1e-12)
        assert math.isclose(summary.max_abs_error_db, 4.0, abs_tol=1e-12)

    def test_hand_calculated_positive_and_negative_bias_residuals(self) -> None:
        # [+1, +3, +5] -> bias = +3.0, MAE = 3.0, RMSE = sqrt((1+9+25)/3) = sqrt(35/3).
        pos = compute_error_metrics([1.0, 3.0, 5.0])
        assert pos.signed_bias_db is not None and math.isclose(pos.signed_bias_db, 3.0)
        assert pos.mae_db is not None and math.isclose(pos.mae_db, 3.0)
        assert pos.rmse_db is not None and math.isclose(pos.rmse_db, math.sqrt(35.0 / 3.0))

        # [-2.5, -1.5] -> bias = -2.0, MAE = 2.0, RMSE = sqrt((6.25+2.25)/2) = sqrt(4.25).
        neg = compute_error_metrics([-2.5, -1.5])
        assert neg.signed_bias_db is not None and math.isclose(neg.signed_bias_db, -2.0)
        assert neg.mae_db is not None and math.isclose(neg.mae_db, 2.0)
        assert neg.rmse_db is not None and math.isclose(neg.rmse_db, math.sqrt(4.25))

    def test_empty_residuals_return_explicit_empty_summary(self) -> None:
        empty = compute_error_metrics([], skipped_count=3)
        assert empty.is_empty is True
        assert empty.sample_count == 0
        assert empty.skipped_count == 3
        assert empty.mae_db is None
        assert empty.rmse_db is None
        assert empty.signed_bias_db is None
        assert empty.max_abs_error_db is None

    @pytest.mark.parametrize("bad_residual", [math.nan, math.inf, -math.inf, True])
    def test_rejects_nonfinite_or_boolean_residuals(self, bad_residual: object) -> None:
        with pytest.raises(ModelValidationError):
            compute_error_metrics([1.0, bad_residual])  # type: ignore[list-item]

    def test_rejects_negative_or_boolean_skipped_count(self) -> None:
        with pytest.raises(ModelValidationError):
            compute_error_metrics([], skipped_count=-1)
        with pytest.raises(ModelValidationError):
            compute_error_metrics([], skipped_count=True)


class TestEvaluationHarness:
    def test_evaluates_analytical_fixture_suite_with_synthetic_labeling(self) -> None:
        report = evaluate_analytical_fixtures()
        assert report.schema_version == "0.1"
        assert report.dataset_kind == "synthetic_analytical"
        assert report.empirical_accuracy_claimed is False
        assert "synthetic" in report.disclaimer.lower()
        assert report.total_samples >= 12
        assert report.evaluated_samples == report.total_samples
        assert report.missing_reference_samples == 0
        assert report.failed_samples == 0

        pl = report.overall_path_loss_metrics
        rx = report.overall_received_power_metrics
        assert pl.is_empty is False
        assert pl.mae_db is not None and pl.mae_db < 1e-4
        assert pl.rmse_db is not None and pl.rmse_db < 1e-4
        assert pl.signed_bias_db is not None and abs(pl.signed_bias_db) < 1e-4
        assert rx.mae_db is not None and rx.mae_db < 1e-4

        assert list(report.metrics_by_model) == ["fspl", "log_distance"]
        assert list(report.metrics_by_geographic_group) == [
            "antimeridian_pacific",
            "equator_east",
            "equator_prime",
            "us_west_nv",
        ]

    def test_spatial_holdout_split_and_group_filtering(self) -> None:
        samples = samples_from_analytical_fixtures()
        in_region, holdout = split_by_geographic_group(
            samples,
            holdout_groups={"us_west_nv", "antimeridian_pacific"},
        )
        in_region_groups = {sample.geographic_group for sample in in_region}
        holdout_groups = {sample.geographic_group for sample in holdout}
        assert in_region_groups.isdisjoint(holdout_groups)
        assert holdout_groups == {"us_west_nv", "antimeridian_pacific"}
        assert len(in_region) + len(holdout) == len(samples)

        holdout_report = evaluate_analytical_fixtures(include_groups={"us_west_nv"})
        assert list(holdout_report.metrics_by_geographic_group) == ["us_west_nv"]
        assert holdout_report.evaluated_samples == 5

        excluded_report = evaluate_analytical_fixtures(exclude_groups={"us_west_nv"})
        assert "us_west_nv" not in excluded_report.metrics_by_geographic_group
        assert excluded_report.evaluated_samples == len(samples) - 5

    def test_handles_empty_dataset_missing_references_and_prediction_errors(self) -> None:
        service = PredictionService()

        # Empty dataset.
        empty_report = evaluate_dataset(service, [], dataset_name="empty-check")
        assert empty_report.dataset_kind == "empty"
        assert empty_report.total_samples == 0
        assert empty_report.overall_path_loss_metrics.is_empty is True
        assert empty_report.overall_received_power_metrics.is_empty is True

        # Mixed valid, partial-reference, missing-reference, and error samples.
        valid_req = _make_request()
        predicted_pl = service.predict(valid_req).path_loss_db
        samples = [
            EvaluationSample(
                sample_id="known_plus_2db_residual",
                request=valid_req,
                reference_path_loss_db=predicted_pl - 2.0,
                reference_received_power_dbm=None,
                geographic_group=None,
            ),
            EvaluationSample(
                sample_id="missing_all_refs",
                request=valid_req,
                reference_path_loss_db=None,
                reference_received_power_dbm=None,
                geographic_group="region_a",
            ),
            EvaluationSample(
                sample_id="unknown_model_failure",
                request=_make_request(model_id="unregistered_model"),
                reference_path_loss_db=90.0,
                reference_received_power_dbm=-53.0,
                geographic_group="region_a",
            ),
        ]

        report = evaluate_dataset(service, samples, dataset_name="missing-and-error-check")
        assert report.total_samples == 3
        assert report.evaluated_samples == 1
        assert report.missing_reference_samples == 1
        assert report.failed_samples == 1
        assert report.overall_path_loss_metrics.sample_count == 1
        assert report.overall_path_loss_metrics.skipped_count == 2
        assert report.overall_path_loss_metrics.signed_bias_db is not None
        assert math.isclose(report.overall_path_loss_metrics.signed_bias_db, 2.0, abs_tol=1e-9)
        assert report.overall_received_power_metrics.is_empty is True
        assert report.overall_received_power_metrics.skipped_count == 3

        assert UNGROUPED_LABEL in report.metrics_by_geographic_group
        assert report.metrics_by_geographic_group["region_a"].path_loss_metrics.is_empty is True
        error_record = next(
            rec for rec in report.records if rec.sample_id == "unknown_model_failure"
        )
        assert error_record.status == "prediction_error"
        assert error_record.error_code == "unknown_model"
