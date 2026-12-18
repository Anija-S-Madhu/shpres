"""Weather forecast API routes for Shpres."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from backend.services.weather_service import fetch_weather_forecast, validate_coordinates
from backend.utils.exceptions import ValidationError, WeatherServiceError

weather_bp = Blueprint("weather", __name__)

SEVERITY_DISCLAIMER = (
    "cold_severity and alert_level are internal Shpres heuristic scores, "
    "not an official IMD classification."
)


def _parse_optional_coord(raw_value: str | None, name: str) -> float | None:
    if raw_value is None:
        return None
    try:
        return float(raw_value)
    except ValueError as exc:
        raise ValidationError(f"{name} query parameter must be a valid number.") from exc


@weather_bp.get("/api/weather")
def get_weather():
    """Return a 3-day weather forecast with internal cold severity scores."""
    raw_lat = request.args.get("lat")
    raw_lon = request.args.get("lon")

    if (raw_lat is None) != (raw_lon is None):
        return (
            jsonify(
                {
                    "status": "error",
                    "error": "Bad Request",
                    "message": "Both 'lat' and 'lon' query parameters must be provided together.",
                }
            ),
            400,
        )

    try:
        if raw_lat is None and raw_lon is None:
            lat = float(current_app.config["WEATHER_DEFAULT_LAT"])
            lon = float(current_app.config["WEATHER_DEFAULT_LON"])
        else:
            parsed_lat = _parse_optional_coord(raw_lat, "lat")
            parsed_lon = _parse_optional_coord(raw_lon, "lon")
            lat, lon = validate_coordinates(parsed_lat, parsed_lon)

        forecast = fetch_weather_forecast(lat=lat, lon=lon, config=current_app.config)
    except ValidationError as exc:
        return (
            jsonify(
                {
                    "status": "error",
                    "error": "Bad Request",
                    "message": str(exc),
                }
            ),
            400,
        )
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

    return (
        jsonify(
            {
                "status": "success",
                "source": "Open-Meteo",
                "latitude": lat,
                "longitude": lon,
                "timezone": current_app.config["WEATHER_TIMEZONE"],
                "note": SEVERITY_DISCLAIMER,
                "forecast": forecast,
            }
        ),
        200,
    )
