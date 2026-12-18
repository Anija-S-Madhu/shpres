"""Data models (schemas) for the Shpres platform.

No personal identifiers (person names, photos, phone numbers, etc.) are allowed
in any model.
"""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Report:
    """An outreach sighting report for a zone (no personal identifiers)."""

    report_id: str
    zone_id: str
    location: str
    latitude: float
    longitude: float
    min_people: int
    max_people: int
    children: bool
    elderly: bool
    disability: bool
    timestamp: str  # ISO 8601 UTC
    is_synthetic: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "report_id": self.report_id,
            "zone_id": self.zone_id,
            "location": self.location,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "min_people": self.min_people,
            "max_people": self.max_people,
            "children": self.children,
            "elderly": self.elderly,
            "disability": self.disability,
            "timestamp": self.timestamp,
            "is_synthetic": self.is_synthetic,
        }


@dataclass(frozen=True)
class Shelter:
    """A shelter with bed capacity tracking.

    ``available_beds`` is always derived as ``total_beds - occupied_beds`` and is
    never stored independently.
    """

    shelter_id: str
    name: str
    latitude: float
    longitude: float
    total_beds: int
    occupied_beds: int
    is_synthetic: bool

    @property
    def available_beds(self) -> int:
        return self.total_beds - self.occupied_beds

    def to_dict(self, *, include_derived: bool = False) -> dict[str, Any]:
        data: dict[str, Any] = {
            "shelter_id": self.shelter_id,
            "name": self.name,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "total_beds": self.total_beds,
            "occupied_beds": self.occupied_beds,
            "is_synthetic": self.is_synthetic,
        }
        if include_derived:
            data["available_beds"] = self.available_beds
        return data


@dataclass(frozen=True)
class Team:
    """An outreach team and its current assignment state."""

    team_id: str
    team_name: str
    capacity: int
    status: str  # "available" | "assigned" | "offline"
    assigned_hotspot: str | None
    is_synthetic: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "team_id": self.team_id,
            "team_name": self.team_name,
            "capacity": self.capacity,
            "status": self.status,
            "assigned_hotspot": self.assigned_hotspot,
            "is_synthetic": self.is_synthetic,
        }


@dataclass(frozen=True)
class NightlyLog:
    """Aggregated nightly zone observation and optional forecast tracking."""

    log_id: str
    zone_id: str
    date: str  # ISO 8601 date (YYYY-MM-DD)
    cold_severity: float  # 0.0 to 1.0
    predicted_people: float | None
    actual_people: int
    forecast_error: float | None
    is_synthetic: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "log_id": self.log_id,
            "zone_id": self.zone_id,
            "date": self.date,
            "cold_severity": self.cold_severity,
            "predicted_people": self.predicted_people,
            "actual_people": self.actual_people,
            "forecast_error": self.forecast_error,
            "is_synthetic": self.is_synthetic,
        }
