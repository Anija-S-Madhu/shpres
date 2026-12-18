"""Unit tests for Phase 2 schema validators."""

import pytest

from backend.utils.exceptions import ValidationError
from backend.utils.validators import (
    validate_nightly_log,
    validate_report,
    validate_shelter,
    validate_team,
)


def _valid_report() -> dict:
    return {
        "report_id": "rep_0001",
        "zone_id": "zone_kashmere_gate",
        "location": "Kashmere Gate",
        "latitude": 28.6675,
        "longitude": 77.2282,
        "min_people": 10,
        "max_people": 15,
        "children": False,
        "elderly": True,
        "disability": False,
        "timestamp": "2026-12-01T18:30:00Z",
        "is_synthetic": True,
    }


def _valid_shelter() -> dict:
    return {
        "shelter_id": "sh_01",
        "name": "Test Night Shelter",
        "latitude": 28.65,
        "longitude": 77.23,
        "total_beds": 50,
        "occupied_beds": 30,
        "is_synthetic": True,
    }


def _valid_team() -> dict:
    return {
        "team_id": "tm_01",
        "team_name": "Alpha Outreach",
        "capacity": 10,
        "status": "available",
        "assigned_hotspot": None,
        "is_synthetic": True,
    }


def _valid_log() -> dict:
    return {
        "log_id": "log_0001",
        "zone_id": "zone_isbt",
        "date": "2026-12-01",
        "cold_severity": 0.72,
        "predicted_people": 20.5,
        "actual_people": 22,
        "forecast_error": 1.5,
        "is_synthetic": True,
    }


# --- Report tests ---
def test_validate_report_valid():
    report = validate_report(_valid_report())
    assert report.report_id == "rep_0001"
    assert report.min_people == 10
    assert report.max_people == 15
    assert report.elderly is True


@pytest.mark.parametrize("bad_min", [-1, -10, True, "5", 2.5])
def test_validate_report_invalid_min_people(bad_min):
    data = _valid_report()
    data["min_people"] = bad_min
    with pytest.raises(ValidationError):
        validate_report(data)


def test_validate_report_max_less_than_min():
    data = _valid_report()
    data["min_people"] = 12
    data["max_people"] = 8
    with pytest.raises(ValidationError):
        validate_report(data)


@pytest.mark.parametrize(
    "lat,lon",
    [
        (28.39, 77.22),
        (28.91, 77.22),
        (28.65, 76.79),
        (28.65, 77.41),
        (19.07, 72.87),  # Mumbai
    ],
)
def test_validate_report_coords_outside_delhi(lat, lon):
    data = _valid_report()
    data["latitude"] = lat
    data["longitude"] = lon
    with pytest.raises(ValidationError):
        validate_report(data)


@pytest.mark.parametrize("bad_ts", ["not-a-timestamp", "2026-12-01", "", "2026-13-40T99:00:00Z"])
def test_validate_report_invalid_timestamp(bad_ts):
    data = _valid_report()
    data["timestamp"] = bad_ts
    with pytest.raises(ValidationError):
        validate_report(data)


@pytest.mark.parametrize("field", ["children", "elderly", "disability", "is_synthetic"])
@pytest.mark.parametrize("bad_bool", [1, 0, "true", "false", None])
def test_validate_report_rejects_non_real_booleans(field, bad_bool):
    data = _valid_report()
    data[field] = bad_bool
    with pytest.raises(ValidationError):
        validate_report(data)


# --- Shelter tests ---
def test_validate_shelter_valid_and_derives_available_beds():
    data = _valid_shelter()
    data["available_beds"] = 999  # Must be ignored in favor of total - occupied
    shelter = validate_shelter(data)
    assert shelter.available_beds == 20
    assert "available_beds" not in shelter.to_dict()
    assert shelter.to_dict(include_derived=True)["available_beds"] == 20


@pytest.mark.parametrize("occupied", [-1, 51, 100])
def test_validate_shelter_invalid_occupied_beds(occupied):
    data = _valid_shelter()
    data["occupied_beds"] = occupied
    with pytest.raises(ValidationError):
        validate_shelter(data)


def test_validate_shelter_negative_total_beds():
    data = _valid_shelter()
    data["total_beds"] = -5
    data["occupied_beds"] = 0
    with pytest.raises(ValidationError):
        validate_shelter(data)


def test_validate_shelter_coords_outside_delhi():
    data = _valid_shelter()
    data["latitude"] = 29.0
    with pytest.raises(ValidationError):
        validate_shelter(data)


def test_validate_shelter_rejects_non_real_bool():
    data = _valid_shelter()
    data["is_synthetic"] = 1
    with pytest.raises(ValidationError):
        validate_shelter(data)


# --- Team tests ---
@pytest.mark.parametrize("status", ["available", "assigned", "offline"])
def test_validate_team_valid(status):
    data = _valid_team()
    data["status"] = status
    team = validate_team(data)
    assert team.status == status


@pytest.mark.parametrize("bad_capacity", [0, -3, False, "10"])
def test_validate_team_invalid_capacity(bad_capacity):
    data = _valid_team()
    data["capacity"] = bad_capacity
    with pytest.raises(ValidationError):
        validate_team(data)


def test_validate_team_invalid_status():
    data = _valid_team()
    data["status"] = "busy"
    with pytest.raises(ValidationError):
        validate_team(data)


def test_validate_team_rejects_non_real_bool():
    data = _valid_team()
    data["is_synthetic"] = "true"
    with pytest.raises(ValidationError):
        validate_team(data)


# --- NightlyLog tests ---
def test_validate_nightly_log_valid_with_and_without_forecast():
    log = validate_nightly_log(_valid_log())
    assert log.cold_severity == 0.72
    assert log.predicted_people == 20.5

    no_forecast = _valid_log()
    no_forecast["predicted_people"] = None
    no_forecast["forecast_error"] = None
    parsed = validate_nightly_log(no_forecast)
    assert parsed.predicted_people is None
    assert parsed.forecast_error is None


@pytest.mark.parametrize("bad_severity", [-0.01, 1.01, 2, True, float("nan"), "0.5"])
def test_validate_nightly_log_invalid_cold_severity(bad_severity):
    data = _valid_log()
    data["cold_severity"] = bad_severity
    with pytest.raises(ValidationError):
        validate_nightly_log(data)


def test_validate_nightly_log_invalid_date():
    data = _valid_log()
    data["date"] = "01-12-2026"
    with pytest.raises(ValidationError):
        validate_nightly_log(data)


def test_validate_nightly_log_rejects_non_real_bool():
    data = _valid_log()
    data["is_synthetic"] = 0
    with pytest.raises(ValidationError):
        validate_nightly_log(data)
