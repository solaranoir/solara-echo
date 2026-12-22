"""Contract tests for antenna heights, terrain profiles, and Fresnel clearance (SE-P2-S01)."""

from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from app.solaraecho.schemas import (
    DEFAULT_EARTH_RADIUS_K_FACTOR,
    DEFAULT_UNSUPPORTED_METRICS,
    MAX_ANTENNA_HEIGHT_M,
    MAX_TERRAIN_ELEVATION_M,
    MIN_TERRAIN_ELEVATION_M,
    FresnelClearance,
    GeographicCoordinates,
    LinkBudgetSummary,
    ModelReference,
    PredictionRequest,
    PredictionResponse,
    PropagationPathInput,
    ReceiverInput,
    TerrainElevationSample,
    TerrainProfile,
    TerrainProfileConfig,
    TerrainSourceProvenance,
    TransmitterInput,
    UnitSemantics,
    unsupported_metrics_without,
)

TX_COORDS = GeographicCoordinates(latitude=45.5231, longitude=-122.6765)
RX_COORDS = GeographicCoordinates(latitude=45.5681, longitude=-122.6765)


def _provenance() -> TerrainSourceProvenance:
    return TerrainSourceProvenance(
        source_id="inline_test",
        source_kind="inline_profile",
        vertical_datum="EGM96_MSL",
        resolution_m=30.0,
        license="CC0-1.0",
        notes=("Unit test elevation fixture.",),
    )


def _flat_profile(distance_m: float = 5_000.0, elevation_m: float = 100.0) -> TerrainProfile:
    return TerrainProfile(
        samples=(
            TerrainElevationSample(distance_m=0.0, elevation_m=elevation_m, coordinates=TX_COORDS),
            TerrainElevationSample(distance_m=distance_m / 2.0, elevation_m=elevation_m),
            TerrainElevationSample(
                distance_m=distance_m, elevation_m=elevation_m, coordinates=RX_COORDS
            ),
        ),
        provenance=_provenance(),
    )


def _clear_fresnel() -> FresnelClearance:
    return FresnelClearance(
        effective_earth_radius_factor=DEFAULT_EARTH_RADIUS_K_FACTOR,
        tx_antenna_height_m=30.0,
        rx_antenna_height_m=30.0,
        tx_ground_elevation_m=100.0,
        rx_ground_elevation_m=100.0,
        min_clearance_m=29.632,
        min_fresnel_ratio=0.585,
        worst_sample_distance_m=2_500.0,
        first_fresnel_radius_at_worst_m=50.57,
        line_of_sight_obstructed=False,
        fresnel_zone_obstructed=True,
        clearance_status="partial_fresnel_obstruction",
        sample_count=3,
        provenance=_provenance(),
    )


class TestAntennaHeightBackwardCompatibility:
    def test_v01_payload_without_heights_or_terrain_remains_valid(self) -> None:
        req = PredictionRequest(
            model_id="fspl",
            transmitter=TransmitterInput(coordinates=TX_COORDS, power_dbm=37.0),
            receiver=ReceiverInput(coordinates=RX_COORDS),
            frequency_mhz=146.52,
        )
        assert req.schema_version == "0.1"
        assert req.transmitter.antenna_height_m is None
        assert req.receiver.antenna_height_m is None
        assert req.terrain is None

    def test_accepts_valid_antenna_heights_including_zero_and_upper_bound(self) -> None:
        tx = TransmitterInput(coordinates=TX_COORDS, power_dbm=30.0, antenna_height_m=0.0)
        rx = ReceiverInput(coordinates=RX_COORDS, antenna_height_m=MAX_ANTENNA_HEIGHT_M)
        assert tx.antenna_height_m == 0.0
        assert rx.antenna_height_m == MAX_ANTENNA_HEIGHT_M

    @pytest.mark.parametrize(
        "bad_height",
        [-0.01, MAX_ANTENNA_HEIGHT_M + 1.0, math.nan, math.inf, -math.inf, True, False],
    )
    def test_rejects_invalid_antenna_heights(self, bad_height: object) -> None:
        with pytest.raises(ValidationError):
            TransmitterInput(
                coordinates=TX_COORDS,
                power_dbm=30.0,
                antenna_height_m=bad_height,
            )
        with pytest.raises(ValidationError):
            ReceiverInput(
                coordinates=RX_COORDS,
                antenna_height_m=bad_height,
            )


