"""Poisson-Gamma demand forecaster with Negative Binomial predictive intervals.

Model per zone ``z``:
    N_{z,t} | a_z, C_t ~ Poisson(a_z * exp(beta * C_t))
    a_z ~ Gamma(shape=alpha0, rate=rate0)

With exposure ``e_t = exp(beta * C_t)``, the conjugate posterior is:
    alpha_z = alpha0 + sum(N_{z,t})
    rate_z  = rate0  + sum(e_t)

For a new night with cold severity ``C*`` and exposure ``e* = exp(beta * C*)``,
the posterior predictive distribution of ``N*`` is Negative Binomial:
    N* ~ NegBin(n=alpha_z, p=rate_z / (rate_z + e*))

All forecasts are probabilistic estimates, not guaranteed counts.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime, timezone
from typing import Any

import numpy as np

try:
    from scipy.optimize import minimize_scalar as _scipy_minimize_scalar
    from scipy.stats import nbinom as _scipy_nbinom
except ImportError:  # pragma: no cover - used on Lambda where AWSSDKPandas layer omits scipy
    _scipy_minimize_scalar = None
    _scipy_nbinom = None


def _nbinom_ppf_pure(q: float, n: float, p: float) -> int:
    """Exact Negative Binomial quantile using log-PMF initialization + recurrence.

    Matches ``scipy.stats.nbinom.ppf(q, n, p)`` without requiring scipy.
    """
    if q <= 0.0:
        return 0
    if q >= 1.0:
        raise ValueError("q must be strictly less than 1.0")
    if n <= 0.0 or not (0.0 < p < 1.0):
        raise ValueError("Invalid NegBin parameters.")

    one_minus_p = 1.0 - p
    # Start at k=0 in log space to stay numerically stable for large n.
    log_p0 = n * math.log(p)
    if log_p0 > -700.0:
        pmf = math.exp(log_p0)
        cdf = pmf
        k = 0
        while cdf < q:
            pmf = pmf * ((k + n) / (k + 1.0)) * one_minus_p
            cdf += pmf
            k += 1
            if k > 100_000:
                break
        return k

    # Large-alpha regime: compute PMF around each k via lgamma safely.
    mean = n * one_minus_p / p
    std = math.sqrt(mean / p)
    start = max(0, int(mean - 8.0 * std))
    end = int(mean + 10.0 * std) + 20
    # Normal-free exact log-PMF sum (accurate enough for large n tail).
    cdf = 0.0
    for k in range(start, end + 1):
        log_pmf = (
            math.lgamma(k + n)
            - math.lgamma(n)
            - math.lgamma(k + 1.0)
            + n * math.log(p)
            + k * math.log(one_minus_p)
        )
        cdf += math.exp(log_pmf)
        if cdf >= q:
            return k
    return end


def _minimize_bounded_pure(func, bounds: tuple[float, float], tol: float = 1e-5):
    """Golden-section search matching ``scipy.optimize.minimize_scalar(method='bounded')``."""
    a, b = float(bounds[0]), float(bounds[1])
    phi = (math.sqrt(5.0) - 1.0) / 2.0
    c = b - phi * (b - a)
    d = a + phi * (b - a)
    fc, fd = func(c), func(d)
    for _ in range(80):
        if abs(b - a) < tol:
            break
        if fc < fd:
            b, d, fd = d, c, fc
            c = b - phi * (b - a)
            fc = func(c)
        else:
            a, c, fc = c, d, fd
            d = a + phi * (b - a)
            fd = func(d)

    x_best = 0.5 * (a + b)
    return type("_OptResult", (), {"success": True, "x": x_best, "message": "ok"})()


def _nbinom_ppf(q: float, n: float, p: float) -> int:
    if _scipy_nbinom is not None:
        return int(_scipy_nbinom.ppf(q, n=n, p=p))
    return _nbinom_ppf_pure(q, n, p)


def _minimize_bounded(func, bounds: tuple[float, float]):
    if _scipy_minimize_scalar is not None:
        return _scipy_minimize_scalar(func, bounds=bounds, method="bounded")
    return _minimize_bounded_pure(func, bounds=bounds)

from backend.config import Config
from backend.database.models import NightlyLog
from backend.database.repositories import DataRepository
from backend.utils.exceptions import ValidationError


def _resolve_setting(config: Any, key: str) -> float:
    if isinstance(config, dict):
        return float(config.get(key, getattr(Config, key)))
    if config is not None:
        return float(getattr(config, key, getattr(Config, key)))
    return float(getattr(Config, key))


def _validate_cold_severity(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError("cold_severity must be a finite number in [0, 1].")
    number = float(value)
    if not math.isfinite(number) or not (0.0 <= number <= 1.0):
        raise ValidationError(f"cold_severity must be within [0, 1], got {value}.")
    return number


def _validate_count(value: Any, name: str = "actual_people") -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValidationError(f"{name} must be an integer >= 0, got {value}.")
    return value


def estimate_beta(
    training_logs: Iterable[NightlyLog],
    *,
    alpha0: float | None = None,
    rate0: float | None = None,
    bounds: tuple[float, float] = (0.0, 5.0),
    config: Any = None,
) -> float:
    """Estimate sensitivity parameter ``beta`` from training logs only.

    Uses ``scipy.optimize.minimize_scalar`` to maximize the Poisson
    log-likelihood with closed-form per-zone posterior rate estimates
    ``a_z(beta) = (alpha0 + sum N_z) / (rate0 + sum exp(beta * C_z))``.
    Callers must pass strictly historical training logs (never test nights).
    """
    a0 = _resolve_setting(config, "FORECAST_ALPHA0") if alpha0 is None else float(alpha0)
    r0 = _resolve_setting(config, "FORECAST_RATE0") if rate0 is None else float(rate0)

    by_zone: dict[str, list[tuple[float, int]]] = defaultdict(list)
    for log in training_logs:
        by_zone[log.zone_id].append((log.cold_severity, log.actual_people))

    if not by_zone:
        raise ValidationError("Cannot estimate beta without training logs.")

    def neg_log_likelihood(beta: float) -> float:
        total_ll = 0.0
        for observations in by_zone.values():
            c_vals = np.array([obs[0] for obs in observations], dtype=float)
            n_vals = np.array([obs[1] for obs in observations], dtype=float)
            exposures = np.exp(beta * c_vals)
            a_hat = (a0 + np.sum(n_vals)) / (r0 + np.sum(exposures))
            lam = np.maximum(a_hat * exposures, 1e-12)
            # Poisson log-likelihood up to log(N!) constant.
            total_ll += float(np.sum(n_vals * np.log(lam) - lam))
        return -total_ll

    result = _minimize_bounded(neg_log_likelihood, bounds=bounds)
    if not result.success:
        raise RuntimeError(f"beta optimization failed: {result.message}")
    return round(float(result.x), 4)


class PoissonGammaForecaster:
    """Per-zone conjugate Poisson-Gamma forecaster with online updates."""

    def __init__(
        self,
        *,
        alpha0: float | None = None,
        rate0: float | None = None,
        beta: float | None = None,
        interval_level: float | None = None,
        repository: DataRepository | None = None,
        config: Any = None,
    ) -> None:
        self.alpha0 = (
            _resolve_setting(config, "FORECAST_ALPHA0") if alpha0 is None else float(alpha0)
        )
        self.rate0 = (
            _resolve_setting(config, "FORECAST_RATE0") if rate0 is None else float(rate0)
        )
        self.beta = (
            _resolve_setting(config, "FORECAST_BETA") if beta is None else float(beta)
        )
        self.interval_level = (
            _resolve_setting(config, "FORECAST_INTERVAL_LEVEL")
            if interval_level is None
            else float(interval_level)
        )

        if self.alpha0 <= 0 or self.rate0 <= 0:
            raise ValidationError("Prior hyperparameters alpha0 and rate0 must be > 0.")
        if not (0.0 < self.interval_level < 1.0):
            raise ValidationError("interval_level must be strictly between 0 and 1.")

        self.repository = repository
        self._sum_n: dict[str, float] = defaultdict(float)
        self._sum_exp: dict[str, float] = defaultdict(float)
        self._obs_count: dict[str, int] = defaultdict(int)
        self._synthetic_flags: dict[str, bool] = defaultdict(bool)

    def fit(self, logs: Iterable[NightlyLog]) -> None:
        """Fit posterior state for each zone from historical nightly logs."""
        self._sum_n.clear()
        self._sum_exp.clear()
        self._obs_count.clear()
        self._synthetic_flags.clear()

        for log in logs:
            cold = _validate_cold_severity(log.cold_severity)
            actual = _validate_count(log.actual_people)
            self._sum_n[log.zone_id] += actual
            self._sum_exp[log.zone_id] += math.exp(self.beta * cold)
            self._obs_count[log.zone_id] += 1
            if log.is_synthetic:
                self._synthetic_flags[log.zone_id] = True

    def get_posterior(self, zone_id: str) -> tuple[float, float, int]:
        """Return ``(alpha_post, rate_post, observation_count)`` for a zone."""
        obs = self._obs_count.get(zone_id, 0)
        alpha_post = self.alpha0 + self._sum_n.get(zone_id, 0.0)
        rate_post = self.rate0 + self._sum_exp.get(zone_id, 0.0)
        return alpha_post, rate_post, obs

    def known_zones(self) -> list[str]:
        """Return sorted list of zone IDs with at least one observation."""
        return sorted(self._obs_count.keys())

    def predict_zone(self, zone_id: str, cold_severity: float) -> dict[str, Any]:
        """Predict demand for a zone at a given cold severity using NegBin."""
        cold = _validate_cold_severity(cold_severity)
        alpha_post, rate_post, obs_count = self.get_posterior(zone_id)

        exposure = math.exp(self.beta * cold)
        p_param = rate_post / (rate_post + exposure)
        expected = (alpha_post / rate_post) * exposure

        tail = (1.0 - self.interval_level) / 2.0
        lower = _nbinom_ppf(tail, n=alpha_post, p=p_param)
        upper = _nbinom_ppf(1.0 - tail, n=alpha_post, p=p_param)

        pct = int(round(self.interval_level * 100))
        return {
            "zone_id": zone_id,
            "cold_severity": round(cold, 4),
            "expected_people": round(expected, 2),
            f"lower_{pct}": lower,
            f"upper_{pct}": upper,
            "interval_level": self.interval_level,
            "alpha_post": round(alpha_post, 4),
            "rate_post": round(rate_post, 4),
            "observation_count": obs_count,
            "status": "trained" if obs_count > 0 else "no_history",
            "is_synthetic": bool(self._synthetic_flags.get(zone_id, False)),
        }

    def predict_all(self, cold_severity: float) -> list[dict[str, Any]]:
        """Predict demand for all observed zones at the given cold severity."""
        return [self.predict_zone(zone_id, cold_severity) for zone_id in self.known_zones()]

    def update_with_observation(
        self,
        zone_id: str,
        cold_severity: float,
        actual_people: int,
        *,
        obs_date: str | None = None,
        is_synthetic: bool = False,
        persist: bool = True,
    ) -> dict[str, Any]:
        """Online learning loop: score prior prediction, update posterior, persist.

        ``forecast_error`` is defined as ``actual_people - predicted_people``.
        """
        cold = _validate_cold_severity(cold_severity)
        actual = _validate_count(actual_people)

        prior_pred = self.predict_zone(zone_id, cold)
        predicted = float(prior_pred["expected_people"])
        forecast_error = round(actual - predicted, 4)

        self._sum_n[zone_id] += actual
        self._sum_exp[zone_id] += math.exp(self.beta * cold)
        self._obs_count[zone_id] += 1
        if is_synthetic:
            self._synthetic_flags[zone_id] = True

        date_str = obs_date or datetime.now(timezone.utc).date().isoformat()
        log_id = f"log_{zone_id}_{date_str}_{self._obs_count[zone_id]}"

        if persist and self.repository is not None:
            record = NightlyLog(
                log_id=log_id,
                zone_id=zone_id,
                date=date_str,
                cold_severity=cold,
                predicted_people=predicted,
                actual_people=actual,
                forecast_error=forecast_error,
                is_synthetic=is_synthetic,
            )
            self.repository.add_nightly_log(record)

        alpha_post, rate_post, obs_count = self.get_posterior(zone_id)
        return {
            "log_id": log_id,
            "zone_id": zone_id,
            "date": date_str,
            "cold_severity": cold,
            "predicted_people": predicted,
            "actual_people": actual,
            "forecast_error": forecast_error,
            "alpha_post": round(alpha_post, 4),
            "rate_post": round(rate_post, 4),
            "observation_count": obs_count,
            "is_synthetic": is_synthetic,
        }
