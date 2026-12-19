"""Deterministic rule-based report parser (English and Roman-script Hindi-English).

This is NOT an AI/LLM model. It uses explicit keyword and regex rules only,
never invents missing values, and flags ambiguous or incomplete reports for
manual review with a specific reason.
"""

from __future__ import annotations

import re
from typing import Any

# Ignore location-numbering tokens (e.g. "sector 10", "gate 2") when reading people counts.
_NON_COUNT_NOISE_RE = re.compile(
    r"\b(?:sector|gate|pillar|platform|block|road|no\.?|number|lane|phase|ward)\s*#?\s*\d+\b",
    flags=re.IGNORECASE,
)

# Explicit numeric range: "10-12", "10 – 12", "10 to 12", "10 se 12".
_RANGE_RE = re.compile(r"\b(\d+)\s*(?:-|–|—|\bto\b|\bse\b)\s*(\d+)\b", flags=re.IGNORECASE)

# Explicit headcount phrase: "15 log", "about 5 people", "lagbhag 8 log", "Maybe 5 or more people".
_SINGLE_COUNT_RE = re.compile(
    r"(?:\b(?:about|approx\.?|roughly|around|lagbhag|maybe)\s+)?(\d+)\s*(?:\+\s*)?"
    r"(?:or\s+more\s+)?(?:people|log|persons?|individuals?|adults?|vyakti|insaan|aadmi)\b",
    flags=re.IGNORECASE,
)

# Subgroup count phrases (e.g. "2 bachche", "3 bujurg") — used to avoid mistaking them for total count.
_SUBGROUP_RE = re.compile(
    r"\b\d+\s+(?:bachche|bacche|bachhe|bachcha|baccha|bachi|children|child|kids?|baby|babies|"
    r"buzurg|bujurg|bujurgon|elderly|senior|seniors|dada|dadi|nana|nani|"
    r"viklang|divyang|disabled|handicapped)\b",
    flags=re.IGNORECASE,
)

# Fallback single un-attributed integer token.
_BARE_INT_RE = re.compile(r"\b(\d+)\b")

_CHILDREN_KEYWORDS = (
    r"bachche|bacche|bachhe|bachcha|baccha|bachi|children|child|kids?|baby|babies"
)
_ELDERLY_KEYWORDS = r"buzurg|bujurg|bujurgon|elderly|old|senior|seniors|dada|dadi|nana|nani"
_DISABILITY_KEYWORDS = (
    r"viklang|divyang|disabled|disability|wheelchair|handicapped|crutches|crutch"
)


def _strip_clause_negation_match(text: str, keywords_pattern: str) -> bool:
    """Return True if any keyword appears without local English/Hinglish negation.

    Handles patterns such as "no children", "koi bachcha nahi", "koi divyang nahi",
    and excludes "old delhi" so the place name does not trigger ``elderly``.
    """
    cleaned = re.sub(r"\bold\s+delhi\b", " ", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bno\s+obvious\s+vulnerabilit(?:y|ies)\b", " ", cleaned, flags=re.IGNORECASE)
    kw_re = re.compile(rf"\b(?:{keywords_pattern})\b", flags=re.IGNORECASE)

    for match in kw_re.finditer(cleaned):
        start, end = match.span()
        before = cleaned[max(0, start - 20) : start].lower()
        after = cleaned[end : min(len(cleaned), end + 18)].lower()

        if re.search(r"\b(?:no|not|koi|without|neither|nor)\b[^.,;]*$", before):
            continue
        if re.search(r"^\s*(?:nahi|nahin|na\b)", after):
            continue
        return True
    return False


def _extract_people_range(raw_text: str) -> tuple[int | None, int | None, str | None]:
    """Extract (min_people, max_people) strictly from numbers written in ``raw_text``."""
    scrubbed = _NON_COUNT_NOISE_RE.sub(" ", raw_text)
    typed_numbers = {int(tok) for tok in _BARE_INT_RE.findall(raw_text)}

    ranges = _RANGE_RE.findall(scrubbed)
    if len(ranges) > 1:
        return None, None, "ambiguous_people_count: multiple numeric ranges found in text."
    if len(ranges) == 1:
        low, high = int(ranges[0][0]), int(ranges[0][1])
        if low > high:
            return None, None, f"ambiguous_people_count: reversed range ({low}-{high})."
        if low not in typed_numbers or high not in typed_numbers:
            return None, None, "ambiguous_people_count: parsed range not grounded in text."
        return low, high, None

    singles = _SINGLE_COUNT_RE.findall(scrubbed)
    if len(singles) > 1:
        distinct = {int(x) for x in singles}
        if len(distinct) > 1:
            return None, None, "ambiguous_people_count: multiple conflicting people counts found."
    if len(singles) >= 1:
        count = int(singles[0])
        if count not in typed_numbers:
            return None, None, "ambiguous_people_count: parsed count not grounded in text."
        return count, count, None

    # Last resort: strip subgroup mentions ("2 bachche", "3 bujurg") and check if
    # exactly one bare number remains (never invent counts when 0 or ambiguous >1).
    without_subgroups = _SUBGROUP_RE.sub(" ", scrubbed)
    bare_nums = [int(tok) for tok in _BARE_INT_RE.findall(without_subgroups)]
    if len(bare_nums) == 1:
        count = bare_nums[0]
        return count, count, None
    if len(bare_nums) > 1:
        return None, None, "ambiguous_people_count: multiple unclear numbers found in text."

    return None, None, "missing_people_count: no numeric people count found in message."


def parse_report_rule_based(text: str) -> dict[str, Any]:
    """Parse a volunteer sighting message using deterministic rules (NOT AI).

    Returns a dictionary compatible with ``ingest_report_text``:
      - ``status``: ``"ok"`` or ``"needs_manual_review"``
      - ``extraction_method``: ``"rule_based"``
      - ``needs_manual_review``: bool
      - ``reason``: str | None
      - ``extracted``: dict | None (contains min_people, max_people, flags, raw location)
      - ``token_usage``: always zeros (no LLM called)
    """
    zero_usage = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    if not isinstance(text, str) or not text.strip():
        return {
            "status": "needs_manual_review",
            "extraction_method": "rule_based",
            "needs_manual_review": True,
            "reason": "Report text must be a non-empty string.",
            "extracted": None,
            "token_usage": zero_usage,
        }

    children = _strip_clause_negation_match(text, _CHILDREN_KEYWORDS)
    elderly = _strip_clause_negation_match(text, _ELDERLY_KEYWORDS)
    disability = _strip_clause_negation_match(text, _DISABILITY_KEYWORDS)

    min_p, max_p, count_error = _extract_people_range(text)
    if count_error is not None:
        return {
            "status": "needs_manual_review",
            "extraction_method": "rule_based",
            "needs_manual_review": True,
            "reason": count_error,
            "extracted": {
                "location": text.strip(),
                "min_people": None,
                "max_people": None,
                "children": children,
                "elderly": elderly,
                "disability": disability,
            },
            "token_usage": zero_usage,
        }

    return {
        "status": "ok",
        "extraction_method": "rule_based",
        "needs_manual_review": False,
        "reason": None,
        "extracted": {
            "location": text.strip(),
            "min_people": min_p,
            "max_people": max_p,
            "children": children,
            "elderly": elderly,
            "disability": disability,
        },
        "token_usage": zero_usage,
    }
