"""Evaluate the rule-based report parser on tests/data/labelled_reports.json.

Never modifies labels and lists every report where the parser disagrees with
the hand-labelled ground truth.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.services.report_parser import parse_report_rule_based
from backend.services.report_service import resolve_zone

LABELS_PATH = Path(__file__).resolve().parents[1] / "tests" / "data" / "labelled_reports.json"


def run_eval() -> None:
    items = json.loads(LABELS_PATH.read_text(encoding="utf-8"))
    total = len(items)
    count_correct = 0
    count_eligible = 0
    flag_correct = 0
    flag_total = 0
    zone_correct = 0
    review_correct = 0
    mistakes: list[str] = []

    for item in items:
        expected = item["expected"]
        res = parse_report_rule_based(item["text"])
        extracted = res.get("extracted") or {}
        zone = resolve_zone(item["text"])
        pred_zone = zone["zone_id"] if zone else None
        pred_review = bool(res["needs_manual_review"] or zone is None)

        item_errors: list[str] = []

        if pred_zone == expected["zone_id"]:
            zone_correct += 1
        else:
            item_errors.append(f"zone expected={expected['zone_id']} got={pred_zone}")

        if pred_review == expected["needs_manual_review"]:
            review_correct += 1
        else:
            item_errors.append(
                f"needs_manual_review expected={expected['needs_manual_review']} got={pred_review}"
            )

        if expected["min_people"] is not None:
            count_eligible += 1
            if (
                extracted.get("min_people") == expected["min_people"]
                and extracted.get("max_people") == expected["max_people"]
            ):
                count_correct += 1
            else:
                item_errors.append(
                    f"counts expected=({expected['min_people']},{expected['max_people']}) "
                    f"got=({extracted.get('min_people')},{extracted.get('max_people')})"
                )

        for flag in ("children", "elderly", "disability"):
            flag_total += 1
            if extracted.get(flag) == expected[flag]:
                flag_correct += 1
            else:
                item_errors.append(f"{flag} expected={expected[flag]} got={extracted.get(flag)}")

        if item_errors:
            mistakes.append(f"  {item['id']}: \"{item['text']}\" -> " + "; ".join(item_errors))

    print(f"=== Rule-Based Report Parser Evaluation ({total} labelled reports) ===")
    print(f"Count accuracy (exact min/max): {count_correct}/{count_eligible} ({count_correct / max(1, count_eligible) * 100:.1f}%)")
    print(f"Flag accuracy (children/elderly/disability): {flag_correct}/{flag_total} ({flag_correct / max(1, flag_total) * 100:.1f}%)")
    print(f"Zone match accuracy: {zone_correct}/{total} ({zone_correct / max(1, total) * 100:.1f}%)")
    print(f"Manual-review decision accuracy: {review_correct}/{total} ({review_correct / max(1, total) * 100:.1f}%)")
    print(f"\nReports with any mismatch ({len(mistakes)}/{total}):")
    for line in mistakes:
        print(line)


if __name__ == "__main__":
    run_eval()
