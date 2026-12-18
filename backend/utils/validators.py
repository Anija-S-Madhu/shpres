"""Schema validators for Shpres data models."""

import math
from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

from backend.database.models import NightlyLog, Report, Shelter, Team
from backend.utils.exceptions import ValidationError

DELHI_LAT_MIN = 28.4
DELHI_LAT_MAX = 28.9
DELHI_LON_MIN = 76.8
DELHI_LON_MAX = 77.4

VALID_TEAM_STATUSES = frozenset({"available", "assigned", "offline"})


def _require_mapping(data: Any, model_name: str) -> Mapping[str, Any]:
    if not isinstance(data, Mapping):
        raise ValidationError(f"{model_name} must be a mapping/dict.")
    return data


def _require_non_empty_str(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field_name} must be a non-empty string.")
    return value.strip()


def _require_optional_str(value: Any, field_name: str) -> str | None:
    if value is None:
        return None
    return _require_non_empty_str(value, field_name)


def _require_bool(value: Any, field_name: str) -> bool:
    if not isinstance(value, bool):
        raise ValidationError(f"{field_name} must be a real boolean (True/False).")
    return value


def _require_int(value: Any, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field_name} must be an integer.")
    return value


def _require_number(value: Any, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"{field_name} must be a finite number.")
    number = float(value)
    if not math.isfinite(number):
        raise ValidationError(f"{field_name} must be a finite number.")
    return number


def _require_delhi_coordinates(latitude: Any, longitude: Any) -> tuple[float, float]:
    lat = _require_number(latitude, "latitude")
    lon = _require_number(longitude, "longitude")

    if not (DELHI_LAT_MIN <= lat <= DELHI_LAT_MAX):
        raise ValidationError(
            f"latitude must be within Delhi bounds [{DELHI_LAT_MIN}, {DELHI_LAT_MAX}], got {lat}."
        )
    if not (DELHI_LON_MIN <= lon <= DELHI_LON_MAX):
        raise ValidationError(
            f"longitude must be within Delhi bounds [{DELHI_LON_MIN}, {DELHI_LON_MAX}], got {lon}."
        )
    return lat, lon


def _require_iso_timestamp(value: Any, field_name: str) -> str:
    raw = _require_non_empty_str(value, field_name)
    normalized = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    if "T" not in normalized and " " not in normalized:
        raise ValidationError(f"{field_name} must be a valid ISO 8601 timestamp.")
    try:
        datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValidationError(
            f"{field_name} must be a valid ISO 8601 timestamp, got '{raw}'."
        ) from exc
    return raw


def _require_iso_date(value: Any, field_name: str) -> str:
    raw = _require_non_empty_str(value, field_name)
    try:
        date.fromisoformat(raw)
    except ValueError as exc:
        raise ValidationError(
            f"{field_name} must be a valid ISO 8601 date (YYYY-MM-DD), got '{raw}'."
        ) from exc
    return raw


def validate_report(data: Mapping[str, Any]) -> Report:
    """Validate and construct a ``Report`` instance."""
    record = _require_mapping(data, "Report")

    report_id = _require_non_empty_str(record.get("report_id"), "report_id")
    zone_id = _require_non_empty_str(record.get("zone_id"), "zone_id")
    location = _require_non_empty_str(record.get("location"), "location")
    latitude, longitude = _require_delhi_coordinates(
        record.get("latitude"), record.get("longitude")
    )

    min_people = _require_int(record.get("min_people"), "min_people")
    max_people = _require_int(record.get("max_people"), "max_people")
    if min_people < 0:
        raise ValidationError(f"min_people must be >= 0, got {min_people}.")
    if max_people < min_people:
        raise ValidationError(
            f"max_people ({max_people}) must be >= min_people ({min_people})."
        )

    children = _require_bool(record.get("children"), "children")
    elderly = _require_bool(record.get("elderly"), "elderly")
    disability = _require_bool(record.get("disability"), "disability")
    timestamp = _require_iso_timestamp(record.get("timestamp"), "timestamp")
    is_synthetic = _require_bool(record.get("is_synthetic"), "is_synthetic")

    return Report(
        report_id=report_id,
        zone_id=zone_id,
        location=location,
        latitude=latitude,
        longitude=longitude,
        min_people=min_people,
        max_people=max_people,
        children=children,
        elderly=elderly,
        disability=disability,
        timestamp=timestamp,
        is_synthetic=is_synthetic,
    )


