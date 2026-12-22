"""Unit tests for shared terrestrial applicability checks (SE-P2-S03)."""

from __future__ import annotations

import math

import pytest

from app.solaraecho import (
    WGS84_MEAN_RADIUS_M,
    DeterministicFixtureTerrainProvider,
    FreeSpacePathLossModel,
    GeographicCoordinates,
    LogDistancePathLossModel,
    ModelValidationError,
    PredictionRequest,
    PredictionService,
    PropagationPathInput,
    ReceiverInput,
    TerrainProfileConfig,
    TerrainProviderRegistry,
    TransmitterInput,
    evaluate_terrestrial_applicability,
    radio_horizon_distance_m,
)

TX_COORDS = GeographicCoordinates(latitude=45.5231, longitude=-122.6765)
RX_40KM = GeographicCoordinates(latitude=45.8830, longitude=-122.6765)
RX_10KM = GeographicCoordinates(latitude=45.613084, longitude=-122.6765)


class TestRadioHorizonFormula:
    def test_standard_k_four_thirds_matches_closed_form(self) -> None:
        # d_horizon = sqrt(2 * 4/3 * R_earth * 25) + sqrt(2 * 4/3 * R_earth * 16)
        k = 4.0 / 3.0
        expected = math.sqrt(2.0 * k * WGS84_MEAN_RADIUS_M * 25.0) + math.sqrt(
            2.0 * k * WGS84_MEAN_RADIUS_M * 16.0
        )
        actual = radio_horizon_distance_m(tx_height_m=25.0, rx_height_m=16.0)
        assert math.isclose(actual, expected, rel_tol=1e-12)
        # Rule of thumb: 4.12 * (5 + 4) ≈ 37.08 km
        assert abs(actual / 1000.0 - 37.08) < 0.1

    @pytest.mark.parametrize("bad_k", [0.0, -1.0, 11.0, math.nan, True])
    def test_rejects_invalid_k_factor(self, bad_k: object) -> None:
        with pytest.raises(ModelValidationError):
            radio_horizon_distance_m(
                tx_height_m=10.0,
                rx_height_m=10.0,
                effective_earth_radius_factor=bad_k,  # type: ignore[arg-type]
            )


