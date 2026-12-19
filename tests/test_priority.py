"""Tests for Module C: explainable priority scoring and ML core API endpoints."""

import pytest

from backend.app import create_app
from backend.config import TestingConfig
from backend.ml.priority import rank_hotspots, score_hotspot


def test_hand_computed_priority_score():
    # Default weights: children=0.40, elderly=0.30, disability=0.35
    # V = 1 + 0.40 + 0.30 = 1.70
    # C = 0.5, P = 10, T = 9 -> (0.5 * 10 * 1.70) / (1 + 9) = 0.85
    hs = {
        "hotspot_id": "hs_1",
        "zone_id": "z1",
        "location": "Test",
        "latitude": 28.65,
        "longitude": 77.22,
        "expected_people": 10.0,
        "children": True,
        "elderly": True,
        "disability": False,
        "confidence": "high",
        "is_synthetic": True,
    }
    scored = score_hotspot(hs, cold_severity=0.5, travel_minutes=9.0)
    assert scored["components"]["C"] == 0.5
    assert scored["components"]["P"] == 10.0
    assert scored["components"]["V"] == pytest.approx(1.7)
    assert scored["components"]["T_effective_minutes"] == 9.0
    assert scored["components"]["T_capped"] is False
    assert scored["priority_score"] == pytest.approx(0.85)
    assert scored["has_vulnerability"] is True
    assert scored["uncertain"] is False
    assert scored["low_confidence"] is False


def test_travel_time_cap_applies():
    hs = {
        "hotspot_id": "hs_far",
        "expected_people": 10.0,
        "children": False,
        "elderly": False,
        "disability": False,
        "confidence": "medium",
    }
    at_cap = score_hotspot(hs, cold_severity=0.6, travel_minutes=60.0)
    beyond_cap = score_hotspot(hs, cold_severity=0.6, travel_minutes=180.0)

    assert at_cap["components"]["T_capped"] is False
    assert beyond_cap["components"]["T_capped"] is True
    assert beyond_cap["components"]["T_effective_minutes"] == 60.0
    assert beyond_cap["priority_score"] == at_cap["priority_score"]


def test_vulnerable_hotspot_not_buried_by_travel_time():
    hotspots = [
        {
            "hotspot_id": "hs_non_vuln_close",
            "expected_people": 12.0,
            "children": False,
            "elderly": False,
            "disability": False,
            "confidence": "high",
        },
        {
            "hotspot_id": "hs_vuln_far",
            "expected_people": 11.0,  # Similar size (8.3% diff <= 25%)
            "children": True,
            "elderly": False,
            "disability": False,
            "confidence": "low",
        },
    ]
    ranked = rank_hotspots(
        hotspots,
        cold_severity=0.7,
        travel_times_minutes={"hs_non_vuln_close": 2.0, "hs_vuln_far": 55.0},
    )

    assert ranked[0]["hotspot_id"] == "hs_vuln_far"
    assert ranked[0]["rank"] == 1
    assert ranked[0]["rank_adjusted"] is True
    assert ranked[0]["low_confidence"] is True  # Never hidden
    assert ranked[1]["hotspot_id"] == "hs_non_vuln_close"
    assert ranked[1]["rank"] == 2


def test_missing_vulnerability_flags_marked_uncertain_with_partial_weight():
    # Unknown children=None -> 0.5 * 0.40 = 0.20, elderly=None -> 0.5 * 0.30 = 0.15
    # disability=False -> 0.0 => V = 1 + 0.20 + 0.15 = 1.35
    hs = {
        "hotspot_id": "hs_unknown",
        "expected_people": 10.0,
        "children": None,
        "elderly": None,
        "disability": False,
        "confidence": "low",
    }
    scored = score_hotspot(hs, cold_severity=0.5, travel_minutes=10.0)
    assert scored["uncertain"] is True
    assert scored["unknown_flags"] == ["children", "elderly"]
    assert scored["components"]["V"] == pytest.approx(1.35)
    assert scored["low_confidence"] is True


