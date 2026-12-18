"""30-night SYNTHETIC dispatch strategy simulation (our own code).

IMPORTANT: All numbers produced here come strictly from OUR code running on
``data/synthetic/`` — not from any external study or earlier reference.
Results must always be labelled SYNTHETIC.

Strategies compared over nights 2..30 (29 nights with prior-night history):
  1. ``last_night_locations``: routes teams to the previous night's hotspots
     using previous night's median estimated counts.
  2. ``forecast_driven``: routes teams using causal Poisson-Gamma forecasts
     trained strictly on nights before night ``t`` (no leakage).
  3. ``oracle``: routes teams using the true ``actual_people`` counts for night
     ``t`` (upper-bound reference only; unavailable in reality).
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from backend.database.models import Team
from backend.database.repositories import LocalJSONRepository
from backend.ml.clustering import assign_night_key, cluster_reports
from backend.ml.forecasting import PoissonGammaForecaster
from backend.ml.priority import rank_hotspots
from backend.ml.routing import create_dispatch_plan
from backend.services.location_service import HaversineTravelTime

HANDLING_MINUTES_PER_LEG = 15.0


def _evaluate_strategy(
    *,
    name: str,
    dates: list[str],
    logs_by_date: dict[str, dict[str, Any]],
    zone_coords: dict[str, tuple[float, float]],
    reports_by_night: dict[str, list[Any]],
    all_teams: list[Team],
    shelters: list[Any],
    provider: HaversineTravelTime,
) -> dict[str, Any]:
    total_people_reached = 0
    total_team_minutes = 0.0
    total_assignments = 0
    feasible_assignments = 0
    capacity_violations = 0
    shelter_caps = {s.shelter_id: s.available_beds for s in shelters}
    team_caps = {t.team_id: t.capacity for t in all_teams}

    history_logs: list[Any] = list(logs_by_date[dates[0]].values())

    for idx in range(1, len(dates)):
        today = dates[idx]
        yesterday = dates[idx - 1]
        today_logs = logs_by_date[today]
        true_counts = {zid: log.actual_people for zid, log in today_logs.items()}
        avg_cold = sum(log.cold_severity for log in today_logs.values()) / max(1, len(today_logs))

        if name == "last_night_locations":
            prev_hotspots = cluster_reports(reports_by_night.get(yesterday, []), eps_meters=500.0)
            targets = [
                {
                    "hotspot_id": hs["hotspot_id"],
                    "zone_id": hs["zone_id"],
                    "location": hs["location"],
                    "latitude": hs["latitude"],
                    "longitude": hs["longitude"],
                    "expected_people": hs["expected_people"],
                    "children": hs["children"],
                    "elderly": hs["elderly"],
                    "disability": hs["disability"],
                    "confidence": hs["confidence"],
                }
                for hs in prev_hotspots
            ]
        elif name == "forecast_driven":
            forecaster = PoissonGammaForecaster()
            forecaster.fit(history_logs)
            targets = []
            for zid in sorted(today_logs.keys()):
                pred = forecaster.predict_zone(zid, today_logs[zid].cold_severity)
                lat, lon = zone_coords[zid]
                targets.append(
                    {
                        "hotspot_id": f"fc_{today}_{zid}",
                        "zone_id": zid,
                        "location": zid,
                        "latitude": lat,
                        "longitude": lon,
                        "expected_people": pred["expected_people"],
                        "children": False,
                        "elderly": False,
                        "disability": False,
                        "confidence": "medium",
                    }
                )
        elif name == "oracle":
            targets = []
            for zid in sorted(today_logs.keys()):
                lat, lon = zone_coords[zid]
                targets.append(
                    {
                        "hotspot_id": f"or_{today}_{zid}",
                        "zone_id": zid,
                        "location": zid,
                        "latitude": lat,
                        "longitude": lon,
                        "expected_people": true_counts[zid],
                        "children": False,
                        "elderly": False,
                        "disability": False,
                        "confidence": "high",
                    }
                )
        else:
            raise ValueError(f"Unknown strategy: {name}")

        ranked = rank_hotspots(targets, cold_severity=avg_cold)
        plan = create_dispatch_plan(ranked, all_teams, shelters, provider=provider)

        # Verify shelter capacity and team capacity constraints.
        for sid, reserved in plan["shelter_beds_reserved"].items():
            if reserved > shelter_caps.get(sid, 0):
                capacity_violations += 1

        team_used: dict[str, int] = defaultdict(int)
        zone_assigned: dict[str, int] = defaultdict(int)
        for asgn in plan["assignments"]:
            total_assignments += 1
            tid = asgn["team_id"]
            sid = asgn["shelter_id"]
            count = int(asgn["people_to_help"])
            team_used[tid] += count
            if team_used[tid] <= team_caps.get(tid, 0) and plan["shelter_beds_reserved"].get(sid, 0) <= shelter_caps.get(sid, 0):
                feasible_assignments += 1

            zid = asgn.get("zone_id")
            if zid is not None:
                zone_assigned[zid] += count

            total_team_minutes += (
                float(asgn["travel_to_hotspot_min"])
                + float(asgn["travel_hotspot_to_shelter_min"])
                + HANDLING_MINUTES_PER_LEG
            )

        # Actual people reached at each zone is bounded by true people present.
        for zid, assigned_count in zone_assigned.items():
            total_people_reached += min(assigned_count, true_counts.get(zid, 0))

        # Advance strictly causal history after night t completes.
        history_logs.extend(today_logs.values())

    team_hours = total_team_minutes / 60.0
    reached_per_hour = total_people_reached / team_hours if team_hours > 0 else 0.0
    feasibility = feasible_assignments / total_assignments if total_assignments > 0 else 1.0

    return {
        "strategy": name,
        "nights_evaluated": len(dates) - 1,
        "total_people_reached": total_people_reached,
        "total_team_hours": round(team_hours, 2),
        "people_reached_per_team_hour": round(reached_per_hour, 3),
        "shelter_capacity_violations": capacity_violations,
        "assignment_feasibility": round(feasibility, 4),
    }


def run_simulation() -> dict[str, Any]:
    """Run the 3-strategy simulation over the local synthetic dataset."""
    repo = LocalJSONRepository()
    logs = repo.list_nightly_logs()
    reports = repo.list_reports()
    raw_teams = repo.list_teams()
    shelters = repo.list_shelters()

    # Reset all 5 teams to available each simulated night (fresh nightly shift).
    sim_teams = [
        Team(t.team_id, t.team_name, t.capacity, "available", None, t.is_synthetic)
        for t in raw_teams
    ]

    logs_by_date: dict[str, dict[str, Any]] = defaultdict(dict)
    for log in logs:
        logs_by_date[log.date][log.zone_id] = log
    dates = sorted(logs_by_date.keys())

    reports_by_night: dict[str, list[Any]] = defaultdict(list)
    zone_latlon: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for rep in reports:
        night = assign_night_key(rep.timestamp)
        if night is not None:
            reports_by_night[night].append(rep)
        zone_latlon[rep.zone_id].append((rep.latitude, rep.longitude))

    zone_coords = {
        zid: (
            sum(p[0] for p in pts) / len(pts),
            sum(p[1] for p in pts) / len(pts),
        )
        for zid, pts in zone_latlon.items()
    }

    provider = HaversineTravelTime()
    results = [
        _evaluate_strategy(
            name=strategy,
            dates=dates,
            logs_by_date=logs_by_date,
            zone_coords=zone_coords,
            reports_by_night=reports_by_night,
            all_teams=sim_teams,
            shelters=shelters,
            provider=provider,
        )
        for strategy in ("last_night_locations", "forecast_driven", "oracle")
    ]

    return {
        "data_label": "SYNTHETIC",
        "source_note": (
            "SYNTHETIC simulation produced by our own code on data/synthetic/. "
            "All 5 teams reset to available at the start of each night. "
            f"Team-hours include haversine travel estimates plus {HANDLING_MINUTES_PER_LEG:.0f} min handling per leg."
        ),
        "strategies": results,
    }


def main() -> None:
    report = run_simulation()
    print(f"=== 30-Night Dispatch Strategy Simulation [{report['data_label']}] ===")
    print(report["source_note"])
    print()
    for row in report["strategies"]:
        print(
            f"  {row['strategy']:22s} | reached={row['total_people_reached']:4d} "
            f"| team_hrs={row['total_team_hours']:6.2f} "
            f"| reached/team_hr={row['people_reached_per_team_hour']:6.3f} "
            f"| shelter_violations={row['shelter_capacity_violations']} "
            f"| feasibility={row['assignment_feasibility'] * 100:5.1f}%"
        )


if __name__ == "__main__":
    main()