class TestExpandedTerrestrialApplicabilityChecks:
    def test_beyond_radio_horizon_warning_emitted_for_fspl_and_log_distance(self) -> None:
        # 40 km path with 10 m + 10 m antennas has k=4/3 horizon ≈ 26.07 km < 40 km
        service = PredictionService()
        fspl_resp = service.predict(
            PredictionRequest(
                model_id="fspl",
                transmitter=TransmitterInput(
                    coordinates=TX_COORDS, power_dbm=37.0, antenna_height_m=10.0
                ),
                receiver=ReceiverInput(coordinates=RX_40KM, antenna_height_m=10.0),
                frequency_mhz=146.52,
            )
        )
        assert any("radio horizon" in w.lower() for w in fspl_resp.warnings)

        log_resp = service.predict(
            PredictionRequest(
                model_id="log_distance",
                transmitter=TransmitterInput(
                    coordinates=TX_COORDS, power_dbm=37.0, antenna_height_m=10.0
                ),
                receiver=ReceiverInput(coordinates=RX_40KM, antenna_height_m=10.0),
                frequency_mhz=146.52,
                model_parameters={
                    "reference_distance_m": 100.0,
                    "reference_loss_db": 60.0,
                    "path_loss_exponent": 2.5,
                },
            )
        )
        assert any("radio horizon" in w.lower() for w in log_resp.warnings)

    def test_within_radio_horizon_emits_no_horizon_warning(self) -> None:
        # 10 km path with 30 m + 30 m antennas has horizon ≈ 45.1 km > 10 km
        service = PredictionService()
        resp = service.predict(
            PredictionRequest(
                model_id="fspl",
                transmitter=TransmitterInput(
                    coordinates=TX_COORDS, power_dbm=37.0, antenna_height_m=30.0
                ),
                receiver=ReceiverInput(coordinates=RX_10KM, antenna_height_m=30.0),
                frequency_mhz=146.52,
            )
        )
        assert not any("radio horizon" in w.lower() for w in resp.warnings)

    def test_los_obstruction_and_partial_fresnel_warnings_across_models(self) -> None:
        ridge_provider = DeterministicFixtureTerrainProvider(
            provider_id="fixture_ridge",
            base_elevation_m=100.0,
            obstacle_fraction=0.5,
            obstacle_height_m=60.0,
        )
        flat_provider = DeterministicFixtureTerrainProvider(
            provider_id="fixture_flat",
            base_elevation_m=0.0,
        )
        service = PredictionService(
            terrain_registry=TerrainProviderRegistry((ridge_provider, flat_provider))
        )

        # Obstructed LOS over knife-edge ridge
        los_blocked = service.predict(
            PredictionRequest(
                model_id="log_distance",
                transmitter=TransmitterInput(
                    coordinates=TX_COORDS, power_dbm=30.0, antenna_height_m=20.0
                ),
                receiver=ReceiverInput(coordinates=RX_10KM, antenna_height_m=20.0),
                frequency_mhz=915.0,
                model_parameters={
                    "reference_distance_m": 100.0,
                    "reference_loss_db": 60.0,
                    "path_loss_exponent": 3.0,
                },
                terrain=TerrainProfileConfig(provider_id="fixture_ridge", sample_count=21),
            )
        )
        assert los_blocked.fresnel_clearance is not None
        assert los_blocked.fresnel_clearance.line_of_sight_obstructed is True
        assert any("line-of-sight obstruction" in w.lower() for w in los_blocked.warnings)

        # Partial Fresnel obstruction on flat Earth (30 m masts at 146.52 MHz over 10 km)
        partial = service.predict(
            PredictionRequest(
                model_id="fspl",
                transmitter=TransmitterInput(
                    coordinates=TX_COORDS, power_dbm=37.0, antenna_height_m=30.0
                ),
                receiver=ReceiverInput(coordinates=RX_10KM, antenna_height_m=30.0),
                frequency_mhz=146.52,
                terrain=TerrainProfileConfig(provider_id="fixture_flat", sample_count=21),
            )
        )
        assert partial.fresnel_clearance is not None
        assert partial.fresnel_clearance.clearance_status == "partial_fresnel_obstruction"
        assert any("partial first fresnel-zone obstruction" in w.lower() for w in partial.warnings)

    def test_frequency_band_and_near_field_checks_apply_to_both_models(self) -> None:
        hf_near = PropagationPathInput(
            transmitter=TransmitterInput(coordinates=TX_COORDS, power_dbm=30.0),
            receiver=ReceiverInput(coordinates=RX_10KM),
            distance_m=50.0,
            frequency_hz=7_100_000.0,  # 7.1 MHz -> lambda ≈ 42.2 m, 10*lambda ≈ 422 m > 50 m
            model_parameters={
                "reference_distance_m": 10.0,
                "reference_loss_db": 40.0,
                "path_loss_exponent": 2.0,
            },
        )
        log_warnings = LogDistancePathLossModel().check_applicability(hf_near)
        assert any("near-field" in w.lower() for w in log_warnings)
        assert any("skywave" in w.lower() for w in log_warnings)

        sub_thz = PropagationPathInput(
            transmitter=TransmitterInput(coordinates=TX_COORDS, power_dbm=10.0),
            receiver=ReceiverInput(coordinates=RX_10KM),
            distance_m=1_000.0,
            frequency_hz=120_000_000_000.0,  # 120 GHz
        )
        fspl_warnings = FreeSpacePathLossModel().check_applicability(sub_thz)
        assert any("100 ghz" in w.lower() for w in fspl_warnings)
        assert fspl_warnings == evaluate_terrestrial_applicability(sub_thz, model_id="fspl")
