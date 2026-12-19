"""Unit tests for Phase 2 LocalJSONRepository and DynamoDB placeholder."""

import json

import pytest

from backend.database.models import NightlyLog, Report, Shelter, Team
from backend.database.repositories import (
    DynamoDBRepository,
    LocalJSONRepository,
    get_repository,
)
from backend.utils.exceptions import (
    InsufficientCapacityError,
    NotFoundError,
    ValidationError,
)


@pytest.fixture()
def repo(tmp_path):
    return LocalJSONRepository(data_dir=tmp_path)


def test_report_add_get_list_update(repo):
    report = Report(
        report_id="rep_1",
        zone_id="zone_isbt",
        location="ISBT",
        latitude=28.6667,
        longitude=77.2323,
        min_people=5,
        max_people=8,
        children=True,
        elderly=False,
        disability=False,
        timestamp="2026-12-01T19:00:00Z",
        is_synthetic=True,
    )
    repo.add_report(report)

    assert repo.get_report("rep_1") == report
    assert repo.get_report("missing") is None
    assert repo.list_reports() == [report]

    with pytest.raises(ValidationError):
        repo.add_report(report)

    updated = Report(**{**report.to_dict(), "max_people": 12})
    assert repo.update_report(updated) == updated
    assert repo.get_report("rep_1").max_people == 12


def test_team_add_get_list_update(repo):
    team = Team(
        team_id="tm_1",
        team_name="Alpha",
        capacity=10,
        status="available",
        assigned_hotspot=None,
        is_synthetic=True,
    )
    repo.add_team(team)
    assert repo.get_team("tm_1") == team
    assert len(repo.list_teams()) == 1

    assigned = Team(**{**team.to_dict(), "status": "assigned", "assigned_hotspot": "zone_isbt"})
    repo.update_team(assigned)
    assert repo.get_team("tm_1").assigned_hotspot == "zone_isbt"


def test_nightly_log_add_get_list_update(repo):
    log = NightlyLog(
        log_id="log_1",
        zone_id="zone_isbt",
        date="2026-12-01",
        cold_severity=0.65,
        predicted_people=None,
        actual_people=18,
        forecast_error=None,
        is_synthetic=True,
    )
    repo.add_nightly_log(log)
    assert repo.get_nightly_log("log_1") == log
    assert len(repo.list_nightly_logs()) == 1

    updated = NightlyLog(**{**log.to_dict(), "predicted_people": 16.0, "forecast_error": 2.0})
    repo.update_nightly_log(updated)
    assert repo.get_nightly_log("log_1").forecast_error == 2.0


def test_shelter_bed_update_and_capacity_refusal(repo, tmp_path):
    shelter = Shelter(
        shelter_id="sh_1",
        name="Test Shelter",
        latitude=28.66,
        longitude=77.23,
        total_beds=10,
        occupied_beds=8,
        is_synthetic=True,
    )
    repo.add_shelter(shelter)

    # Confirm available_beds is never persisted independently in JSON
    raw_shelters = json.loads((tmp_path / "shelters.json").read_text(encoding="utf-8"))
    assert "available_beds" not in raw_shelters[0]

    # Occupying the last 2 beds succeeds
    full_shelter = repo.update_shelter_beds("sh_1", 2)
    assert full_shelter.occupied_beds == 10
    assert full_shelter.available_beds == 0

    # Occupying 1 more bed must be refused and leave state unchanged
    with pytest.raises(InsufficientCapacityError):
        repo.update_shelter_beds("sh_1", 1)
    assert repo.get_shelter("sh_1").occupied_beds == 10
    assert repo.get_shelter("sh_1").available_beds == 0

    # Releasing beds succeeds
    released = repo.update_shelter_beds("sh_1", -3)
    assert released.occupied_beds == 7
    assert released.available_beds == 3

    # Releasing more than occupied must be refused
    with pytest.raises(InsufficientCapacityError):
        repo.update_shelter_beds("sh_1", -8)
    assert repo.get_shelter("sh_1").occupied_beds == 7

    # Missing shelter raises NotFoundError
    with pytest.raises(NotFoundError):
        repo.update_shelter_beds("sh_missing", 1)


def test_get_repository_defaults_to_local(tmp_path):
    repo = get_repository({"REPOSITORY_BACKEND": "local", "DATA_DIR": str(tmp_path)})
    assert isinstance(repo, LocalJSONRepository)


def test_get_repository_rejects_unknown_backend():
    with pytest.raises(ValidationError):
        get_repository({"REPOSITORY_BACKEND": "sqlite"})
