"""Nearest-neighbor dispatch routing HEURISTIC with capacity constraints.

NOTE: This module implements a greedy nearest-neighbor heuristic with capacity
constraints. It is NOT globally optimal. Travel times from
``HaversineTravelTime`` are estimates, not live road navigation.

All dispatch plans are created with ``status="proposed"`` and require explicit
human approval before teams are marked ``assigned``.
"""

from __future__ import annotations

import copy
from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from typing import Any

from backend.config import Config
from backend.database.models import Shelter, Team
from backend.services.location_service import HaversineTravelTime, TravelTimeProvider


def _resolve_setting(config: Any, key: str) -> float:
    if isinstance(config, dict):
        return float(config.get(key, getattr(Config, key)))
    if config is not None:
        return float(getattr(config, key, getattr(Config, key)))
    return float(getattr(Config, key))


def _hotspot_expected_people(hotspot: Mapping[str, Any]) -> int:
    if "expected_people" in hotspot and hotspot["expected_people"] is not None:
        return max(0, int(round(float(hotspot["expected_people"]))))
    components = hotspot.get("components")
    if isinstance(components, Mapping) and components.get("P") is not None:
        return max(0, int(round(float(components["P"]))))
    return 0


def _hotspot_point(hotspot: Mapping[str, Any]) -> tuple[float, float]:
    return (float(hotspot["latitude"]), float(hotspot["longitude"]))


def _assign_to_shelters(
    *,
    people_to_place: int,
    hotspot_point: tuple[float, float],
    shelters_by_id: dict[str, Shelter],
    remaining_beds: dict[str, int],
    provider: TravelTimeProvider,
    exclude_shelter_id: str | None = None,
) -> tuple[list[tuple[Shelter, int, float, bool]], int]:
    """Allocate people to nearest shelter(s) with remaining beds.

    Returns ``(allocations, unsheltered_remaining)`` where each allocation is
    ``(shelter, count, travel_minutes, is_split)``.
    """
    candidates: list[tuple[float, str, Shelter]] = []
    for sid, shelter in shelters_by_id.items():
        if exclude_shelter_id is not None and sid == exclude_shelter_id:
            continue
        if remaining_beds.get(sid, 0) <= 0:
            continue
        t_min = provider.travel_minutes(
            hotspot_point, (shelter.latitude, shelter.longitude)
        )
        candidates.append((t_min, sid, shelter))

    candidates.sort(key=lambda item: (item[0], item[1]))
    if not candidates:
        return [], people_to_place

    # Prefer a single nearest shelter that can take the entire group.
    for t_min, sid, shelter in candidates:
        if remaining_beds[sid] >= people_to_place:
            remaining_beds[sid] -= people_to_place
            return [(shelter, people_to_place, t_min, False)], 0

    # Otherwise split greedily across nearest shelters with free beds.
    allocations: list[tuple[Shelter, int, float, bool]] = []
    remaining = people_to_place
    for t_min, sid, shelter in candidates:
        if remaining <= 0:
            break
        free = remaining_beds[sid]
        if free <= 0:
            continue
        take = min(remaining, free)
        remaining_beds[sid] -= take
        remaining -= take
        allocations.append((shelter, take, t_min, True))

    return allocations, remaining


def _recompute_plan_totals(plan: dict[str, Any]) -> None:
    reserved: dict[str, int] = defaultdict(int)
    total_assigned = 0
    for item in plan["assignments"]:
        count = int(item["people_to_help"])
        reserved[item["shelter_id"]] += count
        total_assigned += count

    unsheltered_total = sum(
        int(entry.get("unsheltered_remaining", 0))
        for entry in plan["unassigned_hotspots"]
    )
    plan["shelter_beds_reserved"] = dict(sorted(reserved.items()))
    plan["total_people_assigned"] = total_assigned
    plan["unsheltered_remaining"] = unsheltered_total


