"""Reproducible synthetic dataset generator for Shpres (Phase 2).

WARNING: All generated data is SYNTHETIC and must never be represented as real
observations, real people, or real shelter occupancy. Every record includes
``"is_synthetic": true``.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np

DEFAULT_SEED = 2026
NUM_NIGHTS = 30
START_DATE = date(2026, 11, 18)

DELHI_LAT_MIN = 28.4
DELHI_LAT_MAX = 28.9
DELHI_LON_MIN = 76.8
DELHI_LON_MAX = 77.4

ZONES: tuple[dict[str, Any], ...] = (
    {
        "zone_id": "zone_kashmere_gate",
        "location": "Kashmere Gate",
        "latitude": 28.6675,
        "longitude": 77.2282,
        "baseline_demand": 18.0,
    },
    {
        "zone_id": "zone_old_delhi_station",
        "location": "Old Delhi Railway Station",
        "latitude": 28.6619,
        "longitude": 77.2274,
        "baseline_demand": 24.0,
    },
    {
        "zone_id": "zone_isbt",
        "location": "ISBT",
        "latitude": 28.6667,
        "longitude": 77.2323,
        "baseline_demand": 20.0,
    },
    {
        "zone_id": "zone_anand_vihar",
        "location": "Anand Vihar",
        "latitude": 28.6469,
        "longitude": 77.3164,
        "baseline_demand": 22.0,
    },
    {
        "zone_id": "zone_nizamuddin",
        "location": "Nizamuddin",
        "latitude": 28.5877,
        "longitude": 77.2512,
        "baseline_demand": 16.0,
    },
    {
        "zone_id": "zone_sarai_kale_khan",
        "location": "Sarai Kale Khan",
        "latitude": 28.5889,
        "longitude": 77.2586,
        "baseline_demand": 19.0,
    },
    {
        "zone_id": "zone_aiims_flyover",
        "location": "AIIMS Flyover",
        "latitude": 28.5672,
        "longitude": 77.2100,
        "baseline_demand": 14.0,
    },
    {
        "zone_id": "zone_connaught_place",
        "location": "Connaught Place",
        "latitude": 28.6315,
        "longitude": 77.2167,
        "baseline_demand": 12.0,
    },
)

SYNTHETIC_SHELTERS: tuple[dict[str, Any], ...] = (
    {
        "shelter_id": "sh_yamuna_pushta",
        "name": "Yamuna Pushta Night Shelter",
        "latitude": 28.6640,
        "longitude": 77.2345,
        "total_beds": 80,
        "occupied_beds": 58,
        "is_synthetic": True,
    },
    {
        "shelter_id": "sh_old_delhi_east",
        "name": "Old Delhi East Rain Basera",
        "latitude": 28.6598,
        "longitude": 77.2310,
        "total_beds": 60,
        "occupied_beds": 49,
        "is_synthetic": True,
    },
    {
        "shelter_id": "sh_anand_vihar_transit",
        "name": "Anand Vihar Transit Shelter",
        "latitude": 28.6485,
        "longitude": 77.3120,
        "total_beds": 75,
        "occupied_beds": 42,
        "is_synthetic": True,
    },
    {
        "shelter_id": "sh_nizamuddin_west",
        "name": "Nizamuddin West Shelter",
        "latitude": 28.5895,
        "longitude": 77.2460,
        "total_beds": 50,
        "occupied_beds": 37,
        "is_synthetic": True,
    },
    {
        "shelter_id": "sh_sarai_kale_khan",
        "name": "Sarai Kale Khan Night Shelter",
        "latitude": 28.5865,
        "longitude": 77.2602,
        "total_beds": 65,
        "occupied_beds": 65,
        "is_synthetic": True,
    },
    {
        "shelter_id": "sh_safdarjung_aiims",
        "name": "Safdarjung AIIMS Shelter",
        "latitude": 28.5690,
        "longitude": 77.2075,
        "total_beds": 45,
        "occupied_beds": 24,
        "is_synthetic": True,
    },
)

SYNTHETIC_TEAMS: tuple[dict[str, Any], ...] = (
    {
        "team_id": "tm_north_1",
        "team_name": "North Outreach Alpha",
        "capacity": 12,
        "status": "available",
        "assigned_hotspot": None,
        "is_synthetic": True,
    },
    {
        "team_id": "tm_central_1",
        "team_name": "Central Outreach Bravo",
        "capacity": 10,
        "status": "assigned",
        "assigned_hotspot": "zone_old_delhi_station",
        "is_synthetic": True,
    },
    {
        "team_id": "tm_east_1",
        "team_name": "East Outreach Charlie",
        "capacity": 15,
        "status": "available",
        "assigned_hotspot": None,
        "is_synthetic": True,
    },
    {
        "team_id": "tm_south_1",
        "team_name": "South Outreach Delta",
        "capacity": 8,
        "status": "assigned",
        "assigned_hotspot": "zone_nizamuddin",
        "is_synthetic": True,
    },
    {
        "team_id": "tm_reserve_1",
        "team_name": "Reserve Outreach Echo",
        "capacity": 10,
        "status": "offline",
        "assigned_hotspot": None,
        "is_synthetic": True,
    },
)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def build_synthetic_datasets(
    seed: int = DEFAULT_SEED,
    num_nights: int = NUM_NIGHTS,
    start_date: date = START_DATE,
) -> dict[str, list[dict[str, Any]]]:
    """Generate deterministic synthetic datasets for all Shpres models."""
    rng = np.random.default_rng(seed)

    shelters = [dict(item) for item in SYNTHETIC_SHELTERS]
    teams = [dict(item) for item in SYNTHETIC_TEAMS]
    nightly_logs: list[dict[str, Any]] = []
    reports: list[dict[str, Any]] = []

    report_counter = 1
    log_counter = 1

    for night_idx in range(num_nights):
        current_date = start_date + timedelta(days=night_idx)
        date_str = current_date.isoformat()

        # City-wide winter cold severity drifting mildly upward across the season.
        seasonal_trend = 0.35 + 0.35 * (night_idx / max(1, num_nights - 1))
        base_cold = float(_clamp(seasonal_trend + rng.normal(0.0, 0.14), 0.1, 0.98))

        for zone in ZONES:
            zone_cold = float(_clamp(base_cold + rng.normal(0.0, 0.05), 0.0, 1.0))
            zone_cold = round(zone_cold, 3)

            # Poisson demand rate increases with zone baseline and cold severity.
            rate = zone["baseline_demand"] * (0.6 + 1.1 * zone_cold)
            actual_people = int(rng.poisson(lam=rate))

            nightly_logs.append(
                {
                    "log_id": f"log_{log_counter:04d}",
                    "zone_id": zone["zone_id"],
                    "date": date_str,
                    "cold_severity": zone_cold,
                    "predicted_people": None,
                    "actual_people": actual_people,
                    "forecast_error": None,
                    "is_synthetic": True,
                }
            )
            log_counter += 1

            num_reports = int(rng.integers(2, 5))  # 2 to 4 noisy reports per zone/night
            for _ in range(num_reports):
                noise_scale = max(1.5, 0.15 * actual_people)
                noisy_center = max(0, int(round(actual_people + rng.normal(0.0, noise_scale))))
                spread_low = int(rng.integers(0, 4))
                spread_high = int(rng.integers(0, 5))
                min_people = max(0, noisy_center - spread_low)
                max_people = noisy_center + spread_high

                # Realistic ~40-70 m spread around a landmark (e.g. same flyover/station).
                lat = round(
                    _clamp(zone["latitude"] + float(rng.normal(0.0, 0.00045)), DELHI_LAT_MIN, DELHI_LAT_MAX),
                    6,
                )
                lon = round(
                    _clamp(zone["longitude"] + float(rng.normal(0.0, 0.00045)), DELHI_LON_MIN, DELHI_LON_MAX),
                    6,
                )

                # Outreach reports typically logged between 16:00 and 22:59 UTC (21:30-04:29 IST).
                hour_utc = int(rng.integers(16, 23))
                minute_utc = int(rng.integers(0, 60))
                ts = datetime(
                    current_date.year,
                    current_date.month,
                    current_date.day,
                    hour_utc,
                    minute_utc,
                    tzinfo=timezone.utc,
                ).isoformat().replace("+00:00", "Z")

                reports.append(
                    {
                        "report_id": f"rep_{report_counter:04d}",
                        "zone_id": zone["zone_id"],
                        "location": zone["location"],
                        "latitude": lat,
                        "longitude": lon,
                        "min_people": min_people,
                        "max_people": max_people,
                        "children": bool(rng.random() < 0.22),
                        "elderly": bool(rng.random() < 0.40),
                        "disability": bool(rng.random() < 0.15),
                        "timestamp": ts,
                        "is_synthetic": True,
                    }
                )
                report_counter += 1

    return {
        "reports.json": reports,
        "shelters.json": shelters,
        "teams.json": teams,
        "nightly_logs.json": nightly_logs,
    }


def generate_synthetic_data(
    output_dir: str | Path | None = None,
    seed: int = DEFAULT_SEED,
) -> dict[str, int]:
    """Generate and write synthetic JSON files, returning record counts per file."""
    target_dir = Path(output_dir) if output_dir is not None else Path(__file__).resolve().parent
    target_dir.mkdir(parents=True, exist_ok=True)

    datasets = build_synthetic_datasets(seed=seed)
    counts: dict[str, int] = {}

    for filename, records in datasets.items():
        file_path = target_dir / filename
        file_path.write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")
        counts[filename] = len(records)

    return counts


def main() -> None:
    counts = generate_synthetic_data()
    print("Generated synthetic Shpres data (is_synthetic=true on all records):")
    for filename, count in counts.items():
        print(f"  {filename}: {count} records")


if __name__ == "__main__":
    main()
