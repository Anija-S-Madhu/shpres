"""Explainable hotspot priority scoring with vulnerability fairness rules.

Formula (travel time ``T`` is measured in MINUTES):
    V = 1 + w_children * f_children + w_elderly * f_elderly + w_disability * f_disability
    T_eff = min(max(0.0, T), PRIORITY_MAX_TRAVEL_MINUTES)
    Priority = (C * P * V) / (1 + T_eff)

Where:
  - ``C``: internal cold severity score in ``[0, 1]`` (not an IMD classification).
  - ``P``: expected people at the hotspot (``>= 0``).
  - ``f_*``: ``1.0`` if confirmed True, ``0.0`` if confirmed False, or
    ``PRIORITY_UNKNOWN_FLAG_WEIGHT`` (default ``0.5``) if ``None`` (unknown),
    which also marks the hotspot ``uncertain: True``.
  - ``T``: estimated travel time in minutes, capped at
    ``PRIORITY_MAX_TRAVEL_MINUTES`` (default ``60.0``).

Vulnerability anti-burial rule:
  After sorting by ``Priority`` descending, we compare each hotspot that has at
  least one confirmed vulnerability flag (``has_vulnerability=True``) against
  non-vulnerable hotspots of similar size, defined as:
      |P_vuln - P_non| / max(P_vuln, P_non, 1.0) <= PRIORITY_SIMILAR_SIZE_TOLERANCE
  A vulnerable hotspot may have at most
      floor(PRIORITY_VULN_MIN_RANK_RATIO * n_similar_non_vuln)
  similar-size non-vulnerable hotspots ranked ahead of it. With the default
  ratio ``0.0``, a vulnerable hotspot is NEVER ranked below a non-vulnerable
  hotspot of similar size. Any promotion sets ``rank_adjusted: True`` and
  records ``rank_adjustment_reason`` for full explainability.

Low-confidence hotspots are always retained and flagged ``low_confidence: True``.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from typing import Any

from backend.config import Config
from backend.utils.exceptions import ValidationError

VULNERABILITY_FLAGS = (
    ("children", "PRIORITY_W_CHILDREN"),
    ("elderly", "PRIORITY_W_ELDERLY"),
    ("disability", "PRIORITY_W_DISABILITY"),
)


def _resolve_setting(config: Any, key: str) -> float:
    if isinstance(config, dict):
        return float(config.get(key, getattr(Config, key)))
    if config is not None:
        return float(getattr(config, key, getattr(Config, key)))
    return float(getattr(Config, key))


def _validate_non_negative_number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"{name} must be a finite number >= 0.")
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise ValidationError(f"{name} must be a finite number >= 0, got {value}.")
    return number


def _are_similar_size(p_a: float, p_b: float, tolerance: float) -> bool:
    denom = max(p_a, p_b, 1.0)
    return abs(p_a - p_b) / denom <= tolerance


def score_hotspot(
    hotspot: Mapping[str, Any],
    *,
    cold_severity: float,
    travel_minutes: float | None = None,
    config: Any = None,
) -> dict[str, Any]:
    """Compute an explainable priority score dict for a single hotspot."""
    c_val = _validate_non_negative_number(cold_severity, "cold_severity")
    if c_val > 1.0:
        raise ValidationError(f"cold_severity must be within [0, 1], got {c_val}.")

    p_val = _validate_non_negative_number(hotspot.get("expected_people"), "expected_people")

    default_t = _resolve_setting(config, "PRIORITY_DEFAULT_TRAVEL_MINUTES")
    t_raw = default_t if travel_minutes is None else travel_minutes
    t_minutes = _validate_non_negative_number(t_raw, "travel_minutes")
    t_max = _resolve_setting(config, "PRIORITY_MAX_TRAVEL_MINUTES")
    t_eff = min(t_minutes, t_max)

    unknown_weight = _resolve_setting(config, "PRIORITY_UNKNOWN_FLAG_WEIGHT")
    v_weight = 1.0
    has_vulnerability = False
    unknown_flags: list[str] = []

    for flag_name, weight_key in VULNERABILITY_FLAGS:
        w = _resolve_setting(config, weight_key)
        raw_flag = hotspot.get(flag_name)
        if raw_flag is True:
            v_weight += w
            has_vulnerability = True
        elif raw_flag is None:
            v_weight += w * unknown_weight
            unknown_flags.append(flag_name)
        elif raw_flag is False:
            continue
        else:
            raise ValidationError(
                f"Vulnerability flag '{flag_name}' must be True, False, or None."
            )

    priority_score = (c_val * p_val * v_weight) / (1.0 + t_eff)
    confidence = hotspot.get("confidence", "unknown")
    source = str(hotspot.get("source", "reports"))

    result: dict[str, Any] = {
        "hotspot_id": hotspot.get("hotspot_id"),
        "zone_id": hotspot.get("zone_id"),
        "location": hotspot.get("location"),
        "latitude": hotspot.get("latitude"),
        "longitude": hotspot.get("longitude"),
        "source": source,
        "priority_score": round(priority_score, 4),
        "components": {
            "C": round(c_val, 4),
            "P": round(p_val, 4),
            "V": round(v_weight, 4),
            "T_minutes": round(t_minutes, 2),
            "T_effective_minutes": round(t_eff, 2),
            "T_capped": t_minutes > t_max,
        },
        "has_vulnerability": has_vulnerability,
        "uncertain": len(unknown_flags) > 0,
        "unknown_flags": unknown_flags,
        "confidence": confidence,
        "low_confidence": confidence == "low",
        "rank_adjusted": False,
        "rank_adjustment_reason": None,
        "is_synthetic": bool(hotspot.get("is_synthetic", False)),
    }

    if "lower_80" in hotspot and "upper_80" in hotspot:
        result["lower_80"] = hotspot["lower_80"]
        result["upper_80"] = hotspot["upper_80"]
        result["interval_level"] = hotspot.get("interval_level", 0.8)
    if hotspot.get("note"):
        result["note"] = hotspot["note"]

    return result


def rank_hotspots(
    hotspots: Iterable[Mapping[str, Any]],
    *,
    cold_severity: float,
    travel_times_minutes: Mapping[str, float] | None = None,
    default_travel_minutes: float | None = None,
    config: Any = None,
) -> list[dict[str, Any]]:
    """Score and rank hotspots with anti-burial protection for vulnerable groups."""
    tolerance = _resolve_setting(config, "PRIORITY_SIMILAR_SIZE_TOLERANCE")
    min_rank_ratio = _resolve_setting(config, "PRIORITY_VULN_MIN_RANK_RATIO")
    fallback_t = (
        _resolve_setting(config, "PRIORITY_DEFAULT_TRAVEL_MINUTES")
        if default_travel_minutes is None
        else float(default_travel_minutes)
    )

    travel_map = travel_times_minutes or {}
    scored: list[dict[str, Any]] = []
    for hs in hotspots:
        hid = hs.get("hotspot_id")
        t_min = travel_map.get(hid, fallback_t) if hid is not None else fallback_t
        scored.append(
            score_hotspot(
                hs,
                cold_severity=cold_severity,
                travel_minutes=t_min,
                config=config,
            )
        )

    # Initial ranking by raw priority score (tie-break: vulnerable first, larger P, ID).
    ranked = sorted(
        scored,
        key=lambda item: (
            -item["priority_score"],
            not item["has_vulnerability"],
            -item["components"]["P"],
            str(item["hotspot_id"] or ""),
        ),
    )

    # Anti-burial fairness pass: move vulnerable hotspots ahead if buried behind
    # more than allowed similar-size non-vulnerable hotspots.
    for idx in range(len(ranked)):
        candidate = ranked[idx]
        if not candidate["has_vulnerability"]:
            continue

        p_cand = candidate["components"]["P"]
        similar_non_vuln_indices = [
            j
            for j, other in enumerate(ranked)
            if (not other["has_vulnerability"])
            and _are_similar_size(p_cand, other["components"]["P"], tolerance)
        ]
        if not similar_non_vuln_indices:
            continue

        allowed_ahead = int(math.floor(min_rank_ratio * len(similar_non_vuln_indices)))
        ahead_indices = [j for j in similar_non_vuln_indices if j < idx]
        if len(ahead_indices) > allowed_ahead:
            target_pos = ahead_indices[allowed_ahead]
            ranked.pop(idx)
            candidate["rank_adjusted"] = True
            candidate["rank_adjustment_reason"] = (
                "Promoted under vulnerability anti-burial rule relative to "
                "non-vulnerable hotspot(s) of similar size."
            )
            ranked.insert(target_pos, candidate)

    for rank_num, item in enumerate(ranked, start=1):
        item["rank"] = rank_num

    return ranked
