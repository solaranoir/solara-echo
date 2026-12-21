"""Unit tests for link-budget calculations and watts-to-dBm conversion (SE-MVP-S07)."""

from __future__ import annotations

import math

import pytest

from app.solaraecho.errors import ModelValidationError
from app.solaraecho.link_budget import (
    calculate_link_budget,
    calculate_received_power_dbm,
    dbm_to_watts,
    watts_to_dbm,
)


class TestPowerConversions:
    @pytest.mark.parametrize(
        ("watts", "expected_dbm"),
        [
            (0.001, 0.0),
            (0.01, 10.0),
            (1.0, 30.0),
            (5.0, 36.98970004336019),
            (10.0, 40.0),
            (100.0, 50.0),
        ],
    )
    def test_watts_to_dbm_and_round_trip(self, watts: float, expected_dbm: float) -> None:
        dbm = watts_to_dbm(watts)
        assert math.isclose(dbm, expected_dbm, abs_tol=1e-9)
        assert math.isclose(dbm_to_watts(dbm), watts, rel_tol=1e-9)

    @pytest.mark.parametrize("bad_watts", [0.0, -0.001, -5.0, math.nan, math.inf, -math.inf, True])
    def test_watts_to_dbm_rejects_non_positive_nonfinite_and_bool(self, bad_watts: object) -> None:
        with pytest.raises(ModelValidationError):
            watts_to_dbm(bad_watts)  # type: ignore[arg-type]

    @pytest.mark.parametrize("bad_dbm", [math.nan, math.inf, -math.inf, False])
    def test_dbm_to_watts_rejects_nonfinite_and_bool(self, bad_dbm: object) -> None:
        with pytest.raises(ModelValidationError):
            dbm_to_watts(bad_dbm)  # type: ignore[arg-type]


class TestLinkBudget:
    def test_5w_zero_gains_losses_and_89_74_db_path_loss(self) -> None:
        # SE-MVP-S07 acceptance criterion: 5 W, 0 gains/losses, 89.74 dB -> ~-52.75 dBm.
        tx_dbm = watts_to_dbm(5.0)
        budget = calculate_link_budget(
            tx_power_dbm=tx_dbm,
            tx_antenna_gain_dbi=0.0,
            rx_antenna_gain_dbi=0.0,
            path_loss_db=89.74,
            additional_losses_db=0.0,
        )
        assert abs(budget.received_power_dbm - (-52.75)) <= 0.01
        assert math.isclose(
            calculate_received_power_dbm(tx_power_dbm=tx_dbm, path_loss_db=89.74),
            budget.received_power_dbm,
            abs_tol=1e-12,
        )

    def test_gain_and_loss_signs_behave_correctly(self) -> None:
        base = calculate_received_power_dbm(
            tx_power_dbm=30.0,
            tx_antenna_gain_dbi=0.0,
            rx_antenna_gain_dbi=0.0,
            path_loss_db=100.0,
            additional_losses_db=0.0,
        )
        assert math.isclose(base, -70.0)

        # Positive antenna gains increase received power.
        with_gains = calculate_received_power_dbm(
            tx_power_dbm=30.0,
            tx_antenna_gain_dbi=6.0,
            rx_antenna_gain_dbi=3.0,
            path_loss_db=100.0,
            additional_losses_db=0.0,
        )
        assert math.isclose(with_gains, base + 9.0)

        # Sub-isotropic (negative) antenna gain decreases received power.
        with_negative_gain = calculate_received_power_dbm(
            tx_power_dbm=30.0,
            tx_antenna_gain_dbi=-2.5,
            rx_antenna_gain_dbi=0.0,
            path_loss_db=100.0,
            additional_losses_db=0.0,
        )
        assert math.isclose(with_negative_gain, base - 2.5)

        # Positive additional losses decrease received power.
        with_losses = calculate_received_power_dbm(
            tx_power_dbm=30.0,
            tx_antenna_gain_dbi=6.0,
            rx_antenna_gain_dbi=3.0,
            path_loss_db=100.0,
            additional_losses_db=4.5,
        )
        assert math.isclose(with_losses, base + 9.0 - 4.5)

    def test_rejects_negative_additional_losses_and_nonfinite_inputs(self) -> None:
        with pytest.raises(ModelValidationError):
            calculate_link_budget(
                tx_power_dbm=30.0,
                path_loss_db=90.0,
                additional_losses_db=-0.5,
            )
        with pytest.raises(ModelValidationError):
            calculate_link_budget(
                tx_power_dbm=math.nan,
                path_loss_db=90.0,
            )
        with pytest.raises(ModelValidationError):
            calculate_link_budget(
                tx_power_dbm=30.0,
                path_loss_db=True,
            )
