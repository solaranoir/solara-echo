"""Explicit RF link-budget calculation and power unit conversions (SE-MVP-S07).

Link-budget sign convention
---------------------------
    Pr_dBm = Pt_dBm + Gt_dBi + Gr_dBi - PL_dB - additional_losses_dB

where:
- ``Pt_dBm``: transmit power in dBm (`watts_to_dbm(W) = 10 * log10(W * 1000)`).
- ``Gt_dBi``, ``Gr_dBi``: transmit and receive antenna gains in dBi (any finite sign).
- ``PL_dB``: propagation path loss in dB.
- ``additional_losses_dB``: non-negative feedline/connector/system losses in dB.
"""

from __future__ import annotations

import math

from app.solaraecho.errors import ModelValidationError
from app.solaraecho.schemas import LinkBudgetSummary


def _require_finite_number(value: object, *, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ModelValidationError(
            f"{name} must be a finite number",
            details={"parameter": name},
        )
    numeric = float(value)
    if not math.isfinite(numeric):
        raise ModelValidationError(
            f"{name} must be finite",
            details={"parameter": name},
        )
    return numeric


def watts_to_dbm(power_watts: float) -> float:
    """Convert strictly positive transmit power in watts to dBm.

    Formula: ``P_dBm = 10 * log10(P_W * 1000) = 30 + 10 * log10(P_W)``.
    """

    watts = _require_finite_number(power_watts, name="power_watts")
    if watts <= 0.0:
        raise ModelValidationError(
            "power_watts must be strictly positive (> 0 W)",
            code="invalid_power_watts",
            details={"power_watts": watts},
        )
    return 10.0 * math.log10(watts * 1_000.0)


def dbm_to_watts(power_dbm: float) -> float:
    """Convert power in dBm to watts (``P_W = 10 ** ((P_dBm - 30) / 10)``)."""

    dbm = _require_finite_number(power_dbm, name="power_dbm")
    try:
        watts = math.pow(10.0, (dbm - 30.0) / 10.0)
    except OverflowError as exc:
        raise ModelValidationError(
            "power_dbm overflows IEEE 754 float range when converted to watts",
            details={"power_dbm": dbm},
        ) from exc
    if not math.isfinite(watts):
        raise ModelValidationError(
            "power_dbm produced a non-finite watt value",
            details={"power_dbm": dbm},
        )
    return watts


def calculate_received_power_dbm(
    *,
    tx_power_dbm: float,
    tx_antenna_gain_dbi: float = 0.0,
    rx_antenna_gain_dbi: float = 0.0,
    path_loss_db: float,
    additional_losses_db: float = 0.0,
) -> float:
    """Calculate theoretical received power in dBm from explicit link-budget terms."""

    budget = calculate_link_budget(
        tx_power_dbm=tx_power_dbm,
        tx_antenna_gain_dbi=tx_antenna_gain_dbi,
        rx_antenna_gain_dbi=rx_antenna_gain_dbi,
        path_loss_db=path_loss_db,
        additional_losses_db=additional_losses_db,
    )
    return budget.received_power_dbm


def calculate_link_budget(
    *,
    tx_power_dbm: float,
    tx_antenna_gain_dbi: float = 0.0,
    rx_antenna_gain_dbi: float = 0.0,
    path_loss_db: float,
    additional_losses_db: float = 0.0,
) -> LinkBudgetSummary:
    """Compute a validated ``LinkBudgetSummary`` in canonical dBm/dBi/dB units."""

    pt_dbm = _require_finite_number(tx_power_dbm, name="tx_power_dbm")
    gt_dbi = _require_finite_number(tx_antenna_gain_dbi, name="tx_antenna_gain_dbi")
    gr_dbi = _require_finite_number(rx_antenna_gain_dbi, name="rx_antenna_gain_dbi")
    pl_db = _require_finite_number(path_loss_db, name="path_loss_db")
    extra_db = _require_finite_number(additional_losses_db, name="additional_losses_db")
    if extra_db < 0.0:
        raise ModelValidationError(
            "additional_losses_db must be non-negative (>= 0 dB)",
            details={"additional_losses_db": extra_db},
        )

    received_dbm = pt_dbm + gt_dbi + gr_dbi - pl_db - extra_db
    return LinkBudgetSummary(
        tx_power_dbm=pt_dbm,
        tx_antenna_gain_dbi=gt_dbi,
        rx_antenna_gain_dbi=gr_dbi,
        path_loss_db=pl_db,
        additional_losses_db=extra_db,
        received_power_dbm=received_dbm,
    )
