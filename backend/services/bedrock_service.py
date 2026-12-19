"""AWS Bedrock integration service with strict token limits and verification guards.

Credentials come strictly from the environment or the AWS credential chain.
Every AWS Bedrock call enforces ``maxTokens`` and emits a concise INFO log line
(never logging credentials). No loop calls Bedrock repeatedly inside this module.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from backend.config import Config

logger = logging.getLogger(__name__)


def _resolve_setting(config: Any, key: str) -> Any:
    if isinstance(config, dict):
        return config.get(key, getattr(Config, key))
    if config is not None:
        return getattr(config, key, getattr(Config, key))
    return getattr(Config, key)


def _strip_code_fences(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _extract_response_text(response: dict[str, Any]) -> str:
    output = response.get("output", {})
    message = output.get("message", {})
    content = message.get("content", [])
    parts = [block.get("text", "") for block in content if isinstance(block, dict) and "text" in block]
    return "\n".join(parts).strip()


def _extract_token_usage(response: dict[str, Any]) -> dict[str, int]:
    usage = response.get("usage") or {}
    input_tokens = int(usage.get("inputTokens", 0))
    output_tokens = int(usage.get("outputTokens", 0))
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
    }


def _source_numbers(text: str) -> set[int]:
    """Return all integer values explicitly written by the volunteer."""
    return {int(match) for match in re.findall(r"\b\d+\b", text)}


def _validate_extracted_payload(data: Any, raw_text: str) -> tuple[dict[str, Any] | None, str | None]:
    if not isinstance(data, dict):
        return None, "Extracted output is not a JSON object."

    required = ("location", "min_people", "max_people", "children", "elderly", "disability")
    missing = [key for key in required if key not in data]
    if missing:
        return None, f"Extracted JSON missing required fields: {', '.join(missing)}."

    location = data["location"]
    if not isinstance(location, str) or not location.strip():
        return None, "Extracted 'location' must be a non-empty string."

    min_p = data["min_people"]
    max_p = data["max_people"]
    if isinstance(min_p, bool) or not isinstance(min_p, int) or min_p < 0:
        return None, "Extracted 'min_people' must be an integer >= 0."
    if isinstance(max_p, bool) or not isinstance(max_p, int) or max_p < min_p:
        return None, "Extracted 'max_people' must be an integer >= min_people."

    for flag in ("children", "elderly", "disability"):
        if not isinstance(data[flag], bool):
            return None, f"Extracted '{flag}' must be a real boolean."

    # Volunteer's typed numbers are the source of truth: reject hallucinated counts.
    typed_numbers = _source_numbers(raw_text)
    if min_p not in typed_numbers or max_p not in typed_numbers:
        return (
            None,
            f"Extracted counts ({min_p}, {max_p}) do not appear in the volunteer message text.",
        )

    return (
        {
            "location": location.strip(),
            "min_people": min_p,
            "max_people": max_p,
            "children": data["children"],
            "elderly": data["elderly"],
            "disability": data["disability"],
        },
        None,
    )


def extract_report(
    text: str,
    *,
    client: Any = None,
    config: Any = None,
) -> dict[str, Any]:
    """Extract structured report fields from a Hindi/English volunteer message.

    On any Bedrock error, invalid JSON, schema failure, or ungrounded count,
    returns ``needs_manual_review=True`` without inventing values.
    """
    if not isinstance(text, str) or not text.strip():
        return {
            "status": "needs_manual_review",
            "needs_manual_review": True,
            "reason": "Report text must be a non-empty string.",
            "extracted": None,
            "token_usage": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
        }

    region = str(_resolve_setting(config, "AWS_REGION"))
    model_id = str(_resolve_setting(config, "BEDROCK_MODEL_ID"))
    max_tokens = int(_resolve_setting(config, "BEDROCK_MAX_TOKENS_EXTRACT"))
    bedrock_enabled = bool(_resolve_setting(config, "BEDROCK_ENABLED"))
    empty_usage = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}

    if not bedrock_enabled and client is None:
        return {
            "status": "needs_manual_review",
            "needs_manual_review": True,
            "reason": "Bedrock is disabled (BEDROCK_ENABLED=false); no Bedrock call was made.",
            "extracted": None,
            "token_usage": empty_usage,
        }

    system_prompt = (
        "You extract outreach shelter sighting reports written in English or Hindi-English (Hinglish). "
        "Respond with ONLY a single valid JSON object containing exactly these keys: "
        "location (string), min_people (integer), max_people (integer), "
        "children (boolean), elderly (boolean), disability (boolean). "
        "Use ONLY numbers explicitly written in the message for min_people and max_people. "
        "Do NOT add explanations, markdown, or invented numbers."
    )

    bedrock_client = client or boto3.client("bedrock-runtime", region_name=region)

    logger.info(
        "AWS Bedrock Converse call op=extract_report model=%s region=%s max_tokens=%d",
        model_id,
        region,
        max_tokens,
    )
    try:
        response = bedrock_client.converse(
            modelId=model_id,
            system=[{"text": system_prompt}],
            messages=[{"role": "user", "content": [{"text": text.strip()}]}],
            inferenceConfig={"maxTokens": max_tokens, "temperature": 0.0},
        )
    except (BotoCoreError, ClientError, OSError) as exc:
        logger.warning("AWS Bedrock extract_report failed: %s", exc)
        return {
            "status": "needs_manual_review",
            "needs_manual_review": True,
            "reason": f"Bedrock extraction call failed: {exc}",
            "extracted": None,
            "token_usage": empty_usage,
        }

    usage = _extract_token_usage(response)
    logger.info(
        "AWS Bedrock extract_report usage input_tokens=%d output_tokens=%d",
        usage["input_tokens"],
        usage["output_tokens"],
    )

    raw_output = _extract_response_text(response)
    try:
        parsed = json.loads(_strip_code_fences(raw_output))
    except ValueError:
        return {
            "status": "needs_manual_review",
            "needs_manual_review": True,
            "reason": "Bedrock response was not valid JSON.",
            "extracted": None,
            "raw_model_output": raw_output,
            "token_usage": usage,
        }

    cleaned, validation_error = _validate_extracted_payload(parsed, text)
    if validation_error is not None:
        return {
            "status": "needs_manual_review",
            "needs_manual_review": True,
            "reason": validation_error,
            "extracted": None,
            "raw_model_output": raw_output,
            "token_usage": usage,
        }

    return {
        "status": "ok",
        "needs_manual_review": False,
        "reason": None,
        "extracted": cleaned,
        "token_usage": usage,
    }


def _collect_allowed_numbers(assignment: dict[str, Any]) -> set[float]:
    """Collect all numeric values supplied by the backend assignment dict."""
    allowed: set[float] = set()
    for key in ("people_to_help", "travel_to_hotspot_min", "travel_hotspot_to_shelter_min", "priority_rank"):
        val = assignment.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            allowed.add(round(float(val), 2))
            allowed.add(float(int(round(float(val)))))

    for text_field in ("team_name", "team_id", "shelter_name", "shelter_id", "hotspot_id"):
        val = assignment.get(text_field)
        if isinstance(val, str):
            for match in re.findall(r"\d+(?:\.\d+)?", val):
                allowed.add(round(float(match), 2))

    hs_loc = assignment.get("hotspot_location")
    if isinstance(hs_loc, dict) and isinstance(hs_loc.get("name"), str):
        for match in re.findall(r"\d+(?:\.\d+)?", hs_loc["name"]):
            allowed.add(round(float(match), 2))

    for reason in assignment.get("reasons", []):
        if isinstance(reason, str):
            for match in re.findall(r"\d+(?:\.\d+)?", reason):
                allowed.add(round(float(match), 2))

    return allowed


def _all_numbers_match(text: str, allowed_numbers: set[float]) -> tuple[bool, list[str]]:
    mismatches: list[str] = []
    for match in re.findall(r"\d+(?:\.\d+)?", text):
        num = round(float(match), 2)
        if not any(abs(num - target) < 1e-2 for target in allowed_numbers):
            mismatches.append(match)
    return (len(mismatches) == 0), mismatches


def render_briefing_template(assignment: dict[str, Any]) -> str:
    """Deterministic fallback template containing only verified backend numbers."""
    team = assignment.get("team_name") or assignment.get("team_id") or "Outreach team"
    hs_loc = assignment.get("hotspot_location") or {}
    hotspot = hs_loc.get("name") or assignment.get("hotspot_id") or "assigned hotspot"
    shelter = assignment.get("shelter_name") or assignment.get("shelter_id") or "assigned shelter"
    people = assignment.get("people_to_help", 0)
    to_hs = assignment.get("travel_to_hotspot_min", 0)
    to_sh = assignment.get("travel_hotspot_to_shelter_min", 0)
    return (
        f"{team}, proceed to {hotspot} (estimated {to_hs} minutes travel) to assist "
        f"{people} people. Transport them to {shelter} (estimated {to_sh} minutes "
        f"from the hotspot). Confirm bed availability with the coordinator upon arrival."
    )


def generate_briefing(
    assignment: dict[str, Any],
    *,
    client: Any = None,
    config: Any = None,
) -> dict[str, Any]:
    """Generate a 2-3 sentence team briefing using Bedrock, with numeric verification.

    Every number emitted by Bedrock must match the backend assignment data;
    otherwise, or if the Bedrock call fails, falls back to a fixed template
    with ``source="template"``.
    """
    region = str(_resolve_setting(config, "AWS_REGION"))
    model_id = str(_resolve_setting(config, "BEDROCK_MODEL_ID"))
    max_tokens = int(_resolve_setting(config, "BEDROCK_MAX_TOKENS_BRIEFING"))
    bedrock_enabled = bool(_resolve_setting(config, "BEDROCK_ENABLED"))
    empty_usage = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}

    if not bedrock_enabled and client is None:
        return {
            "text": render_briefing_template(assignment),
            "source": "template",
            "fallback_reason": "bedrock_disabled",
            "token_usage": empty_usage,
        }

    allowed = _collect_allowed_numbers(assignment)
    hs_loc = assignment.get("hotspot_location") or {}
    facts = {
        "team_name": assignment.get("team_name") or assignment.get("team_id"),
        "hotspot": hs_loc.get("name") or assignment.get("hotspot_id"),
        "shelter_name": assignment.get("shelter_name") or assignment.get("shelter_id"),
        "people_to_help": assignment.get("people_to_help"),
        "travel_to_hotspot_min": assignment.get("travel_to_hotspot_min"),
        "travel_hotspot_to_shelter_min": assignment.get("travel_hotspot_to_shelter_min"),
        "reasons": assignment.get("reasons", []),
    }

    system_prompt = (
        "Write a clear, calm 2-3 sentence outreach team dispatch instruction using "
        "ONLY the exact facts and numbers provided. Do not add, round, or invent any numbers."
    )

    bedrock_client = client or boto3.client("bedrock-runtime", region_name=region)
    logger.info(
        "AWS Bedrock Converse call op=generate_briefing model=%s region=%s max_tokens=%d",
        model_id,
        region,
        max_tokens,
    )
    try:
        response = bedrock_client.converse(
            modelId=model_id,
            system=[{"text": system_prompt}],
            messages=[{"role": "user", "content": [{"text": json.dumps(facts)}]}],
            inferenceConfig={"maxTokens": max_tokens, "temperature": 0.0},
        )
    except (BotoCoreError, ClientError, OSError) as exc:
        logger.warning("AWS Bedrock generate_briefing failed, using template: %s", exc)
        return {
            "text": render_briefing_template(assignment),
            "source": "template",
            "fallback_reason": f"bedrock_error: {exc}",
            "token_usage": empty_usage,
        }

    usage = _extract_token_usage(response)
    logger.info(
        "AWS Bedrock generate_briefing usage input_tokens=%d output_tokens=%d",
        usage["input_tokens"],
        usage["output_tokens"],
    )

    briefing_text = _extract_response_text(response)
    if not briefing_text:
        return {
            "text": render_briefing_template(assignment),
            "source": "template",
            "fallback_reason": "empty_bedrock_response",
            "token_usage": usage,
        }

    numbers_ok, mismatches = _all_numbers_match(briefing_text, allowed)
    if not numbers_ok:
        logger.warning(
            "Bedrock briefing rejected due to unverified numbers %s; using template.",
            mismatches,
        )
        return {
            "text": render_briefing_template(assignment),
            "source": "template",
            "fallback_reason": f"unverified_numbers: {', '.join(mismatches)}",
            "token_usage": usage,
        }

    return {
        "text": briefing_text,
        "source": "bedrock",
        "fallback_reason": None,
        "token_usage": usage,
    }
