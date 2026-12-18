"""Tests for Module B: nearest-neighbor capacity-constrained routing heuristic."""

from backend.database.models import Shelter, Team
from backend.ml.routing import create_dispatch_plan, reroute


def _hotspot(hid: str, rank: int, lat: float, lon: float, people: float) -> dict:
    return {
        "hotspot_id": hid,
        "zone_id": f"zone_{hid}",
        "location": hid,
        "rank": rank,
        "latitude": lat,
        "longitude": lon,
        "expected_people": people,
    }


def _team(tid: str, cap: int, status: str = "available") -> Team:
    return Team(tid, f"Team {tid}", cap, status, None, True)


def _shelter(sid: str, lat: float, lon: float, total: int, occupied: int) -> Shelter:
    return Shelter(sid, f"Shelter {sid}", lat, lon, total, occupied, True)


def test_higher_priority_served_first_and_status_proposed():
    hotspots = [
        _hotspot("hs_high", 1, 28.66, 77.23, 8),
        _hotspot("hs_low", 2, 28.62, 77.21, 8),
    ]
    teams = [_team("t1", 10, "available")]
    shelters = [_shelter("s1", 28.661, 77.231, 20, 0)]

    plan = create_dispatch_plan(hotspots, teams, shelters)
    assert plan["status"] == "proposed"
    assert "heuristic" in plan["algorithm"].lower()
    assert len(plan["assignments"]) == 2
    assert plan["assignments"][0]["hotspot_id"] == "hs_high"
    assert plan["assignments"][0]["status"] == "proposed"
    assert plan["assignments"][0]["people_to_help"] == 8
    # Remaining 2 capacity of team t1 serves hs_low; 6 remain unassigned.
    assert plan["assignments"][1]["hotspot_id"] == "hs_low"
    assert plan["assignments"][1]["people_to_help"] == 2
    assert plan["unassigned_hotspots"][0]["hotspot_id"] == "hs_low"
    assert plan["unassigned_hotspots"][0]["unsheltered_remaining"] == 6
    assert plan["unassigned_hotspots"][0]["reason"] == "team_capacity_limit"


def test_no_double_booking_and_capacity_never_exceeded():
    # Two teams, each wants 6 people, but nearest shelter only has 8 free beds.
    hotspots = [
        _hotspot("hs_1", 1, 28.66, 77.23, 6),
        _hotspot("hs_2", 2, 28.66, 77.23, 6),
    ]
    teams = [_team("t1", 6), _team("t2", 6)]
    shelters = [
        _shelter("s_near", 28.661, 77.231, 10, 2),   # 8 free beds
        _shelter("s_far", 28.60, 77.21, 10, 0),      # 10 free beds
    ]

    plan = create_dispatch_plan(hotspots, teams, shelters)
    assert plan["shelter_beds_reserved"]["s_near"] <= 8
    assert plan["shelter_beds_reserved"]["s_far"] <= 10
    assert plan["total_people_assigned"] == 12
    assert plan["unsheltered_remaining"] == 0


def test_not_enough_beds_splits_and_marks_unsheltered():
    hotspots = [_hotspot("hs_1", 1, 28.66, 77.23, 10)]
    teams = [_team("t1", 12)]
    shelters = [
        _shelter("s1", 28.661, 77.231, 5, 1),  # 4 free
        _shelter("s2", 28.665, 77.235, 3, 0),  # 3 free
    ]

    plan = create_dispatch_plan(hotspots, teams, shelters)
    assert plan["total_people_assigned"] == 7
    assert plan["unsheltered_remaining"] == 3
    assert any("split_across_shelters" in a["reasons"] for a in plan["assignments"])
    assert any(u["reason"] == "insufficient_shelter_beds" for u in plan["unassigned_hotspots"])


def test_no_available_shelters():
    hotspots = [_hotspot("hs_1", 1, 28.66, 77.23, 5)]
    teams = [_team("t1", 10)]
    shelters = [_shelter("s_full", 28.661, 77.231, 10, 10)]  # 0 free

    plan = create_dispatch_plan(hotspots, teams, shelters)
    assert plan["assignments"] == []
    assert plan["unsheltered_remaining"] == 5
    assert plan["unassigned_hotspots"][0]["reason"] == "no_available_shelters"


def test_offline_and_assigned_teams_excluded():
    hotspots = [_hotspot("hs_1", 1, 28.66, 77.23, 5)]
    teams = [_team("t_off", 10, "offline"), _team("t_busy", 10, "assigned")]
    shelters = [_shelter("s1", 28.661, 77.231, 20, 0)]

    plan = create_dispatch_plan(hotspots, teams, shelters)
    assert plan["assignments"] == []
    assert plan["unsheltered_remaining"] == 5


def test_reroute_reassigns_only_affected_assignments():
    hotspots = [
        _hotspot("hs_1", 1, 28.66, 77.23, 5),
        _hotspot("hs_2", 2, 28.58, 77.25, 4),
    ]
    teams = [_team("t1", 10), _team("t2", 10)]
    shelters = [
        _shelter("s_north", 28.661, 77.231, 20, 0),
        _shelter("s_south", 28.581, 77.251, 20, 0),
        _shelter("s_backup", 28.62, 77.22, 20, 0),
    ]

    initial = create_dispatch_plan(hotspots, teams, shelters)
    unaffected_before = [a for a in initial["assignments"] if a["shelter_id"] != "s_north"]
    assert len(unaffected_before) == 1

    # s_north becomes full -> reroute hs_1 away from s_north without touching hs_2.
    rerouted = reroute(initial, "s_north", shelters)
    assert all(a["shelter_id"] != "s_north" for a in rerouted["assignments"])
    assert unaffected_before[0] in rerouted["assignments"]
    assert len(rerouted["changes"]) >= 1
    assert rerouted["changes"][0]["old_shelter_id"] == "s_north"
    assert rerouted["changes"][0]["new_shelter_id"] != "s_north"
    assert rerouted["total_people_assigned"] == 9
    assert rerouted["unsheltered_remaining"] == 0
