"""Priority ranking API routes for Shpres."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from backend.database.repositories import LocalJSONRepository
from backend.ml.clustering import assign_night_key, cluster_reports
from backend.ml.cold_severity import calculate_cold_severity
from backend.ml.priority import rank_hotspots
from backend.services.weather_service import fetch_weather_forecast
from backend.utils.exceptions import ValidationError, WeatherServiceError

priority_bp = Blueprint("priority", __name__)


def _parse_optional_float(raw_value: str | None, name: str) -> float | None:
    if raw_value is None:
        return None
    try:
        return float(raw_value)
    except ValueError as exc:
        raise ValidationError(f"{name} query parameter must be a valid number.") from exc


@priority_bp.get("/api/priority")
def get_priority():
    """Return explainably ranked hotspots using current or simulated cold severity.

    Uses ``PRIORITY_DEFAULT_TRAVEL_MINUTES`` per hotspot until routing is added.
    Optional query params:
      - ``night``: YYYY-MM-DD (defaults to latest available night).
      - ``simulate_temp_c``: optional temperature (C) to simulate severity.
      - ``simulate_wind_kmh``: optional wind speed (km/h) for simulation (default 0).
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

    repo = LocalJSONRepository()
    reports = repo.list_reports()
    if not reports:
        return (
            jsonify(
                {
                    "status": "success",
                    "simulated_scenario": simulated_scenario,
                    "cold_severity": cold_severity,
                    "travel_time_unit": "minutes",
                    "default_travel_minutes": current_app.config[
                        "PRIORITY_DEFAULT_TRAVEL_MINUTES"
                    ],
                    "is_synthetic": False,
                    "ranked_hotspots": [],
                }
            ),
            200,
        )

    tz_name = current_app.config["CLUSTER_TIME_WINDOW_TZ"]
    start_hour = current_app.config["CLUSTER_NIGHT_START_HOUR"]
    end_hour = current_app.config["CLUSTER_NIGHT_END_HOUR"]

    if raw_night is None:
        night_keys = [
            key
            for r in reports
            if (key := assign_night_key(r.timestamp, start_hour=start_hour, end_hour=end_hour, tz_name=tz_name))
            is not None
        ]
        night_filter = max(night_keys) if night_keys else None
    else:
        night_filter = raw_night.strip()

    hotspots = cluster_reports(reports, night_filter=night_filter, config=current_app.config)
    ranked = rank_hotspots(
        hotspots,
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
                "note": (
                    "Travel times use a configurable default until routing is added. "
                    "cold_severity is an internal Shpres score, not an official IMD classification."
                ),
                "is_synthetic": any(item["is_synthetic"] for item in ranked),
                "ranked_hotspots": ranked,
            }
        ),
        200,
    )
