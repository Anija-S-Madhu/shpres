"""Forecasting API routes for Shpres."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from backend.database.repositories import get_repository
from backend.ml.cold_severity import calculate_cold_severity, classify_alert
from backend.ml.forecasting import PoissonGammaForecaster
from backend.services.weather_service import fetch_weather_forecast
from backend.utils.exceptions import ValidationError, WeatherServiceError

forecast_bp = Blueprint("forecast", __name__)


def _parse_optional_float(raw_value: str | None, name: str) -> float | None:
    if raw_value is None:
        return None
    try:
        return float(raw_value)
    except ValueError as exc:
        raise ValidationError(f"{name} query parameter must be a valid number.") from exc


@forecast_bp.get("/api/forecast")
def get_forecast():
    """Return per-zone Poisson-Gamma demand forecasts with intervals.

    Optional query params:
      - ``simulate_temp_c``: run a what-if forecast at this temperature (C).
        Sets ``"simulated_scenario": true``.
      - ``simulate_wind_kmh``: optional wind speed (km/h) for simulation
        (default ``0.0``).
    """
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
            alert_level = classify_alert(cold_severity, config=current_app.config)
            simulated_scenario = True
            weather_source = None
        else:
            forecast_days = fetch_weather_forecast(config=current_app.config)
            cold_severity = float(forecast_days[0]["cold_severity"])
            alert_level = str(forecast_days[0]["alert_level"])
            sim_temp = float(forecast_days[0]["min_temp_c"])
            sim_wind = float(forecast_days[0]["max_wind_kmh"])
            simulated_scenario = False
            weather_source = "Open-Meteo"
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
    logs = repo.list_nightly_logs()
    forecaster = PoissonGammaForecaster(repository=repo, config=current_app.config)
    forecaster.fit(logs)
    zone_forecasts = forecaster.predict_all(cold_severity)

    return (
        jsonify(
            {
                "status": "success",
                "simulated_scenario": simulated_scenario,
                "weather_source": weather_source,
                "scenario_temp_c": sim_temp,
                "scenario_wind_kmh": sim_wind,
                "cold_severity": cold_severity,
                "alert_level": alert_level,
                "beta": forecaster.beta,
                "interval_level": forecaster.interval_level,
                "is_synthetic": any(z["is_synthetic"] for z in zone_forecasts),
                "note": (
                    "Forecasts are probabilistic estimates based on Poisson-Gamma "
                    "modeling, not guaranteed counts. cold_severity is an internal "
                    "Shpres score, not an official IMD classification."
                ),
                "forecasts": zone_forecasts,
            }
        ),
        200,
    )
