"""Internal cold severity scoring and alert classification for Shpres.

IMPORTANT: This score is an internal Shpres heuristic designed for outreach
prioritization. It is NOT an official IMD cold-wave classification.
"""

from __future__ import annotations

import math
from typing import Any

from backend.config import Config
from backend.utils.exceptions import ValidationError

MIN_VALID_TEMP_C = -90.0
MAX_VALID_TEMP_C = 60.0
MIN_VALID_WIND_KMH = 0.0
MAX_VALID_WIND_KMH = 400.0


def _validate_finite_number(value: Any, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"{field_name} must be a finite number.")
    number = float(value)
    if not math.isfinite(number):
        raise ValidationError(f"{field_name} must be a finite number.")
    return number


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _resolve_setting(config: Any, key: str) -> float:
    if isinstance(config, dict):
        return float(config.get(key, getattr(Config, key)))
    if config is not None:
        return float(getattr(config, key, getattr(Config, key)))
    return float(getattr(Config, key))


def calculate_cold_severity(
    min_temp_c: float,
    max_wind_kmh: float,
    *,
    config: Any = None,
) -> float:
    """Compute Shpres's internal cold severity score in ``[0.0, 1.0]``.

    This is an internal heuristic (not an official IMD classification).

    Formula:
        - ``temp_score = clamp((temp_warm - min_temp_c) / (temp_warm - temp_severe), 0, 1)``
          where temperatures at or above ``COLD_TEMP_WARM_C`` (default 15.0 C)
          yield ``0.0``, and temperatures at or below ``COLD_TEMP_SEVERE_C``
          (default 2.0 C) yield full temperature severity ``1.0``.
        - ``wind_factor = clamp(max_wind_kmh / COLD_WIND_MAX_KMH, 0, 1)``
          capped at ``COLD_WIND_MAX_KMH`` (default 40.0 km/h).
        - ``severity = clamp(temp_score * (temp_weight + wind_weight * wind_factor), 0, 1)``

    Scaling the wind contribution by ``temp_score`` keeps warm nights at
    ``0.0`` while ensuring colder or windier nights are never scored lower.
    """
    temp = _validate_finite_number(min_temp_c, "min_temp_c")
    wind = _validate_finite_number(max_wind_kmh, "max_wind_kmh")

    if not (MIN_VALID_TEMP_C <= temp <= MAX_VALID_TEMP_C):
        raise ValidationError(
            f"min_temp_c must be within [{MIN_VALID_TEMP_C}, {MAX_VALID_TEMP_C}], got {temp}."
        )
    if not (MIN_VALID_WIND_KMH <= wind <= MAX_VALID_WIND_KMH):
        raise ValidationError(
            f"max_wind_kmh must be within [{MIN_VALID_WIND_KMH}, {MAX_VALID_WIND_KMH}], got {wind}."
        )

    temp_warm = _resolve_setting(config, "COLD_TEMP_WARM_C")
    temp_severe = _resolve_setting(config, "COLD_TEMP_SEVERE_C")
    temp_weight = _resolve_setting(config, "COLD_TEMP_WEIGHT")
    wind_max = _resolve_setting(config, "COLD_WIND_MAX_KMH")
    wind_weight = _resolve_setting(config, "COLD_WIND_WEIGHT")

    if temp_warm <= temp_severe:
        raise ValidationError("COLD_TEMP_WARM_C must be greater than COLD_TEMP_SEVERE_C.")
    if wind_max <= 0:
        raise ValidationError("COLD_WIND_MAX_KMH must be > 0.")
    if temp_weight < 0 or wind_weight < 0:
        raise ValidationError("Cold severity weights must be >= 0.")

    temp_score = _clamp((temp_warm - temp) / (temp_warm - temp_severe), 0.0, 1.0)
    wind_factor = _clamp(wind / wind_max, 0.0, 1.0)
    raw_severity = temp_score * (temp_weight + wind_weight * wind_factor)

    return round(_clamp(raw_severity, 0.0, 1.0), 4)


def classify_alert(severity: float, *, config: Any = None) -> str:
    """Map an internal severity score in ``[0.0, 1.0]`` to an alert label.

    Returns one of ``"none"``, ``"moderate"``, ``"high"``, or ``"severe"``.
    This is an internal Shpres alert level, not an official IMD classification.
    """
    score = _validate_finite_number(severity, "severity")
    if not (0.0 <= score <= 1.0):
        raise ValidationError(f"severity must be within [0, 1], got {score}.")

    moderate_min = _resolve_setting(config, "COLD_ALERT_MODERATE_MIN")
    high_min = _resolve_setting(config, "COLD_ALERT_HIGH_MIN")
    severe_min = _resolve_setting(config, "COLD_ALERT_SEVERE_MIN")

    if score >= severe_min:
        return "severe"
    if score >= high_min:
        return "high"
    if score >= moderate_min:
        return "moderate"
    return "none"
