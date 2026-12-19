"""Unit tests for the deterministic rule-based report parser (NOT AI)."""

import shutil
from pathlib import Path
from unittest.mock import patch

from backend.app import create_app
from backend.config import TestingConfig
from backend.services.report_parser import parse_report_rule_based
from backend.services.report_service import ingest_report_text, resolve_zone


def test_hinglish_range_and_children():
    res = parse_report_rule_based("AIIMS Flyover ke neeche 10-12 log hain, 2 bachche bhi hain.")
    assert res["extraction_method"] == "rule_based"
    assert res["needs_manual_review"] is False
    ex = res["extracted"]
    assert ex["min_people"] == 10
    assert ex["max_people"] == 12
    assert ex["children"] is True
    assert ex["elderly"] is False
    assert ex["disability"] is False


def test_hindi_se_and_english_to_and_lagbhag_and_about():
    r1 = parse_report_rule_based("Purani Dilli station ke bahar 10 se 14 log hain.")
    assert (r1["extracted"]["min_people"], r1["extracted"]["max_people"]) == (10, 14)

    r2 = parse_report_rule_based("6 to 8 people near Kashmere Gate metro.")
    assert (r2["extracted"]["min_people"], r2["extracted"]["max_people"]) == (6, 8)

    r3 = parse_report_rule_based("lagbhag 9 log hain ISBT par.")
    assert (r3["extracted"]["min_people"], r3["extracted"]["max_people"]) == (9, 9)

    r4 = parse_report_rule_based("about 7 people near Nizamuddin.")
    assert (r4["extracted"]["min_people"], r4["extracted"]["max_people"]) == (7, 7)


def test_flag_variants_and_negations():
    r1 = parse_report_rule_based("ISBT par 12 log, bacche, buzurg aur viklang vyakti hain.")
    assert r1["extracted"]["children"] is True
    assert r1["extracted"]["elderly"] is True
    assert r1["extracted"]["disability"] is True

    r2 = parse_report_rule_based("Old Delhi station ke bahar 15 log hain, koi bachcha nahi, koi divyang nahi.")
    assert r2["extracted"]["children"] is False
    assert r2["extracted"]["elderly"] is False  # "Old Delhi" must not trigger elderly!
    assert r2["extracted"]["disability"] is False

    r3 = parse_report_rule_based("Anand Vihar 5 people, baby and wheelchair user present.")
    assert r3["extracted"]["children"] is True
    assert r3["extracted"]["disability"] is True


def test_longest_alias_zone_lookup():
    assert resolve_zone("Anand Vihar ISBT ke samne")["zone_id"] == "zone_anand_vihar"
    assert resolve_zone("Purani Dilli station")["zone_id"] == "zone_old_delhi_station"
    assert resolve_zone("SKK crossing")["zone_id"] == "zone_sarai_kale_khan"
    assert resolve_zone("CP outer circle")["zone_id"] == "zone_connaught_place"
    assert resolve_zone("Dwarka sector 10") is None


def test_missing_or_ambiguous_count_flags_manual_review():
    missing = parse_report_rule_based("Several people huddled near ISBT tonight.")
    assert missing["needs_manual_review"] is True
    assert "missing_people_count" in missing["reason"]

    reversed_range = parse_report_rule_based("ISBT par 12-8 log hain.")
    assert reversed_range["needs_manual_review"] is True
    assert "ambiguous_people_count" in reversed_range["reason"]

    multi_range = parse_report_rule_based("ISBT par 5-7 ya 10-12 log hain.")
    assert multi_range["needs_manual_review"] is True
    assert "ambiguous_people_count" in multi_range["reason"]


def test_no_bedrock_client_created_when_disabled(tmp_path):
    data_copy = tmp_path / "data"
    data_copy.mkdir()
    src = Path(__file__).resolve().parents[1] / "data" / "synthetic"
    for name in ("reports.json", "shelters.json", "teams.json", "nightly_logs.json"):
        shutil.copy(src / name, data_copy / name)

    class OfflineCfg(TestingConfig):
        DATA_DIR = str(data_copy)
        DISPATCH_PLAN_PATH = str(tmp_path / "plan.json")
        REPOSITORY_BACKEND = "local"
        BEDROCK_ENABLED = False

    with patch("boto3.client") as mock_boto:
        app = create_app(OfflineCfg)
        with app.test_client() as client:
            rep = client.post(
                "/api/reports",
                json={
                    "text": "AIIMS Flyover ke neeche 10-12 log hain, 2 bachche bhi hain.",
                    "is_synthetic": True,
                },
            )
            assert rep.status_code == 201
            body = rep.get_json()
            assert body["extraction_method"] == "rule_based"
            assert body["needs_manual_review"] is False
            assert body["report"]["zone_id"] == "zone_aiims_flyover"

            unk = client.post(
                "/api/reports",
                json={"text": "Dwarka sector 10 metro ke bahar 8-10 log hain."},
            )
            assert unk.status_code == 422
            assert unk.get_json()["extraction_method"] == "rule_based"
            assert "unknown_location" in unk.get_json()["reason"]

            plan_resp = client.post(
                "/api/dispatch/plan",
                json={"simulate_temp_c": 3, "include_briefing": True},
            )
            assert plan_resp.status_code == 201
            assert plan_resp.get_json()["plan"]["briefing"]["source"] == "template"

        mock_boto.assert_not_called()
