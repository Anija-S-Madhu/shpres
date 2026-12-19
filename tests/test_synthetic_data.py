"""Tests verifying synthetic data generation, reproducibility, and validation."""

import json
from pathlib import Path

from backend.utils.validators import (
    validate_nightly_log,
    validate_report,
    validate_shelter,
    validate_team,
)
from data.synthetic.generate_synthetic_data import (
    DEFAULT_SEED,
    NUM_NIGHTS,
    ZONES,
    generate_synthetic_data,
)

SYNTHETIC_DIR = Path(__file__).resolve().parents[1] / "data" / "synthetic"
EXPECTED_FILES = ("reports.json", "shelters.json", "teams.json", "nightly_logs.json")


def test_synthetic_files_exist_and_are_valid():
    for filename in EXPECTED_FILES:
        assert (SYNTHETIC_DIR / filename).exists(), f"Missing {filename}"

    reports = json.loads((SYNTHETIC_DIR / "reports.json").read_text(encoding="utf-8"))
    shelters = json.loads((SYNTHETIC_DIR / "shelters.json").read_text(encoding="utf-8"))
    teams = json.loads((SYNTHETIC_DIR / "teams.json").read_text(encoding="utf-8"))
    logs = json.loads((SYNTHETIC_DIR / "nightly_logs.json").read_text(encoding="utf-8"))

    assert len(shelters) == 6
    assert len(teams) == 5
    assert len(logs) == len(ZONES) * NUM_NIGHTS
    assert len(ZONES) * NUM_NIGHTS * 2 <= len(reports) <= len(ZONES) * NUM_NIGHTS * 4

    demo_path = SYNTHETIC_DIR / "demo_scenario.json"
    assert demo_path.exists(), "Missing demo_scenario.json"
    demo_reports = json.loads(demo_path.read_text(encoding="utf-8"))
    assert len(demo_reports) == 3
    for record in demo_reports:
        validated = validate_report(record)
        assert validated.is_synthetic is True

    for record in reports:
        validated = validate_report(record)
        assert validated.is_synthetic is True

    for record in shelters:
        assert "available_beds" not in record
        validated = validate_shelter(record)
        assert validated.is_synthetic is True

    for record in teams:
        validated = validate_team(record)
        assert validated.is_synthetic is True

    for record in logs:
        validated = validate_nightly_log(record)
        assert validated.is_synthetic is True


def test_synthetic_generation_is_reproducible(tmp_path):
    dir_a = tmp_path / "run_a"
    dir_b = tmp_path / "run_b"

    counts_a = generate_synthetic_data(output_dir=dir_a, seed=DEFAULT_SEED)
    counts_b = generate_synthetic_data(output_dir=dir_b, seed=DEFAULT_SEED)

    assert counts_a == counts_b
    for filename in EXPECTED_FILES:
        assert (dir_a / filename).read_text(encoding="utf-8") == (
            dir_b / filename
        ).read_text(encoding="utf-8")