def validate_shelter(data: Mapping[str, Any]) -> Shelter:
    """Validate and construct a ``Shelter`` instance.

    Any ``available_beds`` key in ``data`` is ignored so it is always derived
    from ``total_beds - occupied_beds``.
    """
    record = _require_mapping(data, "Shelter")

    shelter_id = _require_non_empty_str(record.get("shelter_id"), "shelter_id")
    name = _require_non_empty_str(record.get("name"), "name")
    latitude, longitude = _require_delhi_coordinates(
        record.get("latitude"), record.get("longitude")
    )

    total_beds = _require_int(record.get("total_beds"), "total_beds")
    occupied_beds = _require_int(record.get("occupied_beds"), "occupied_beds")
    if total_beds < 0:
        raise ValidationError(f"total_beds must be >= 0, got {total_beds}.")
    if occupied_beds < 0 or occupied_beds > total_beds:
        raise ValidationError(
            f"occupied_beds must be between 0 and total_beds ({total_beds}), got {occupied_beds}."
        )

    is_synthetic = _require_bool(record.get("is_synthetic"), "is_synthetic")

    return Shelter(
        shelter_id=shelter_id,
        name=name,
        latitude=latitude,
        longitude=longitude,
        total_beds=total_beds,
        occupied_beds=occupied_beds,
        is_synthetic=is_synthetic,
    )


def validate_team(data: Mapping[str, Any]) -> Team:
    """Validate and construct a ``Team`` instance."""
    record = _require_mapping(data, "Team")

    team_id = _require_non_empty_str(record.get("team_id"), "team_id")
    team_name = _require_non_empty_str(record.get("team_name"), "team_name")

    capacity = _require_int(record.get("capacity"), "capacity")
    if capacity <= 0:
        raise ValidationError(f"capacity must be > 0, got {capacity}.")

    status = _require_non_empty_str(record.get("status"), "status")
    if status not in VALID_TEAM_STATUSES:
        allowed = ", ".join(sorted(VALID_TEAM_STATUSES))
        raise ValidationError(f"status must be one of [{allowed}], got '{status}'.")

    assigned_hotspot = _require_optional_str(
        record.get("assigned_hotspot"), "assigned_hotspot"
    )
    is_synthetic = _require_bool(record.get("is_synthetic"), "is_synthetic")

    return Team(
        team_id=team_id,
        team_name=team_name,
        capacity=capacity,
        status=status,
        assigned_hotspot=assigned_hotspot,
        is_synthetic=is_synthetic,
    )


def validate_nightly_log(data: Mapping[str, Any]) -> NightlyLog:
    """Validate and construct a ``NightlyLog`` instance."""
    record = _require_mapping(data, "NightlyLog")

    log_id = _require_non_empty_str(record.get("log_id"), "log_id")
    zone_id = _require_non_empty_str(record.get("zone_id"), "zone_id")
    log_date = _require_iso_date(record.get("date"), "date")

    cold_severity = _require_number(record.get("cold_severity"), "cold_severity")
    if not (0.0 <= cold_severity <= 1.0):
        raise ValidationError(
            f"cold_severity must be within [0, 1], got {cold_severity}."
        )

    predicted_raw = record.get("predicted_people")
    if predicted_raw is None:
        predicted_people = None
    else:
        predicted_people = _require_number(predicted_raw, "predicted_people")
        if predicted_people < 0:
            raise ValidationError(
                f"predicted_people must be >= 0, got {predicted_people}."
            )

    actual_people = _require_int(record.get("actual_people"), "actual_people")
    if actual_people < 0:
        raise ValidationError(f"actual_people must be >= 0, got {actual_people}.")

    error_raw = record.get("forecast_error")
    if error_raw is None:
        forecast_error = None
    else:
        forecast_error = _require_number(error_raw, "forecast_error")

    is_synthetic = _require_bool(record.get("is_synthetic"), "is_synthetic")

    return NightlyLog(
        log_id=log_id,
        zone_id=zone_id,
        date=log_date,
        cold_severity=cold_severity,
        predicted_people=predicted_people,
        actual_people=actual_people,
        forecast_error=forecast_error,
        is_synthetic=is_synthetic,
    )