class TestTerrainProfileAndConfigSchemas:
    def test_valid_inline_profile_and_config(self) -> None:
        profile = _flat_profile()
        assert profile.total_distance_m == 5_000.0
        assert math.isclose(profile.effective_earth_radius_factor, 4.0 / 3.0)

        cfg = TerrainProfileConfig(profile=profile)
        assert cfg.provider_id is None
        assert cfg.sample_count == 65

        req = PredictionRequest(
            model_id="fspl",
            transmitter=TransmitterInput(
                coordinates=TX_COORDS, power_dbm=37.0, antenna_height_m=20.0
            ),
            receiver=ReceiverInput(coordinates=RX_COORDS, antenna_height_m=15.0),
            frequency_mhz=146.52,
            terrain=cfg,
        )
        path_input = PropagationPathInput.from_request(
            req,
            distance_m=5_000.0,
            terrain_profile=profile,
        )
        assert path_input.terrain_profile == profile
        assert path_input.fresnel_clearance is None

    def test_provider_config_accepts_valid_slug_and_sample_count(self) -> None:
        cfg = TerrainProfileConfig(
            provider_id="fixture_flat_earth",
            sample_count=33,
            effective_earth_radius_factor=1.5,
        )
        assert cfg.provider_id == "fixture_flat_earth"
        assert cfg.sample_count == 33
        assert cfg.effective_earth_radius_factor == 1.5

    def test_rejects_empty_or_both_profile_and_provider(self) -> None:
        with pytest.raises(ValidationError, match="either terrain.profile or provider_id"):
            TerrainProfileConfig()
        with pytest.raises(ValidationError, match="not both"):
            TerrainProfileConfig(profile=_flat_profile(), provider_id="fixture_flat_earth")

    @pytest.mark.parametrize("bad_count", [1, 2050, True, False])
    def test_rejects_invalid_sample_count(self, bad_count: object) -> None:
        with pytest.raises(ValidationError):
            TerrainProfileConfig(
                provider_id="fixture_flat_earth",
                sample_count=bad_count,
            )

    def test_rejects_invalid_provider_slug(self) -> None:
        with pytest.raises(ValidationError, match="provider_id"):
            TerrainProfileConfig(provider_id="Invalid Provider!")

    def test_rejects_profile_with_fewer_than_two_samples(self) -> None:
        with pytest.raises(ValidationError, match="at least 2"):
            TerrainProfile(
                samples=(TerrainElevationSample(distance_m=0.0, elevation_m=10.0),),
                provenance=_provenance(),
            )

    def test_rejects_profile_not_starting_at_zero(self) -> None:
        with pytest.raises(ValidationError, match="distance_m == 0.0"):
            TerrainProfile(
                samples=(
                    TerrainElevationSample(distance_m=10.0, elevation_m=10.0),
                    TerrainElevationSample(distance_m=100.0, elevation_m=10.0),
                ),
                provenance=_provenance(),
            )

    def test_rejects_non_increasing_sample_distances(self) -> None:
        with pytest.raises(ValidationError, match="strictly increasing"):
            TerrainProfile(
                samples=(
                    TerrainElevationSample(distance_m=0.0, elevation_m=10.0),
                    TerrainElevationSample(distance_m=500.0, elevation_m=20.0),
                    TerrainElevationSample(distance_m=500.0, elevation_m=30.0),
                ),
                provenance=_provenance(),
            )

    @pytest.mark.parametrize(
        "bad_elev",
        [MIN_TERRAIN_ELEVATION_M - 1.0, MAX_TERRAIN_ELEVATION_M + 1.0, math.nan, math.inf, True],
    )
    def test_rejects_out_of_bounds_or_nonfinite_elevations(self, bad_elev: object) -> None:
        with pytest.raises(ValidationError):
            TerrainElevationSample(
                distance_m=0.0,
                elevation_m=bad_elev,
            )

    def test_rejects_blank_provenance_fields(self) -> None:
        with pytest.raises(ValidationError):
            TerrainSourceProvenance(source_id="   ", source_kind="inline_profile")
        with pytest.raises(ValidationError):
            TerrainSourceProvenance(
                source_id="ok", source_kind="inline_profile", vertical_datum="   "
            )


