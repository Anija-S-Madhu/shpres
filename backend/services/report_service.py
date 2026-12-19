"""Report ingestion service combining Bedrock extraction with zone lookup."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from backend.database.repositories import DataRepository, get_repository
from backend.services.bedrock_service import extract_report
from backend.utils.exceptions import ValidationError
from backend.utils.validators import validate_report

KNOWN_ZONES: tuple[dict[str, Any], ...] = (
    {
        "zone_id": "zone_kashmere_gate",
        "location": "Kashmere Gate",
        "latitude": 28.6675,
        "longitude": 77.2282,
        "aliases": ("kashmere gate", "kashmiri gate", "kashmere"),
    },
    {
        "zone_id": "zone_old_delhi_station",
        "location": "Old Delhi Railway Station",
        "latitude": 28.6619,
        "longitude": 77.2274,
        "aliases": ("old delhi railway station", "old delhi", "purani dilli", "delhi junction"),
    },
    {
        "zone_id": "zone_isbt",
        "location": "ISBT",
        "latitude": 28.6667,
        "longitude": 77.2323,
        "aliases": ("isbt", "maharana pratap isbt"),
    },
    {
        "zone_id": "zone_anand_vihar",
        "location": "Anand Vihar",
        "latitude": 28.6469,
        "longitude": 77.3164,
        "aliases": ("anand vihar", "anand vihar isbt", "anand vihar terminal"),
    },
    {
        "zone_id": "zone_nizamuddin",
        "location": "Nizamuddin",
        "latitude": 28.5877,
        "longitude": 77.2512,
        "aliases": ("nizamuddin", "hazrat nizamuddin", "nizamuddin station"),
    },
    {
        "zone_id": "zone_sarai_kale_khan",
        "location": "Sarai Kale Khan",
        "latitude": 28.5889,
        "longitude": 77.2586,
        "aliases": ("sarai kale khan", "skk"),
    },
    {
        "zone_id": "zone_aiims_flyover",
        "location": "AIIMS Flyover",
        "latitude": 28.5672,
        "longitude": 77.2100,
        "aliases": ("aiims flyover", "aiims", "aiims metro"),
    },
    {
        "zone_id": "zone_connaught_place",
        "location": "Connaught Place",
        "latitude": 28.6315,
        "longitude": 77.2167,
        "aliases": ("connaught place", "rajiv chowk", "cp"),
    },
)


def resolve_zone(location_text: str) -> dict[str, Any] | None:
    """Match free-text location to a known Shpres zone, or return None."""
    normalized = " ".join(location_text.lower().strip().split())
    if not normalized:
        return None
    for zone in KNOWN_ZONES:
        for alias in zone["aliases"]:
            if alias == normalized or alias in normalized:
                return {
                    "zone_id": zone["zone_id"],
                    "location": zone["location"],
                    "latitude": zone["latitude"],
                    "longitude": zone["longitude"],
                }
    return None


def ingest_report_text(
    text: str,
    *,
    timestamp: str | None = None,
    is_synthetic: bool = False,
    bedrock_client: Any = None,
    repository: DataRepository | None = None,
    config: Any = None,
) -> dict[str, Any]:
    """Extract, ground, validate, and persist a volunteer report message.

    Unknown locations, Bedrock failures, invalid JSON, or ungrounded counts
    are flagged ``needs_manual_review=True`` and are NOT persisted with invented
    values.
    """
    extraction = extract_report(text, client=bedrock_client, config=config)
    if extraction["needs_manual_review"]:
        return {
            "status": "needs_manual_review",
            "needs_manual_review": True,
            "reason": extraction["reason"],
            "raw_text": text,
            "extracted": None,
            "token_usage": extraction["token_usage"],
        }

    extracted = extraction["extracted"]
    zone = resolve_zone(extracted["location"])
    if zone is None:
        return {
            "status": "needs_manual_review",
            "needs_manual_review": True,
            "reason": f"unknown_location: '{extracted['location']}' is not in known zones.",
            "raw_text": text,
            "extracted": extracted,
            "token_usage": extraction["token_usage"],
        }

    ts = timestamp or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    candidate = {
        "report_id": f"rep_{uuid4().hex[:10]}",
        "zone_id": zone["zone_id"],
        "location": zone["location"],
        "latitude": zone["latitude"],
        "longitude": zone["longitude"],
        "min_people": extracted["min_people"],
        "max_people": extracted["max_people"],
        "children": extracted["children"],
        "elderly": extracted["elderly"],
        "disability": extracted["disability"],
        "timestamp": ts,
        "is_synthetic": is_synthetic,
    }

    try:
        report = validate_report(candidate)
    except ValidationError as exc:
        return {
            "status": "needs_manual_review",
            "needs_manual_review": True,
            "reason": f"validation_failed: {exc}",
            "raw_text": text,
            "extracted": extracted,
            "token_usage": extraction["token_usage"],
        }

    repo = repository or get_repository(config)
    saved = repo.add_report(report)
    return {
        "status": "accepted",
        "needs_manual_review": False,
        "report": saved.to_dict(),
        "token_usage": extraction["token_usage"],
    }
