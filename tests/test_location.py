"""Tests for Module A: travel time estimation service."""

import pytest

from backend.services.location_service import (
    AmazonLocationTravelTime,
    HaversineTravelTime,
    haversine_km,
)
from backend.utils.exceptions import ValidationError


def test_same_point_is_zero_minutes():
    provider = HaversineTravelTime(detour_factor=1.3, avg_speed_kmh=20.0)
    point = (28.6139, 77.2090)
    assert provider.travel_minutes(point, point) == 0.0


def test_known_distance_gives_expected_minutes():
    # 1 degree latitude is ~111.195 km.
    # With detour=1.3 and speed=20 km/h -> (dist * 1.3 / 20) * 60 = dist * 3.9 min
    origin = (28.0, 77.0)
    dest = (29.0, 77.0)
    dist_km = haversine_km(origin, dest)
    assert dist_km == pytest.approx(111.1949, rel=1e-3)

    provider = HaversineTravelTime(detour_factor=1.3, avg_speed_kmh=20.0)
    expected_min = round((dist_km * 1.3 / 20.0) * 60.0, 2)
    assert provider.travel_minutes(origin, dest) == expected_min


def test_travel_time_is_symmetric():
    provider = HaversineTravelTime()
    a = (28.6675, 77.2282)  # Kashmere Gate
    b = (28.5672, 77.2100)  # AIIMS Flyover
    assert provider.travel_minutes(a, b) == provider.travel_minutes(b, a)
    assert provider.travel_minutes(a, b) > 0.0


def test_invalid_coordinates_rejected():
    provider = HaversineTravelTime()
    with pytest.raises(ValidationError):
        provider.travel_minutes((95.0, 77.0), (28.6, 77.2))
    with pytest.raises(ValidationError):
        provider.travel_minutes((28.6, 77.2), (28.6, 190.0))


def test_amazon_location_placeholder():
    with pytest.raises(NotImplementedError):
        AmazonLocationTravelTime()
