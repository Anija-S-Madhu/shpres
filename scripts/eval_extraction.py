"""Evaluate Bedrock report extraction against tests/data/labelled_reports.json.

WARNING: Makes one small Bedrock call per labelled item (30 calls total), each
capped by ``BEDROCK_MAX_TOKENS_EXTRACT``. Requires AWS credentials in the
environment or AWS credential chain. Never modifies labels or fakes accuracy.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.services.bedrock_service import extract_report
from backend.services.report_service import resolve_zone

LABELS_PATH = Path(__file__).resolve().parents[1] / "tests" / "data" / "labelled_reports.json"


def run_eval() -> None:
    items = json.loads(LABELS_PATH.read_text(encoding="utf-8"))
    total = len(items)
    count_correct = 0
    count_eligible = 0
    flag_correct = 0
    flag_total = 0
    review_correct = 0
    input_tokens = 0
    output_tokens = 0

    for item in items:
        expected = item["expected"]
        res = extract_report(item["text"])
        usage = res.get("token_usage", {})
        input_tokens += int(usage.get("input_tokens", 0))
        output_tokens += int(usage.get("output_tokens", 0))

        extracted = res.get("extracted")
        matched_zone = resolve_zone(extracted["location"]) if extracted else None
        predicted_review = bool(res["needs_manual_review"] or matched_zone is None)

        if predicted_review == expected["needs_manual_review"]:
            review_correct += 1

        if expected["min_people"] is not None:
            count_eligible += 1
            if (
                extracted is not None
                and extracted["min_people"] == expected["min_people"]
                and extracted["max_people"] == expected["max_people"]
            ):
                count_correct += 1

        for flag in ("children", "elderly", "disability"):
            flag_total += 1
            if extracted is not None and extracted[flag] == expected[flag]:
                flag_correct += 1

    print(f"=== Bedrock Extraction Evaluation ({total} labelled reports) ===")
    print(f"Count accuracy (exact min/max): {count_correct}/{count_eligible} ({count_correct / max(1, count_eligible) * 100:.1f}%)")
    print(f"Flag accuracy (children/elderly/disability): {flag_correct}/{flag_total} ({flag_correct / max(1, flag_total) * 100:.1f}%)")
    print(f"Manual-review decision accuracy: {review_correct}/{total} ({review_correct / max(1, total) * 100:.1f}%)")
    print(f"Total token usage: input={input_tokens}, output={output_tokens}, total={input_tokens + output_tokens}")


if __name__ == "__main__":
    run_eval()
