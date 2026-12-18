"""Rolling one-step-ahead backtest evaluation for the Poisson-Gamma forecaster.

NOTE: When run against ``data/synthetic/nightly_logs.json``, all metrics reflect
SYNTHETIC data only and must never be presented as real-world accuracy.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import Any

import numpy as np

from backend.config import Config
from backend.database.models import NightlyLog
from backend.database.repositories import LocalJSONRepository
from backend.ml.forecasting import PoissonGammaForecaster, estimate_beta


def rolling_backtest(
    logs: Iterable[NightlyLog],
    *,
    alpha0: float | None = None,
    rate0: float | None = None,
    beta: float | None = None,
    fit_beta_online: bool = False,
    interval_level: float | None = None,
    config: Any = None,
) -> dict[str, Any]:
    """Run a strict no-leakage rolling one-step-ahead backtest per zone.

    For each night ``d`` after the first observed night in a zone, the model is
    trained exclusively on observations with ``date < d``. The naive baseline
    predicts the previous observed night's ``actual_people`` count.
    """
    a0 = float(alpha0 if alpha0 is not None else getattr(Config, "FORECAST_ALPHA0"))
    r0 = float(rate0 if rate0 is not None else getattr(Config, "FORECAST_RATE0"))
    default_beta = float(beta if beta is not None else getattr(Config, "FORECAST_BETA"))
    level = float(
        interval_level
        if interval_level is not None
        else getattr(Config, "FORECAST_INTERVAL_LEVEL")
    )
    pct = int(round(level * 100))

    log_list = list(logs)
    by_zone: dict[str, list[NightlyLog]] = defaultdict(list)
    for log in log_list:
        by_zone[log.zone_id].append(log)

    abs_errors: list[float] = []
    baseline_abs_errors: list[float] = []
    covered: list[bool] = []
    predictions: list[dict[str, Any]] = []
    is_synthetic = any(log.is_synthetic for log in log_list)

    for zone_id in sorted(by_zone.keys()):
        zone_logs = sorted(by_zone[zone_id], key=lambda item: item.date)
        for idx in range(1, len(zone_logs)):
            history = zone_logs[:idx]
            target = zone_logs[idx]

            # Strict causal guard: no log at or after target.date may enter history.
            assert all(h.date < target.date for h in history), "Data leakage detected!"

            step_beta = (
                estimate_beta(history, alpha0=a0, rate0=r0, config=config)
                if fit_beta_online and len(history) >= 3
                else default_beta
            )

            forecaster = PoissonGammaForecaster(
                alpha0=a0,
                rate0=r0,
                beta=step_beta,
                interval_level=level,
                config=config,
            )
            forecaster.fit(history)
            pred = forecaster.predict_zone(zone_id, target.cold_severity)

            lower = pred[f"lower_{pct}"]
            upper = pred[f"upper_{pct}"]
            expected = pred["expected_people"]
            baseline_pred = float(history[-1].actual_people)

            abs_errors.append(abs(target.actual_people - expected))
            baseline_abs_errors.append(abs(target.actual_people - baseline_pred))
            covered.append(lower <= target.actual_people <= upper)

            predictions.append(
                {
                    "zone_id": zone_id,
                    "date": target.date,
                    "actual_people": target.actual_people,
                    "predicted_people": expected,
                    "baseline_people": baseline_pred,
                    f"lower_{pct}": lower,
                    f"upper_{pct}": upper,
                    "covered": bool(lower <= target.actual_people <= upper),
                }
            )

    mae = float(np.mean(abs_errors)) if abs_errors else 0.0
    baseline_mae = float(np.mean(baseline_abs_errors)) if baseline_abs_errors else 0.0
    coverage = float(np.mean(covered)) if covered else 0.0

    return {
        "data_label": "SYNTHETIC" if is_synthetic else "NON_SYNTHETIC",
        "is_synthetic": is_synthetic,
        "evaluation_count": len(abs_errors),
        "zone_count": len(by_zone),
        "interval_level": level,
        "model_mae": round(mae, 4),
        "naive_baseline_mae": round(baseline_mae, 4),
        "mae_improvement": round(baseline_mae - mae, 4),
        "interval_coverage": round(coverage, 4),
        "beta_mode": "online_mle" if fit_beta_online else f"fixed({default_beta})",
        "predictions": predictions,
    }


def main() -> None:
    repo = LocalJSONRepository()
    logs = repo.list_nightly_logs()
    summary = rolling_backtest(logs)
    print(f"=== Rolling One-Step-Ahead Backtest [{summary['data_label']}] ===")
    print(f"Zones evaluated: {summary['zone_count']}")
    print(f"Total zone-night predictions: {summary['evaluation_count']}")
    print(f"Beta mode: {summary['beta_mode']}")
    print(f"Poisson-Gamma MAE: {summary['model_mae']:.4f}")
    print(f"Naive baseline MAE (prev night): {summary['naive_baseline_mae']:.4f}")
    print(f"MAE improvement over baseline: {summary['mae_improvement']:.4f}")
    print(
        f"{int(summary['interval_level'] * 100)}% interval coverage: "
        f"{summary['interval_coverage'] * 100:.1f}%"
    )


if __name__ == "__main__":
    main()
