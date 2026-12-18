"""Tests for Module D: 30-night synthetic strategy simulation."""

from backend.ml.simulation import run_simulation


def test_simulation_runs_cleanly_with_zero_violations():
    report = run_simulation()
    assert report["data_label"] == "SYNTHETIC"
    assert len(report["strategies"]) == 3

    names = [s["strategy"] for s in report["strategies"]]
    assert names == ["last_night_locations", "forecast_driven", "oracle"]

    for row in report["strategies"]:
        assert row["shelter_capacity_violations"] == 0
        assert row["assignment_feasibility"] == 1.0
        assert row["total_people_reached"] > 0
        assert row["total_team_hours"] > 0
