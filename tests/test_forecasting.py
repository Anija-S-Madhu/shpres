"""Tests for Module B: Poisson-Gamma forecasting and rolling backtest."""

import math

import pytest

from backend.database.models import NightlyLog
from backend.database.repositories import LocalJSONRepository
from backend.ml.evaluation import rolling_backtest
from backend.ml.forecasting import PoissonGammaForecaster, estimate_beta


def test_conjugate_posterior_update_hand_computed():
    # Prior: alpha0=2.0, rate0=1.0, beta=1.0
    # Obs 1: C=0.0 -> e=1.0, N=3
    # Obs 2: C=ln(2) -> e=2.0, N=6
    # Expected posterior: alpha = 2+3+6 = 11.0, rate = 1+1+2 = 4.0
    # For new night C*=0.0 -> e*=1.0, mean = (11/4)*1 = 2.75
    forecaster = PoissonGammaForecaster(alpha0=2.0, rate0=1.0, beta=1.0, interval_level=0.80)
    logs = [
        NightlyLog("l1", "z1", "2026-12-01", 0.0, None, 3, None, True),
        NightlyLog("l2", "z1", "2026-12-02", math.log(2.0), None, 6, None, True),
    ]
    forecaster.fit(logs)

    alpha_post, rate_post, count = forecaster.get_posterior("z1")
    assert alpha_post == pytest.approx(11.0)
    assert rate_post == pytest.approx(4.0)
    assert count == 2

    pred = forecaster.predict_zone("z1", cold_severity=0.0)
    assert pred["status"] == "trained"
    assert pred["expected_people"] == pytest.approx(2.75)
    assert pred["lower_80"] <= pred["expected_people"] <= pred["upper_80"]


def test_higher_cold_severity_gives_higher_forecast():
    forecaster = PoissonGammaForecaster(alpha0=2.0, rate0=0.2, beta=0.8)
    forecaster.fit([NightlyLog("l1", "z1", "2026-12-01", 0.5, None, 15, None, True)])

    mild = forecaster.predict_zone("z1", cold_severity=0.2)
    severe = forecaster.predict_zone("z1", cold_severity=0.9)
    assert severe["expected_people"] > mild["expected_people"]
    assert severe["upper_80"] >= mild["upper_80"]


def test_no_history_falls_back_to_prior():
    forecaster = PoissonGammaForecaster(alpha0=3.0, rate0=0.5, beta=0.0)
    pred = forecaster.predict_zone("unseen_zone", cold_severity=0.4)

    assert pred["status"] == "no_history"
    assert pred["observation_count"] == 0
    assert pred["expected_people"] == pytest.approx(6.0)
    assert pred["lower_80"] <= pred["expected_people"] <= pred["upper_80"]


def test_update_with_observation_persists_forecast_error(tmp_path):
    repo = LocalJSONRepository(data_dir=tmp_path)
    forecaster = PoissonGammaForecaster(alpha0=2.0, rate0=1.0, beta=0.5, repository=repo)

    result = forecaster.update_with_observation(
        "z1",
        cold_severity=0.4,
        actual_people=5,
        obs_date="2026-12-18",
        is_synthetic=True,
        persist=True,
    )
    assert result["forecast_error"] == pytest.approx(5 - result["predicted_people"])
    saved = repo.list_nightly_logs()
    assert len(saved) == 1
    assert saved[0].forecast_error == pytest.approx(result["forecast_error"])
    assert saved[0].predicted_people == pytest.approx(result["predicted_people"])


def test_estimate_beta_recovers_positive_sensitivity():
    logs = [
        NightlyLog("l1", "z1", "2026-12-01", 0.1, None, 10, None, True),
        NightlyLog("l2", "z1", "2026-12-02", 0.5, None, 16, None, True),
        NightlyLog("l3", "z1", "2026-12-03", 0.9, None, 25, None, True),
    ]
    beta_hat = estimate_beta(logs)
    assert beta_hat > 0.5


def test_rolling_backtest_no_leakage_and_synthetic_metrics():
    repo = LocalJSONRepository()
    logs = repo.list_nightly_logs()
    result = rolling_backtest(logs)

    assert result["is_synthetic"] is True
    assert result["data_label"] == "SYNTHETIC"
    assert result["evaluation_count"] == 8 * 29
    assert 0.5 <= result["interval_coverage"] <= 1.0

    # Verify changing future nights cannot alter earlier predictions (no leakage).
    altered = [
        NightlyLog(
            log.log_id,
            log.zone_id,
            log.date,
            log.cold_severity,
            log.predicted_people,
            999 if log.date >= "2026-12-10" else log.actual_people,
            log.forecast_error,
            log.is_synthetic,
        )
        for log in logs
    ]
    result_altered = rolling_backtest(altered)
    early_orig = [p for p in result["predictions"] if p["date"] < "2026-12-10"]
    early_alt = [p for p in result_altered["predictions"] if p["date"] < "2026-12-10"]
    assert early_orig == early_alt

    print(
        f"\n[SYNTHETIC] Backtest MAE={result['model_mae']:.4f}, "
        f"Baseline MAE={result['naive_baseline_mae']:.4f}, "
        f"80% Coverage={result['interval_coverage'] * 100:.1f}%"
    )
