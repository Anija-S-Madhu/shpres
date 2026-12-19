"""[MOCKED] Unit tests for Bedrock report extraction and POST /api/reports.

NOTE: These tests mock boto3 Bedrock Converse responses and run offline.
They do NOT verify live Bedrock connectivity or model accuracy.
"""

import json
import shutil
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from botocore.exceptions import ClientError

from backend.app import create_app
from backend.config import TestingConfig
from backend.database.repositories import LocalJSONRepository
from backend.services.bedrock_service import extract_report
from backend.services.report_service import ingest_report_text, resolve_zone

LABELS_PATH = Path(__file__).resolve().parent / "data" / "labelled_reports.json"


def _bedrock_reply(text: str, *, inp: int = 80, out: int = 40) -> dict:
    return {
        "output": {"message": {"content": [{"text": text}]}},
        "usage": {"inputTokens": inp, "outputTokens": out},
    }


def test_extract_report_valid_hinglish_mocked():
    client = MagicMock()
    client.converse.return_value = _bedrock_reply(
        json.dumps(
            {
                "location": "AIIMS Flyover",
                "min_people": 10,
                "max_people": 12,
                "children": True,
                "elderly": False,
                "disability": False,
            }
        )
    )

    result = extract_report(
        "AIIMS Flyover ke neeche 10-12 log hain, 2 bachche bhi hain.",
        client=client,
    )
    assert result["needs_manual_review"] is False
    assert result["extracted"]["min_people"] == 10
    assert result["extracted"]["max_people"] == 12
    assert result["extracted"]["children"] is True
    assert result["token_usage"]["total_tokens"] == 120
    assert client.converse.call_args.kwargs["inferenceConfig"]["maxTokens"] == 256


def test_extract_report_rejects_hallucinated_counts_mocked():
    client = MagicMock()
    client.converse.return_value = _bedrock_reply(
        json.dumps(
            {
                "location": "ISBT",
                "min_people": 15,  # NOT in source text!
                "max_people": 20,  # NOT in source text!
                "children": False,
                "elderly": False,
                "disability": False,
            }
        )
    )

    result = extract_report("ISBT ke paas 10-12 log hain.", client=client)
    assert result["needs_manual_review"] is True
    assert result["extracted"] is None
    assert "do not appear" in result["reason"]


def test_extract_report_handles_invalid_json_and_api_error_mocked():
    bad_json_client = MagicMock()
    bad_json_client.converse.return_value = _bedrock_reply("not json at all")
    res1 = extract_report("ISBT 5 log", client=bad_json_client)
    assert res1["needs_manual_review"] is True

    error_client = MagicMock()
    error_client.converse.side_effect = ClientError(
        {"Error": {"Code": "ThrottlingException", "Message": "rate limit"}},
        "Converse",
    )
    res2 = extract_report("ISBT 5 log", client=error_client)
    assert res2["needs_manual_review"] is True


def test_resolve_zone_and_unknown_location_review_flag(tmp_path):
    assert resolve_zone("Purani Dilli station")["zone_id"] == "zone_old_delhi_station"
    assert resolve_zone("Unknown Sector 99") is None

    client = MagicMock()
    client.converse.return_value = _bedrock_reply(
        json.dumps(
            {
                "location": "Unknown Sector 99",
                "min_people": 8,
                "max_people": 10,
                "children": False,
                "elderly": False,
                "disability": False,
            }
        )
    )
    repo = LocalJSONRepository(data_dir=tmp_path)
    result = ingest_report_text(
        "Unknown Sector 99 has 8-10 people",
        bedrock_client=client,
        repository=repo,
        is_synthetic=True,
    )
    assert result["needs_manual_review"] is True
    assert "unknown_location" in result["reason"]
    assert repo.list_reports() == []


def test_post_api_reports_accepted_and_manual_review_mocked(tmp_path):
    data_copy = tmp_path / "data"
    data_copy.mkdir()
    for name in ("reports.json", "shelters.json", "teams.json", "nightly_logs.json"):
        shutil.copy(Path(__file__).resolve().parents[1] / "data" / "synthetic" / name, data_copy / name)

    class IsolatedCfg(TestingConfig):
        DATA_DIR = str(data_copy)
        REPOSITORY_BACKEND = "local"
        BEDROCK_ENABLED = True

    app = create_app(IsolatedCfg)
    with app.test_client() as client:
        with patch(
            "backend.services.report_service.extract_report",
            return_value={
                "status": "ok",
                "needs_manual_review": False,
                "reason": None,
                "extracted": {
                    "location": "ISBT",
                    "min_people": 6,
                    "max_people": 8,
                    "children": True,
                    "elderly": False,
                    "disability": False,
                },
                "token_usage": {"input_tokens": 50, "output_tokens": 25, "total_tokens": 75},
            },
        ):
            resp = client.post(
                "/api/reports",
                json={"text": "ISBT 6-8 log, 1 bachcha", "is_synthetic": True},
            )
        assert resp.status_code == 201
        assert resp.get_json()["needs_manual_review"] is False

        with patch(
            "backend.services.report_service.extract_report",
            return_value={
                "status": "needs_manual_review",
                "needs_manual_review": True,
                "reason": "no counts found",
                "extracted": None,
                "token_usage": {"input_tokens": 50, "output_tokens": 10, "total_tokens": 60},
            },
        ):
            review_resp = client.post("/api/reports", json={"text": "Several people near ISBT"})
        assert review_resp.status_code == 422
        assert review_resp.get_json()["needs_manual_review"] is True


def test_labelled_reports_dataset_has_30_items():
    items = json.loads(LABELS_PATH.read_text(encoding="utf-8"))
    assert len(items) == 30
    assert any(item["language"] == "hinglish" for item in items)
    assert any(item["language"] == "english" for item in items)
    assert any(item["ambiguous"] is True for item in items)
