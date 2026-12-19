"""Priority ranking API routes for Shpres."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from flask import Blueprint, current_app, jsonify, request

from backend.database.repositories import get_repository
from backend.ml.clustering import assign_night_key, cluster_reports
from backend.ml.cold_severity import calculate_cold_severity
from backend.ml.forecasting import PoissonGammaForecaster
from backend.ml.priority import rank_hotspots
from backend.services.report_service import KNOWN_ZONES
from backend.services.weather_service import fetch_weather_forecast
from backend.utils.exceptions import ValidationError, WeatherServiceError

priority_bp = Blueprint("priority", __name__)

_ZONE_META = {zone["zone_id"]: zone for zone in KNOWN_ZONES}


def _parse_optional_float(raw_value: str | None, name: str) -> float | None:
    if raw_value is None:
        return None
    try:
        return float(raw_value)
    except ValueError as exc:
        raise ValidationError(f"{name} query parameter must be a valid number.") from exc


def _build_zone_coords_fallback(reports: list[Any]) -> dict[str, dict[str, Any]]:
    grouped: dict[str, list[Any]] = defaultdict(list)
    for rep in reports:
        grouped[rep.zone_id].append(rep)
    coords: dict[str, dict[str, Any]] = {}
    for zid, items in grouped.items():
        coords[zid] = {
            "location": items[0].location,
            "latitude": round(sum(r.latitude for r in items) / len(items), 6),
            "longitude": round(sum(r.longitude for r in items) / len(items), 6),
        }
    return coords


@priority_bp.get("/api/priority")
def get_priority():
    """Return explainably ranked hotspots combining reports and forecast-only zones.

    Zones with volunteer reports tonight keep ``source="reports"``. Zones with
    historical logs but NO report hotspot tonight are added with
    ``source="forecast_only"``, ``P = expected_people`` (with 80% interval),
    ``confidence="low"``, and unknown vulnerability flags (partial weight,
    ``uncertain=True``).

    Uses ``PRIORITY_DEFAULT_TRAVEL_MINUTES`` per hotspot until routing is added.
    """
    raw_night = request.args.get("night")
    raw_sim_temp = request.args.get("simulate_temp_c")
    raw_sim_wind = request.args.get("simulate_wind_kmh")

    try:
        if raw_sim_temp is not None:
            sim_temp = _parse_optional_float(raw_sim_temp, "simulate_temp_c")
            sim_wind = (
                0.0
                if raw_sim_wind is None
                else _parse_optional_float(raw_sim_wind, "simulate_wind_kmh")
            )
            cold_severity = calculate_cold_severity(
                sim_temp, sim_wind, config=current_app.config
            )
            simulated_scenario = True
        else:
            forecast_days = fetch_weather_forecast(config=current_app.config)
            cold_severity = float(forecast_days[0]["cold_severity"])
            simulated_scenario = False
    except ValidationError as exc:
        return jsonify({"status": "error", "error": "Bad Request", "message": str(exc)}), 400
    except WeatherServiceError as exc:
        return (
            jsonify(
                {
                    "status": "error",
                    "error": "Weather Service Unavailable",
                    "message": str(exc),
                }
            ),
            exc.status_code,
        )

    repo = get_repository(current_app.config)
    reports = repo.list_reports()
    logs = repo.list_nightly_logs()

    tz_name = current_app.config["CLUSTER_TIME_WINDOW_TZ"]
    start_hour = current_app.config["CLUSTER_NIGHT_START_HOUR"]
    end_hour = current_app.config["CLUSTER_NIGHT_END_HOUR"]

    if raw_night is None:
        night_keys = [
            key
            for r in reports
            if (
                key := assign_night_key(
                    r.timestamp, start_hour=start_hour, end_hour=end_hour, tz_name=tz_name
                )
            )
            is not None
        ]
        night_filter = max(night_keys) if night_keys else None
    else:
        night_filter = raw_night.strip()

    report_hotspots = cluster_reports(
        reports, night_filter=night_filter, config=current_app.config
    )
    observed_zones = {h["zone_id"] for h in report_hotspots}

    forecaster = PoissonGammaForecaster(repository=repo, config=current_app.config)
    forecaster.fit(logs)
    fallback_coords = _build_zone_coords_fallback(reports)

    forecast_only_hotspots: list[dict[str, Any]] = []
    for zone_id in forecaster.known_zones():
        if zone_id in observed_zones:
            continue
        meta = _ZONE_META.get(zone_id) or fallback_coords.get(zone_id)
        if meta is None:
            continue
        fc = forecaster.predict_zone(zone_id, cold_severity)
        forecast_only_hotspots.append(
            {
                "hotspot_id": f"fc_{night_filter or 'latest'}_{zone_id}",
                "night": night_filter,
                "zone_id": zone_id,
                "location": meta["location"],
                "latitude": meta["latitude"],
                "longitude": meta["longitude"],
                "report_ids": [],
                "report_count": 0,
                "min_people": fc["lower_80"],
                "max_people": fc["upper_80"],
                "expected_people": fc["expected_people"],
                "lower_80": fc["lower_80"],
                "upper_80": fc["upper_80"],
                "interval_level": fc["interval_level"],
                "children": None,
                "elderly": None,
                "disability": None,
                "confidence": "low",
                "source": "forecast_only",
                "is_synthetic": fc["is_synthetic"],
                "note": "Forecast estimate only — no volunteer reports received for this zone tonight.",
            }
        )

    combined = report_hotspots + forecast_only_hotspots
    ranked = rank_hotspots(
        combined,
        cold_severity=cold_severity,
        config=current_app.config,
    )

    return (
        jsonify(
            {
                "status": "success",
                "night": night_filter,
                "simulated_scenario": simulated_scenario,
                "cold_severity": cold_severity,
                "travel_time_unit": "minutes",
                "default_travel_minutes": current_app.config[
                    "PRIORITY_DEFAULT_TRAVEL_MINUTES"
                ],
                "report_hotspot_count": len(report_hotspots),
                "forecast_only_count": len(forecast_only_hotspots),
                "note": (
                    "Travel times use a configurable default until routing is added. "
                    "forecast_only hotspots are model estimates for zones with no reports tonight, "
                    "not observed people. cold_severity is an internal Shpres score, not an official IMD classification."
                ),
                "is_synthetic": any(item["is_synthetic"] for item in ranked),
                "ranked_hotspots": ranked,
            }
        ),
        200,
    )