def create_dispatch_plan(
    ranked_hotspots: Iterable[Mapping[str, Any]],
    teams: Iterable[Team],
    shelters: Iterable[Shelter],
    provider: TravelTimeProvider | None = None,
    *,
    team_locations: Mapping[str, tuple[float, float]] | None = None,
    plan_id: str | None = None,
    config: Any = None,
) -> dict[str, Any]:
    """Create a proposed dispatch plan via nearest-neighbor capacity heuristic.

    Inputs are never mutated. Remaining team capacity and shelter free beds are
    tracked in working copies to prevent over-capacity assignments and double-
    booking of the last shelter beds.
    """
    travel_provider = provider or HaversineTravelTime(config=config)
    depot = (
        _resolve_setting(config, "ROUTING_DEFAULT_DEPOT_LAT"),
        _resolve_setting(config, "ROUTING_DEFAULT_DEPOT_LON"),
    )
    team_pos_map = team_locations or {}

    available_teams = {
        team.team_id: team
        for team in teams
        if team.status == "available" and team.capacity > 0
    }
    remaining_team_cap = {tid: t.capacity for tid, t in available_teams.items()}

    shelters_by_id = {
        shelter.shelter_id: shelter
        for shelter in shelters
        if shelter.available_beds > 0
    }
    remaining_beds = {sid: s.available_beds for sid, s in shelters_by_id.items()}

    assignments: list[dict[str, Any]] = []
    unassigned_hotspots: list[dict[str, Any]] = []
    assignment_counter = 1

    # Hotspots are processed strictly in priority order as supplied.
    for hotspot in ranked_hotspots:
        hotspot_id = str(hotspot["hotspot_id"])
        people_needed = _hotspot_expected_people(hotspot)
        if people_needed <= 0:
            continue

        hs_point = _hotspot_point(hotspot)
        priority_rank = hotspot.get("rank")

        eligible_teams: list[tuple[float, str, Team]] = []
        for tid, team in available_teams.items():
            if remaining_team_cap[tid] <= 0:
                continue
            origin = team_pos_map.get(tid, depot)
            t_min = travel_provider.travel_minutes(origin, hs_point)
            eligible_teams.append((t_min, tid, team))

        if not eligible_teams:
            unassigned_hotspots.append(
                {
                    "hotspot_id": hotspot_id,
                    "zone_id": hotspot.get("zone_id"),
                    "people_needed": people_needed,
                    "unsheltered_remaining": people_needed,
                    "reason": "no_available_team_with_capacity",
                }
            )
            continue

        eligible_teams.sort(key=lambda item: (item[0], item[1]))
        travel_to_hs, chosen_tid, chosen_team = eligible_teams[0]
        team_can_help = min(people_needed, remaining_team_cap[chosen_tid])

        allocations, unsheltered_after_beds = _assign_to_shelters(
            people_to_place=team_can_help,
            hotspot_point=hs_point,
            shelters_by_id=shelters_by_id,
            remaining_beds=remaining_beds,
            provider=travel_provider,
        )

        helped_total = sum(count for _, count, _, _ in allocations)
        remaining_team_cap[chosen_tid] -= helped_total

        for shelter, count, travel_to_shelter, is_split in allocations:
            reasons = [
                f"priority_rank={priority_rank}" if priority_rank is not None else "priority_order",
                "nearest_available_team_heuristic",
                "nearest_shelter_with_beds_heuristic",
            ]
            if is_split:
                reasons.append("split_across_shelters")
            if hotspot.get("rank_adjusted"):
                reasons.append("vulnerability_anti_burial_promoted")

            assignments.append(
                {
                    "assignment_id": f"asgn_{assignment_counter:03d}",
                    "team_id": chosen_team.team_id,
                    "team_name": chosen_team.team_name,
                    "hotspot_id": hotspot_id,
                    "zone_id": hotspot.get("zone_id"),
                    "hotspot_location": {
                        "latitude": hs_point[0],
                        "longitude": hs_point[1],
                        "name": hotspot.get("location"),
                    },
                    "shelter_id": shelter.shelter_id,
                    "shelter_name": shelter.name,
                    "people_to_help": count,
                    "travel_to_hotspot_min": travel_to_hs,
                    "travel_hotspot_to_shelter_min": travel_to_shelter,
                    "status": "proposed",
                    "reasons": reasons,
                }
            )
            assignment_counter += 1

        if unsheltered_after_beds > 0:
            bed_reason = (
                "no_available_shelters"
                if not shelters_by_id
                else "insufficient_shelter_beds"
            )
            unassigned_hotspots.append(
                {
                    "hotspot_id": hotspot_id,
                    "zone_id": hotspot.get("zone_id"),
                    "people_needed": people_needed,
                    "unsheltered_remaining": unsheltered_after_beds,
                    "reason": bed_reason,
                }
            )

        leftover_capacity_gap = people_needed - team_can_help
        if leftover_capacity_gap > 0:
            unassigned_hotspots.append(
                {
                    "hotspot_id": hotspot_id,
                    "zone_id": hotspot.get("zone_id"),
                    "people_needed": people_needed,
                    "unsheltered_remaining": leftover_capacity_gap,
                    "reason": "team_capacity_limit",
                }
            )

    created_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    plan = {
        "plan_id": plan_id or f"plan_{created_at.replace(':', '').replace('-', '')}",
        "created_at": created_at,
        "status": "proposed",
        "algorithm": "nearest-neighbor heuristic with capacity constraints (not globally optimal)",
        "travel_time_source": type(travel_provider).__name__,
        "assignments": assignments,
        "unassigned_hotspots": unassigned_hotspots,
        "changes": [],
    }
    _recompute_plan_totals(plan)
    return plan


