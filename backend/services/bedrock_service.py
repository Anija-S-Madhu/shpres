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

    system_prompt = (
        "You extract outreach shelter sighting reports written in English or Hindi-English (Hinglish). "
        "Respond with ONLY a single valid JSON object containing exactly these keys: "
        "location (string), min_people (integer), max_people (integer), "
        "children (boolean), elderly (boolean), disability (boolean). "
        "Use ONLY numbers explicitly written in the message for min_people and max_people. "
        "Do NOT add explanations, markdown, or invented numbers."
    )

    bedrock_client = client or boto3.client("bedrock-runtime", region_name=region)
    empty_usage = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}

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