class TestFresnelClearanceAndOptionalMetricActivation:
    def test_fresnel_clearance_rejects_inconsistent_status_flags(self) -> None:
        valid = _clear_fresnel()
        assert valid.clearance_status == "partial_fresnel_obstruction"

        with pytest.raises(ValidationError, match="line_of_sight_obstructed"):
            FresnelClearance(
                **{
                    **valid.model_dump(),
                    "min_clearance_m": -5.0,
                    "min_fresnel_ratio": -0.1,
                    "line_of_sight_obstructed": False,
                }
            )

        with pytest.raises(ValidationError, match="clearance_status"):
            FresnelClearance(**{**valid.model_dump(), "clearance_status": "clear"})

    def test_prediction_response_enforces_terrain_optional_metric_activation(self) -> None:
        fresnel = _clear_fresnel()
        link_budget = LinkBudgetSummary(
            tx_power_dbm=37.0,
            tx_antenna_gain_dbi=0.0,
            rx_antenna_gain_dbi=0.0,
            path_loss_db=89.74,
            additional_losses_db=0.0,
            received_power_dbm=37.0 - 89.74,
        )
        base_kwargs = {
            "model": ModelReference(model_id="fspl", version="0.1.0", display_name="FSPL"),
            "transmitter": TransmitterInput(
                coordinates=TX_COORDS, power_dbm=37.0, antenna_height_m=30.0
            ),
            "receiver": ReceiverInput(coordinates=RX_COORDS, antenna_height_m=30.0),
            "frequency_mhz": 146.52,
            "frequency_hz": 146_520_000.0,
            "distance_km": 5.0,
            "distance_m": 5_000.0,
            "path_loss_db": 89.74,
            "received_power_dbm": 37.0 - 89.74,
            "link_budget": link_budget,
            "assumptions": ("Ideal free space.",),
        }

        # Valid when terrain is active and terrain_clearance_m is omitted from unsupported_metrics
        active = PredictionResponse(
            **base_kwargs,
            terrain_clearance_m=fresnel.min_clearance_m,
            fresnel_clearance=fresnel,
            unsupported_metrics=unsupported_metrics_without(
                DEFAULT_UNSUPPORTED_METRICS,
                supported_names=frozenset({"terrain_clearance_m"}),
            ),
        )
        assert active.terrain_clearance_m == fresnel.min_clearance_m
        assert "terrain_clearance_m" not in {m.name for m in active.unsupported_metrics}
        assert active.units == UnitSemantics()
        assert active.units.antenna_height_m == "m"
        assert active.units.elevation_m == "m"
        assert active.units.terrain_clearance_m == "m"

        # Rejects leaving terrain_clearance_m in unsupported_metrics while fresnel_clearance is set
        with pytest.raises(ValidationError, match="removed from unsupported_metrics"):
            PredictionResponse(
                **base_kwargs,
                terrain_clearance_m=fresnel.min_clearance_m,
                fresnel_clearance=fresnel,
                unsupported_metrics=DEFAULT_UNSUPPORTED_METRICS,
            )

        # Rejects setting terrain_clearance_m without fresnel_clearance
        with pytest.raises(ValidationError, match="must be null unless fresnel_clearance"):
            PredictionResponse(**base_kwargs, terrain_clearance_m=10.0)

        # Rejects mismatched terrain_clearance_m vs fresnel_clearance.min_clearance_m
        with pytest.raises(ValidationError, match="must match fresnel_clearance.min_clearance_m"):
            PredictionResponse(
                **base_kwargs,
                terrain_clearance_m=99.0,
                fresnel_clearance=fresnel,
                unsupported_metrics=unsupported_metrics_without(
                    DEFAULT_UNSUPPORTED_METRICS,
                    supported_names=frozenset({"terrain_clearance_m"}),
                ),
            )
