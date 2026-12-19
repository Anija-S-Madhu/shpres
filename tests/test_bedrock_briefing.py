"""[MOCKED] Unit tests for Bedrock team briefings and numeric verification guard.

NOTE: These tests mock boto3 Bedrock Converse responses and run offline.
They do NOT verify live Bedrock connectivity or wording quality.
"""

import shutil
from pathlib import Path
from unittest.mock import MagicMock

from backend.app import create_app
from backend.config import TestingConfig
from backend.services.bedrock_service import generate_briefing


def _sample_assignment() -> dict:
    return {
        "assignment_id": "asgn_001",
        "team_id": "tm_north_1",
        "team_name": "North Outreach Alpha",
        "hotspot_id": "hs_2026-12-17_001",
        "hotspot_location": {"latitude": 28.6675, "longitude": 77.2282, "name": "Kashmere Gate"},
        "shelter_id": "sh_yamuna_pushta",
        "shelter_name": "Yamuna Pushta Night Shelter",
        "people_to_help": 12,
        "travel_to_hotspot_min": 20.5,
        "travel_hotspot_to_shelter_min": 4.2,
        "reasons": ["priority_rank=1"],
    }


def _reply(text: str) -> dict:
    return {
        "output": {"message": {"content": [{"text": text}]}},
        "usage": {"inputTokens": 90, "outputTokens": 45},
    }


def test_generate_briefing_valid_numbers_uses_bedrock_mocked():
    client = MagicMock()
    client.converse.return_value = _reply(
        "North Outreach Alpha, head to Kashmere Gate (about 20.5 minutes away) to assist "
        "12 people. Bring them to Yamuna Pushta Night Shelter (4.2 minutes from the hotspot)."
    )

    result = generate_briefing(_sample_assignment(), client=client)
    assert result["source"] == "bedrock"
    assert result["fallback_reason"] is None
    assert result["token_usage"]["total_tokens"] == 135
    assert client.converse.call_args.kwargs["inferenceConfig"]["maxTokens"] == 160


def test_generate_briefing_mismatched_number_falls_back_to_template_mocked():
    client = MagicMock()
    client.converse.return_value = _reply(
        "North Outreach Alpha, assist 15 people at Kashmere Gate and take them to "
        "Yamuna Pushta Night Shelter in 4.2 minutes."
    )

    result = generate_briefing(_sample_assignment(), client=client)
    assert result["source"] == "template"
    assert "unverified_numbers: 15" in result["fallback_reason"]
    assert "12 people" in result["text"]


def test_generate_briefing_error_falls_back_to_template_mocked():
    client = MagicMock()
    client.converse.side_effect = OSError("network disabled")

    result = generate_briefing(_sample_assignment(), client=client)
    assert result["source"] == "template"
    assert "bedrock_error" in result["fallback_reason"]
    assert "12 people" in result["text"]


def test_dispatch_plan_includes_briefing_field_local_mode(tmp_path):
    data_copy = tmp_path / "data"
    data_copy.mkdir()
    for name in ("reports.json", "shelters.json", "teams.json", "nightly_logs.json"):
        shutil.copy(Path(__file__).resolve().parents[1] / "data" / "synthetic" / name, data_copy / name)

    class IsolatedCfg(TestingConfig):
        DATA_DIR = str(data_copy)
        DISPATCH_PLAN_PATH = str(tmp_path / "plan.json")
        REPOSITORY_BACKEND = "local"

    app = create_app(IsolatedCfg)
    with app.test_client() as client:
        resp = client.post("/api/dispatch/plan", json={"simulate_temp_c": 3})

    assert resp.status_code == 201
    briefing = resp.get_json()["plan"]["briefing"]
    assert briefing["source"] == "template"
    assert isinstance(briefing["text"], str) and len(briefing["text"]) > 20
