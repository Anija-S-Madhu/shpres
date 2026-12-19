"""Report ingestion service using rule-based parsing (default) or optional Bedrock.

When ``BEDROCK_ENABLED`` is false (the default), NO Bedrock client is created and
NO Bedrock call is made. Rule-based output is always tagged
``extraction_method="rule_based"`` and is never labelled AI-generated.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from backend.config import Config
from backend.database.repositories import DataRepository, get_repository
from backend.services.bedrock_service import extract_report
from backend.services.report_parser import parse_report_rule_based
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
        "aliases": (
            "old delhi railway station",
            "old delhi station",
            "old delhi",
            "purani dilli",
            "delhi junction",
        ),
    },
    {
        "zone_id": "zone_isbt",
        "location": "ISBT",
        "latitude": 28.6667,
        "longitude": 77.2323,
        "aliases": ("maharana pratap isbt", "isbt"),
    },
    {
        "zone_id": "zone_anand_vihar",
        "location": "Anand Vihar",
        "latitude": 28.6469,
        "longitude": 77.3164,
        "aliases": ("anand vihar isbt", "anand vihar terminal", "anand vihar"),
    },
    {
        "zone_id": "zone_nizamuddin",
        "location": "Nizamuddin",
        "latitude": 28.5877,
        "longitude": 77.2512,
        "aliases": ("hazrat nizamuddin", "nizamuddin station", "nizamuddin"),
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
        "aliases": ("aiims flyover", "aiims metro", "aiims"),
    },
    {
        "zone_id": "zone_connaught_place",
        "location": "Connaught Place",
        "latitude": 28.6315,
        "longitude": 77.2167,
        "aliases": ("connaught place", "rajiv chowk", "cp"),
    },
)

# Pre-sort aliases longest-first so "anand vihar isbt" matches Anand Vihar rather than ISBT.
_SORTED_ALIASES: list[tuple[str, dict[str, Any]]] = sorted(
    ((alias, zone) for zone in KNOWN_ZONES for alias in zone["aliases"]),
    key=lambda pair: -len(pair[0]),
)


def _bedrock_enabled(config: Any) -> bool:
    if isinstance(config, dict):
        return bool(config.get("BEDROCK_ENABLED", Config.BEDROCK_ENABLED))
    if config is not None:
        return bool(getattr(config, "BEDROCK_ENABLED", Config.BEDROCK_ENABLED))
    return bool(Config.BEDROCK_ENABLED)


def resolve_zone(location_text: str) -> dict[str, Any] | None:
    """Match free-text location to a known Shpres zone (longest word-boundary alias)."""
    normalized = " ".join(location_text.lower().strip().split())
    if not normalized:
        return None
    for alias, zone in _SORTED_ALIASES:
        if re.search(rf"\b{re.escape(alias)}\b", normalized):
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

    Uses the deterministic rule-based parser when ``BEDROCK_ENABLED`` is false
    (default). Never creates a Bedrock client while disabled. Unknown locations,
    missing/ambiguous counts, or validation errors are flagged
    ``needs_manual_review=True`` and are NOT persisted with invented values.
    """
    use_bedrock = _bedrock_enabled(config) or (bedrock_client is not None)
    if use_bedrock:
        extraction = extract_report(text, client=bedrock_client, config=config)
        method = "bedrock"
    else:
        extraction = parse_report_rule_based(text)
        method = "rule_based"

    if extraction["needs_manual_review"]:
        return {
            "status": "needs_manual_review",
            "extraction_method": method,
            "needs_manual_review": True,
            "reason": extraction["reason"],
            "raw_text": text,
            "extracted": extraction.get("extracted"),
            "token_usage": extraction["token_usage"],
        }

    extracted = extraction["extracted"]
    zone = resolve_zone(extracted["location"])
    if zone is None:
        return {
            "status": "needs_manual_review",
            "extraction_method": method,
            "needs_manual_review": True,
            "reason": f"unknown_location: no known zone matched in message.",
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
            "extraction_method": method,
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
        "extraction_method": method,
        "needs_manual_review": False,
        "report": saved.to_dict(),
        "token_usage": extraction["token_usage"],
    }
