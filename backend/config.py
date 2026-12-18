"""Configuration classes for the Shpres backend."""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")
load_dotenv(Path(__file__).resolve().parent / ".env")


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_cors_origins(value: str | None) -> str | list[str]:
    if not value or value.strip() == "*":
        return "*"
    return [origin.strip() for origin in value.split(",") if origin.strip()]


class Config:
    """Base configuration shared across environments."""

    SECRET_KEY: str = os.getenv("SECRET_KEY", "dev-local-secret-change-me")
    DEBUG: bool = _parse_bool(os.getenv("DEBUG"), default=False)
    TESTING: bool = False
    HOST: str = os.getenv("HOST", "127.0.0.1")
    PORT: int = int(os.getenv("PORT", "5000"))
    CORS_ORIGINS: str | list[str] = _parse_cors_origins(os.getenv("CORS_ORIGINS", "*"))

    # Internal cold severity heuristic settings (not an IMD classification).
    COLD_TEMP_WARM_C: float = float(os.getenv("COLD_TEMP_WARM_C", "15.0"))
    COLD_TEMP_SEVERE_C: float = float(os.getenv("COLD_TEMP_SEVERE_C", "2.0"))
    COLD_TEMP_WEIGHT: float = float(os.getenv("COLD_TEMP_WEIGHT", "0.75"))
    COLD_WIND_MAX_KMH: float = float(os.getenv("COLD_WIND_MAX_KMH", "40.0"))
    COLD_WIND_WEIGHT: float = float(os.getenv("COLD_WIND_WEIGHT", "0.25"))

    COLD_ALERT_MODERATE_MIN: float = float(os.getenv("COLD_ALERT_MODERATE_MIN", "0.25"))
    COLD_ALERT_HIGH_MIN: float = float(os.getenv("COLD_ALERT_HIGH_MIN", "0.50"))
    COLD_ALERT_SEVERE_MIN: float = float(os.getenv("COLD_ALERT_SEVERE_MIN", "0.75"))

    # Open-Meteo weather forecast API settings (no API key required).
    WEATHER_API_URL: str = os.getenv(
        "WEATHER_API_URL", "https://api.open-meteo.com/v1/forecast"
    )
    WEATHER_DEFAULT_LAT: float = float(os.getenv("WEATHER_DEFAULT_LAT", "28.61"))
    WEATHER_DEFAULT_LON: float = float(os.getenv("WEATHER_DEFAULT_LON", "77.21"))
    WEATHER_TIMEZONE: str = os.getenv("WEATHER_TIMEZONE", "Asia/Kolkata")
    WEATHER_FORECAST_DAYS: int = int(os.getenv("WEATHER_FORECAST_DAYS", "3"))
    WEATHER_TIMEOUT_SECONDS: float = float(os.getenv("WEATHER_TIMEOUT_SECONDS", "8.0"))


class DevelopmentConfig(Config):
    """Local development configuration."""

    DEBUG: bool = _parse_bool(os.getenv("DEBUG"), default=True)


class TestingConfig(Config):
    """Automated testing configuration."""

    TESTING: bool = True
    DEBUG: bool = False


class ProductionConfig(Config):
    """Production configuration."""

    DEBUG: bool = False


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}


def get_config(env_name: str | None = None) -> type[Config]:
    """Return the config class matching the given environment name."""
    selected = (env_name or os.getenv("FLASK_ENV", "development")).strip().lower()
    return CONFIG_MAP.get(selected, DevelopmentConfig)