def reroute(
    plan: Mapping[str, Any],
    shelter_id_now_full: str,
    shelters: Iterable[Shelter],
    provider: TravelTimeProvider | None = None,
    *,
    config: Any = None,
) -> dict[str, Any]:
    """Reassign only assignments bound for ``shelter_id_now_full``.

    Unaffected assignments are left completely untouched, and their reserved
    beds are subtracted from the working bed inventory so reassigned groups
    never double-book already allocated beds.
    """
    travel_provider = provider or HaversineTravelTime(config=config)
    updated_plan = copy.deepcopy(dict(plan))

    shelters_by_id = {shelter.shelter_id: shelter for shelter in shelters}
    remaining_beds = {
        sid: (0 if sid == shelter_id_now_full else shelter.available_beds)
        for sid, shelter in shelters_by_id.items()
    }

    unaffected: list[dict[str, Any]] = []
    affected: list[dict[str, Any]] = []

    for assignment in updated_plan.get("assignments", []):
        if assignment["shelter_id"] == shelter_id_now_full:
            affected.append(assignment)
        else:
            unaffected.append(assignment)
            sid = assignment["shelter_id"]
            if sid in remaining_beds:
                remaining_beds[sid] = max(
                    0, remaining_beds[sid] - int(assignment["people_to_help"])
                )

    next_counter = len(updated_plan.get("assignments", [])) + 1
    changes: list[dict[str, Any]] = []

    for old in affected:
        people = int(old["people_to_help"])
        hs_loc = old["hotspot_location"]
        hs_point = (float(hs_loc["latitude"]), float(hs_loc["longitude"]))

        allocations, unsheltered = _assign_to_shelters(
            people_to_place=people,
            hotspot_point=hs_point,
            shelters_by_id=shelters_by_id,
            remaining_beds=remaining_beds,
            provider=travel_provider,
            exclude_shelter_id=shelter_id_now_full,
        )

        for new_shelter, count, travel_to_shelter, is_split in allocations:
            new_reasons = [
                r for r in old.get("reasons", []) if r != "split_across_shelters"
            ]
            new_reasons.append(f"rerouted_from={shelter_id_now_full}")
            if is_split:
                new_reasons.append("split_across_shelters")

            new_assignment = {
                "assignment_id": f"asgn_{next_counter:03d}",
                "team_id": old["team_id"],
                "team_name": old.get("team_name"),
                "hotspot_id": old["hotspot_id"],
                "zone_id": old.get("zone_id"),
                "hotspot_location": old["hotspot_location"],
                "shelter_id": new_shelter.shelter_id,
                "shelter_name": new_shelter.name,
                "people_to_help": count,
                "travel_to_hotspot_min": old["travel_to_hotspot_min"],
                "travel_hotspot_to_shelter_min": travel_to_shelter,
                "status": old["status"],
                "reasons": new_reasons,
            }
            unaffected.append(new_assignment)
            next_counter += 1

            changes.append(
                {
                    "action": "rerouted",
                    "team_id": old["team_id"],
                    "hotspot_id": old["hotspot_id"],
                    "old_shelter_id": shelter_id_now_full,
                    "new_shelter_id": new_shelter.shelter_id,
                    "people_moved": count,
                    "reason": f"shelter '{shelter_id_now_full}' became full",
                }
            )

        if unsheltered > 0:
            updated_plan["unassigned_hotspots"].append(
                {
                    "hotspot_id": old["hotspot_id"],
                    "zone_id": old.get("zone_id"),
                    "people_needed": people,
                    "unsheltered_remaining": unsheltered,
                    "reason": "reroute_insufficient_beds",
                }
            )
            changes.append(
                {
                    "action": "unsheltered",
                    "team_id": old["team_id"],
                    "hotspot_id": old["hotspot_id"],
                    "old_shelter_id": shelter_id_now_full,
                    "new_shelter_id": None,
                    "people_moved": unsheltered,
                    "reason": "no remaining shelter beds during reroute",
                }
            )

    updated_plan["assignments"] = unaffected
    updated_plan["changes"] = changes
    _recompute_plan_totals(updated_plan)
    return updated_plan
