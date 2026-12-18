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
