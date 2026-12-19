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

    # Hotspot clustering (DBSCAN + haversine) settings.
    CLUSTER_EPS_METERS: float = float(os.getenv("CLUSTER_EPS_METERS", "150.0"))
    CLUSTER_MIN_SAMPLES: int = int(os.getenv("CLUSTER_MIN_SAMPLES", "1"))
    CLUSTER_TIME_WINDOW_TZ: str = os.getenv("CLUSTER_TIME_WINDOW_TZ", "Asia/Kolkata")
    CLUSTER_NIGHT_START_HOUR: int = int(os.getenv("CLUSTER_NIGHT_START_HOUR", "18"))
    CLUSTER_NIGHT_END_HOUR: int = int(os.getenv("CLUSTER_NIGHT_END_HOUR", "8"))

    # Poisson-Gamma forecasting settings.
    FORECAST_ALPHA0: float = float(os.getenv("FORECAST_ALPHA0", "2.0"))
    FORECAST_RATE0: float = float(os.getenv("FORECAST_RATE0", "0.2"))
    FORECAST_BETA: float = float(os.getenv("FORECAST_BETA", "0.8"))
    FORECAST_INTERVAL_LEVEL: float = float(os.getenv("FORECAST_INTERVAL_LEVEL", "0.80"))

    # Priority scoring settings (T is in minutes).
    PRIORITY_W_CHILDREN: float = float(os.getenv("PRIORITY_W_CHILDREN", "0.40"))
    PRIORITY_W_ELDERLY: float = float(os.getenv("PRIORITY_W_ELDERLY", "0.30"))
    PRIORITY_W_DISABILITY: float = float(os.getenv("PRIORITY_W_DISABILITY", "0.35"))
    PRIORITY_UNKNOWN_FLAG_WEIGHT: float = float(
        os.getenv("PRIORITY_UNKNOWN_FLAG_WEIGHT", "0.50")
    )
    PRIORITY_MAX_TRAVEL_MINUTES: float = float(
        os.getenv("PRIORITY_MAX_TRAVEL_MINUTES", "60.0")
    )
    PRIORITY_DEFAULT_TRAVEL_MINUTES: float = float(
        os.getenv("PRIORITY_DEFAULT_TRAVEL_MINUTES", "15.0")
    )
    PRIORITY_SIMILAR_SIZE_TOLERANCE: float = float(
        os.getenv("PRIORITY_SIMILAR_SIZE_TOLERANCE", "0.25")
    )
    PRIORITY_VULN_MIN_RANK_RATIO: float = float(
        os.getenv("PRIORITY_VULN_MIN_RANK_RATIO", "0.0")
    )

    # Routing / travel time heuristic settings (estimates, not live navigation).
    ROUTING_DETOUR_FACTOR: float = float(os.getenv("ROUTING_DETOUR_FACTOR", "1.3"))
    ROUTING_AVG_SPEED_KMH: float = float(os.getenv("ROUTING_AVG_SPEED_KMH", "20.0"))
    ROUTING_DEFAULT_DEPOT_LAT: float = float(
        os.getenv("ROUTING_DEFAULT_DEPOT_LAT", "28.6139")
    )
    ROUTING_DEFAULT_DEPOT_LON: float = float(
        os.getenv("ROUTING_DEFAULT_DEPOT_LON", "77.2090")
    )
    DISPATCH_PLAN_PATH: str = os.getenv(
        "DISPATCH_PLAN_PATH", str(BASE_DIR / "data" / "dispatch_plan.json")
    )
    DATA_DIR: str = os.getenv("DATA_DIR", str(BASE_DIR / "data" / "synthetic"))

    # Storage backend and AWS configuration (local-first; no credentials required locally).
    REPOSITORY_BACKEND: str = os.getenv("REPOSITORY_BACKEND", "local").strip().lower()
    # On AWS Lambda, AWS_REGION is reserved and injected automatically by the runtime.
    AWS_REGION: str = (
        os.getenv("AWS_REGION")
        or os.getenv("AWS_DEFAULT_REGION")
        or "ap-south-1"
    )
    DYNAMODB_TABLE_PREFIX: str = os.getenv("DYNAMODB_TABLE_PREFIX", "shpres_")

    # AWS Bedrock settings (disabled by default; not available on this account).
    # Existing Bedrock code is kept for future use, tested with mocks only, NOT verified live.
    BEDROCK_ENABLED: bool = _parse_bool(os.getenv("BEDROCK_ENABLED"), default=False)
    BEDROCK_MODEL_ID: str = os.getenv(
        "BEDROCK_MODEL_ID", "anthropic.claude-3-haiku-20240307-v1:0"
    )
    BEDROCK_MAX_TOKENS_EXTRACT: int = int(os.getenv("BEDROCK_MAX_TOKENS_EXTRACT", "256"))
    BEDROCK_MAX_TOKENS_BRIEFING: int = int(os.getenv("BEDROCK_MAX_TOKENS_BRIEFING", "160"))


class DevelopmentConfig(Config):
    """Local development configuration."""

    DEBUG: bool = _parse_bool(os.getenv("DEBUG"), default=True)


class TestingConfig(Config):
    """Automated testing configuration."""

    TESTING: bool = True
    DEBUG: bool = False
    REPOSITORY_BACKEND: str = "local"
    BEDROCK_ENABLED: bool = False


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
