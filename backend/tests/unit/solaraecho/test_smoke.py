"""Unit test ensuring the v0.1 release smoke script executes cleanly (SE-MVP-S18)."""

from __future__ import annotations

from scripts.smoke_test import run_smoke_checks


def test_release_smoke_checks_pass() -> None:
    summary = run_smoke_checks()
    assert summary["status"] == "passed"
    assert summary["models_discovered"] == ["fspl", "log_distance"]
    assert summary["evaluation_samples"] >= 12
    assert summary["empirical_accuracy_claimed"] is False
