"""Weather forecast service backed by the Open-Meteo forecast API."""

from __future__ import annotations

import math
from typing import Any

import requests

from backend.config import Config
from backend.ml.cold_severity import calculate_cold_severity, classify_alert
from backend.utils.exceptions import ValidationError, WeatherServiceError


def _resolve_setting(config: Any, key: str) -> Any:
    if isinstance(config, dict):
        return config.get(key, getattr(Config, key))
    if config is not None:
        return getattr(config, key, getattr(Config, key))
    return getattr(Config, key)


def validate_coordinates(latitude: Any, longitude: Any) -> tuple[float, float]:
    """Validate global latitude/longitude coordinates for weather queries."""
    if isinstance(latitude, bool) or not isinstance(latitude, (int, float)):
        raise ValidationError("lat must be a finite number.")
    if isinstance(longitude, bool) or not isinstance(longitude, (int, float)):
        raise ValidationError("lon must be a finite number.")

    lat = float(latitude)
    lon = float(longitude)

    if not math.isfinite(lat) or not (-90.0 <= lat <= 90.0):
        raise ValidationError(f"lat must be within [-90, 90], got {lat}.")
    if not math.isfinite(lon) or not (-180.0 <= lon <= 180.0):
        raise ValidationError(f"lon must be within [-180, 180], got {lon}.")

    return lat, lon


def _parse_forecast_payload(
    payload: Any,
    *,
    config: Any = None,
) -> list[dict[str, Any]]:
    """Validate and transform an Open-Meteo daily forecast payload."""
    if not isinstance(payload, dict):
        raise WeatherServiceError("Weather API returned a non-object JSON payload.")

    daily = payload.get("daily")
    if not isinstance(daily, dict):
        raise WeatherServiceError("Weather API payload is missing the 'daily' section.")

    dates = daily.get("time")
    min_temps = daily.get("temperature_2m_min")
    max_winds = daily.get("wind_speed_10m_max")

    if (
        not isinstance(dates, list)
        or not isinstance(min_temps, list)
        or not isinstance(max_winds, list)
    ):
        raise WeatherServiceError(
            "Weather API payload is missing daily time, temperature, or wind arrays."
        )

    if not dates:
        raise WeatherServiceError("Weather API payload returned an empty forecast.")

    if not (len(dates) == len(min_temps) == len(max_winds)):
        raise WeatherServiceError(
            "Weather API payload has mismatched daily array lengths."
        )

    forecast: list[dict[str, Any]] = []
    for day_date, raw_temp, raw_wind in zip(dates, min_temps, max_winds):
        if not isinstance(day_date, str) or not day_date.strip():
            raise WeatherServiceError("Weather API payload contains an invalid date entry.")
        try:
            severity = calculate_cold_severity(raw_temp, raw_wind, config=config)
            alert_level = classify_alert(severity, config=config)
        except ValidationError as exc:
            raise WeatherServiceError(
                f"Weather API payload contains invalid weather values: {exc}"
            ) from exc

        forecast.append(
            {
                "date": day_date,
                "min_temp_c": round(float(raw_temp), 2),
                "max_wind_kmh": round(float(raw_wind), 2),
                "cold_severity": severity,
                "alert_level": alert_level,
            }
        )

    return forecast


def fetch_weather_forecast(
    lat: float | None = None,
    lon: float | None = None,
    *,
    config: Any = None,
) -> list[dict[str, Any]]:
    """Fetch a multi-day forecast from Open-Meteo and compute internal severity.

    Never falls back to synthetic or default weather values on failure; raises
    ``WeatherServiceError`` instead.

    Note: ``cold_severity`` and ``alert_level`` are Shpres internal heuristic
    scores, not an official IMD classification.
    """
    default_lat = float(_resolve_setting(config, "WEATHER_DEFAULT_LAT"))
    default_lon = float(_resolve_setting(config, "WEATHER_DEFAULT_LON"))

    resolved_lat = default_lat if lat is None else lat
    resolved_lon = default_lon if lon is None else lon
    validated_lat, validated_lon = validate_coordinates(resolved_lat, resolved_lon)

    api_url = str(_resolve_setting(config, "WEATHER_API_URL"))
    timezone = str(_resolve_setting(config, "WEATHER_TIMEZONE"))
    forecast_days = int(_resolve_setting(config, "WEATHER_FORECAST_DAYS"))
    timeout_seconds = float(_resolve_setting(config, "WEATHER_TIMEOUT_SECONDS"))

    params = {
        "latitude": validated_lat,
        "longitude": validated_lon,
        "daily": "temperature_2m_min,wind_speed_10m_max",
        "timezone": timezone,
        "forecast_days": forecast_days,
    }

    try:
        response = requests.get(api_url, params=params, timeout=timeout_seconds)
    except requests.Timeout as exc:
        raise WeatherServiceError(
            "Upstream Open-Meteo weather API request timed out.", status_code=504
        ) from exc
    except requests.RequestException as exc:
        raise WeatherServiceError(
            f"Failed to contact upstream Open-Meteo weather API: {exc}",
            status_code=502,
        ) from exc

    if response.status_code != 200:
        raise WeatherServiceError(
            f"Upstream Open-Meteo weather API returned HTTP {response.status_code}.",
            status_code=502,
        )

    try:
        payload = response.json()
    except ValueError as exc:
        raise WeatherServiceError(
            "Upstream Open-Meteo weather API returned invalid JSON.",
            status_code=502,
        ) from exc

    return _parse_forecast_payload(payload, config=config)