def test_ranking_order_standard():
    hotspots = [
        {"hotspot_id": "small", "expected_people": 5.0, "children": False, "elderly": False, "disability": False, "confidence": "high"},
        {"hotspot_id": "large", "expected_people": 25.0, "children": False, "elderly": False, "disability": False, "confidence": "high"},
    ]
    ranked = rank_hotspots(hotspots, cold_severity=0.5, default_travel_minutes=10.0)
    assert [h["hotspot_id"] for h in ranked] == ["large", "small"]
    assert ranked[0]["rank"] == 1
    assert ranked[1]["rank"] == 2


# --- ML Core endpoint smoke tests ---
@pytest.fixture()
def client():
    app = create_app(TestingConfig)
    with app.test_client() as test_client:
        yield test_client


def test_api_hotspots_endpoint(client):
    resp = client.get("/api/hotspots")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "success"
    assert data["is_synthetic"] is True
    assert data["hotspot_count"] == len(data["hotspots"])
    assert data["hotspot_count"] > 0

    bad = client.get("/api/hotspots?eps_m=-10")
    assert bad.status_code == 400


def test_api_forecast_simulated_endpoint(client):
    resp = client.get("/api/forecast?simulate_temp_c=3")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "success"
    assert data["simulated_scenario"] is True
    assert data["is_synthetic"] is True
    assert len(data["forecasts"]) == 8

    bad = client.get("/api/forecast?simulate_temp_c=abc")
    assert bad.status_code == 400


def test_api_priority_simulated_endpoint(client):
    resp = client.get("/api/priority?simulate_temp_c=3")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "success"
    assert data["simulated_scenario"] is True
    assert data["travel_time_unit"] == "minutes"
    assert data["is_synthetic"] is True
    assert len(data["ranked_hotspots"]) > 0
    assert data["ranked_hotspots"][0]["rank"] == 1
    assert all(item["source"] in ("reports", "forecast_only") for item in data["ranked_hotspots"])

    bad = client.get("/api/priority?simulate_temp_c=999")
    assert bad.status_code == 400


def test_api_priority_adds_forecast_only_hotspots_for_unreported_zones(tmp_path):
    import json
    import shutil
    from pathlib import Path

    data_copy = tmp_path / "data"
    data_copy.mkdir()
    src = Path(__file__).resolve().parents[1] / "data" / "synthetic"
    for name in ("shelters.json", "teams.json", "nightly_logs.json"):
        shutil.copy(src / name, data_copy / name)

    # Drop ALL reports for zone_nizamuddin on the latest night (2026-12-17).
    reports = json.loads((src / "reports.json").read_text(encoding="utf-8"))
    filtered = [
        r for r in reports
        if not (r["zone_id"] == "zone_nizamuddin" and r["timestamp"].startswith("2026-12-17"))
    ]
    (data_copy / "reports.json").write_text(json.dumps(filtered), encoding="utf-8")

    class IsolatedCfg(TestingConfig):
        DATA_DIR = str(data_copy)

    app = create_app(IsolatedCfg)
    with app.test_client() as test_client:
        resp = test_client.get("/api/priority?simulate_temp_c=3&night=2026-12-17")

    assert resp.status_code == 200
    data = resp.get_json()
    assert data["forecast_only_count"] == 1
    assert data["report_hotspot_count"] >= 1

    fc_items = [h for h in data["ranked_hotspots"] if h["source"] == "forecast_only"]
    assert len(fc_items) == 1
    item = fc_items[0]
    assert item["zone_id"] == "zone_nizamuddin"
    assert item["confidence"] == "low"
    assert item["low_confidence"] is True
    assert item["uncertain"] is True
    assert item["unknown_flags"] == ["children", "elderly", "disability"]
    assert item["lower_80"] <= item["components"]["P"] <= item["upper_80"]
    assert item["components"]["V"] > 1.0  # Partial unknown vulnerability weight applied

    report_items = [h for h in data["ranked_hotspots"] if h["source"] == "reports"]
    assert len(report_items) >= 1
