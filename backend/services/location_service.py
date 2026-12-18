"""Travel time estimation providers for Shpres routing."""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from typing import Any

from backend.config import Config
from backend.utils.exceptions import ValidationError

EARTH_RADIUS_KM = 6371.0


def _resolve_setting(config: Any, key: str) -> float:
    if isinstance(config, dict):
        return float(config.get(key, getattr(Config, key)))
    if config is not None:
        return float(getattr(config, key, getattr(Config, key)))
    return float(getattr(Config, key))


def _validate_point(point: tuple[float, float], label: str) -> tuple[float, float]:
    if not isinstance(point, (tuple, list)) or len(point) != 2:
        raise ValidationError(f"{label} must be a (latitude, longitude) pair.")
    lat_raw, lon_raw = point
    if isinstance(lat_raw, bool) or not isinstance(lat_raw, (int, float)):
        raise ValidationError(f"{label} latitude must be a finite number.")
    if isinstance(lon_raw, bool) or not isinstance(lon_raw, (int, float)):
        raise ValidationError(f"{label} longitude must be a finite number.")
    lat = float(lat_raw)
    lon = float(lon_raw)
    if not math.isfinite(lat) or not (-90.0 <= lat <= 90.0):
        raise ValidationError(f"{label} latitude must be within [-90, 90], got {lat}.")
    if not math.isfinite(lon) or not (-180.0 <= lon <= 180.0):
        raise ValidationError(f"{label} longitude must be within [-180, 180], got {lon}.")
    return lat, lon


def haversine_km(
    origin: tuple[float, float],
    destination: tuple[float, float],
) -> float:
    """Compute great-circle distance in kilometres between two (lat, lon) points."""
    lat1, lon1 = _validate_point(origin, "origin")
    lat2, lon2 = _validate_point(destination, "destination")
    if lat1 == lat2 and lon1 == lon2:
        return 0.0

    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    a = min(1.0, max(0.0, a))
    return 2.0 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


class TravelTimeProvider(ABC):
    """Interface for estimating travel duration between two coordinates."""

    @abstractmethod
    def travel_minutes(
        self,
        origin: tuple[float, float],
        destination: tuple[float, float],
    ) -> float:
        """Return estimated travel time in minutes from origin to destination."""


class HaversineTravelTime(TravelTimeProvider):
    """Estimate city night travel time using haversine distance and a detour factor.

    NOTE: This is an approximate ESTIMATE, not live road routing or traffic data.
    Formula:
        estimated_km = haversine_km(origin, destination) * detour_factor
        minutes = (estimated_km / avg_speed_kmh) * 60
    """

    def __init__(
        self,
        *,
        detour_factor: float | None = None,
        avg_speed_kmh: float | None = None,
        config: Any = None,
    ) -> None:
        self.detour_factor = (
            _resolve_setting(config, "ROUTING_DETOUR_FACTOR")
            if detour_factor is None
            else float(detour_factor)
        )
        self.avg_speed_kmh = (
            _resolve_setting(config, "ROUTING_AVG_SPEED_KMH")
            if avg_speed_kmh is None
            else float(avg_speed_kmh)
        )

        if self.detour_factor < 1.0:
            raise ValidationError(
                f"detour_factor must be >= 1.0, got {self.detour_factor}."
            )
        if self.avg_speed_kmh <= 0:
            raise ValidationError(
                f"avg_speed_kmh must be > 0, got {self.avg_speed_kmh}."
            )

    def travel_minutes(
        self,
        origin: tuple[float, float],
        destination: tuple[float, float],
    ) -> float:
        distance_km = haversine_km(origin, destination)
        if distance_km == 0.0:
            return 0.0
        estimated_road_km = distance_km * self.detour_factor
        return round((estimated_road_km / self.avg_speed_kmh) * 60.0, 2)


class AmazonLocationTravelTime(TravelTimeProvider):
    """Placeholder for a future Amazon Location Service travel time provider.

    Intentionally unimplemented while Shpres runs locally without AWS.
    """

    def __init__(self, *_args: Any, **_kwargs: Any) -> None:
        raise NotImplementedError(
            "AmazonLocationTravelTime is a placeholder for future AWS integration."
        )

    def travel_minutes(
        self,
        origin: tuple[float, float],
        destination: tuple[float, float],
    ) -> float:
        raise NotImplementedError
