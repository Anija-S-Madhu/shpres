"""Integration tests for Module C: resources, dispatch, observations, and analytics APIs."""

import shutil
from pathlib import Path

import pytest

from backend.app import create_app
from backend.config import TestingConfig

SYNTHETIC_DIR = Path(__file__).resolve().parents[1] / "data" / "synthetic"


@pytest.fixture()
def isolated_client(tmp_path):
    # Copy synthetic JSON into tmp_path so tests never mutate committed data files.
    data_copy = tmp_path / "data"
    data_copy.mkdir()
    for name in ("reports.json", "shelters.json", "teams.json", "nightly_logs.json"):
        shutil.copy(SYNTHETIC_DIR / name, data_copy / name)

    class IsolatedTestConfig(TestingConfig):
        DATA_DIR = str(data_copy)
        DISPATCH_PLAN_PATH = str(tmp_path / "dispatch_plan.json")

    app = create_app(IsolatedTestConfig)
    with app.test_client() as client:
        yield client


def test_shelters_and_teams_endpoints(isolated_client):
    sh_resp = isolated_client.get("/api/shelters")
    assert sh_resp.status_code == 200
    sh_data = sh_resp.get_json()
    assert sh_data["count"] == 6
    assert all("available_beds" in s for s in sh_data["shelters"])

    tm_resp = isolated_client.get("/api/teams")
    assert tm_resp.status_code == 200
    assert tm_resp.get_json()["count"] == 5


def test_shelter_bed_update_refuses_below_zero(isolated_client):
    # sh_sarai_kale_khan starts full (65/65 -> 0 available)
    refused = isolated_client.post(
        "/api/shelters/update",
        json={"shelter_id": "sh_sarai_kale_khan", "bed_delta": 1},
    )
    assert refused.status_code == 409
    assert refused.get_json()["status"] == "error"

    ok = isolated_client.post(
        "/api/shelters/update",
        json={"shelter_id": "sh_yamuna_pushta", "bed_delta": 2},
    )
    assert ok.status_code == 200
    assert ok.get_json()["shelter"]["occupied_beds"] == 60
    assert ok.get_json()["shelter"]["available_beds"] == 20

    bad = isolated_client.post("/api/shelters/update", json={"shelter_id": "x"})
    assert bad.status_code == 400


def test_full_dispatch_flow_plan_approve_reroute_observe_analytics(isolated_client):
    # 1. Plan (must be proposed, not approved)
    plan_resp = isolated_client.post("/api/dispatch/plan", json={"simulate_temp_c": 3})
    assert plan_resp.status_code == 201
    plan = plan_resp.get_json()["plan"]
    assert plan["status"] == "proposed"
    assert plan["simulated_scenario"] is True
    assert len(plan["assignments"]) > 0

    # 2. Approve (explicit human approval)
    approve_resp = isolated_client.post(
        "/api/dispatch/approve", json={"plan_id": plan["plan_id"]}
    )
    assert approve_resp.status_code == 200
    approved = approve_resp.get_json()["plan"]
    assert approved["status"] == "approved"
    assert all(a["status"] == "approved" for a in approved["assignments"])

    # Double-approve rejected
    again = isolated_client.post("/api/dispatch/approve")
    assert again.status_code == 409

    # Verify assigned teams updated in repository
    teams = isolated_client.get("/api/teams").get_json()["teams"]
    assigned_ids = {t["team_id"] for t in teams if t["status"] == "assigned"}
    for tid in approved["approved_teams"]:
        assert tid in assigned_ids

    # 3. Make one used shelter full and reroute
    target_shelter = approved["assignments"][0]["shelter_id"]
    shelters = isolated_client.get("/api/shelters").get_json()["shelters"]
    free_beds = next(s["available_beds"] for s in shelters if s["shelter_id"] == target_shelter)
    fill_resp = isolated_client.post(
        "/api/shelters/update",
        json={"shelter_id": target_shelter, "bed_delta": free_beds},
    )
    assert fill_resp.status_code == 200

    reroute_resp = isolated_client.post(
        "/api/dispatch/reroute", json={"shelter_id": target_shelter}
    )
    assert reroute_resp.status_code == 200
    rerouted = reroute_resp.get_json()["plan"]
    assert all(a["shelter_id"] != target_shelter for a in rerouted["assignments"])
    assert len(rerouted["changes"]) >= 1

    # 4. Submit observation (learning loop)
    obs_resp = isolated_client.post(
        "/api/observations",
        json={
            "zone_id": "zone_kashmere_gate",
            "cold_severity": 0.6923,
            "actual_people": 29,
            "date": "2026-12-18",
            "is_synthetic": True,
        },
    )
    assert obs_resp.status_code == 201
    obs = obs_resp.get_json()["observation"]
    assert obs["forecast_error"] == pytest.approx(29 - obs["predicted_people"])

    # 5. Analytics endpoint (labelled synthetic)
    analytics_resp = isolated_client.get("/api/analytics")
    assert analytics_resp.status_code == 200
    analytics = analytics_resp.get_json()["analytics"]
    assert analytics["data_label"] == "SYNTHETIC"
    assert analytics["model_mae"] > 0
