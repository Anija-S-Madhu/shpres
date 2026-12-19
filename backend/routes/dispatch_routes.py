"""Dispatch planning, human approval, rerouting, observations, and analytics routes."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from flask import Blueprint, current_app, jsonify, request

from backend.database.models import Team
from backend.database.repositories import LocalJSONRepository
from backend.ml.clustering import assign_night_key, cluster_reports
from backend.ml.cold_severity import calculate_cold_severity
from backend.ml.evaluation import rolling_backtest
from backend.ml.forecasting import PoissonGammaForecaster
from backend.ml.priority import rank_hotspots
from backend.ml.routing import create_dispatch_plan, reroute
from backend.services.bedrock_service import generate_briefing, render_briefing_template
from backend.services.location_service import HaversineTravelTime
from backend.services.weather_service import fetch_weather_forecast
from backend.utils.exceptions import ValidationError, WeatherServiceError

dispatch_bp = Blueprint("dispatch", __name__)


def _get_repo() -> LocalJSONRepository:
    return LocalJSONRepository(data_dir=current_app.config["DATA_DIR"])


def _plan_path() -> Path:
    return Path(current_app.config["DISPATCH_PLAN_PATH"])


def _save_plan(plan: dict[str, Any]) -> None:
    path = _plan_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmp_file:
            tmp_file.write(json.dumps(plan, indent=2) + "\n")
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def _load_plan() -> dict[str, Any] | None:
    path = _plan_path()
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _parse_float(value: Any, name: str) -> float:
    if isinstance(value, bool):
        raise ValidationError(f"{name} must be a valid number.")
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{name} must be a valid number.") from exc


@dispatch_bp.post("/api/dispatch/plan")
def create_plan():
    """Generate and persist a PROPOSED dispatch plan (requires human approval)."""
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        return jsonify({"status": "error", "error": "Bad Request", "message": "Body must be JSON object."}), 400

    raw_sim_temp = body.get("simulate_temp_c", request.args.get("simulate_temp_c"))
    raw_sim_wind = body.get("simulate_wind_kmh", request.args.get("simulate_wind_kmh"))
    raw_night = body.get("night", request.args.get("night"))

    try:
        if raw_sim_temp is not None:
            sim_temp = _parse_float(raw_sim_temp, "simulate_temp_c")
            sim_wind = 0.0 if raw_sim_wind is None else _parse_float(raw_sim_wind, "simulate_wind_kmh")
            cold_severity = calculate_cold_severity(sim_temp, sim_wind, config=current_app.config)
            simulated_scenario = True
        else:
            days = fetch_weather_forecast(config=current_app.config)
            cold_severity = float(days[0]["cold_severity"])
            simulated_scenario = False
    except ValidationError as exc:
        return jsonify({"status": "error", "error": "Bad Request", "message": str(exc)}), 400
    except WeatherServiceError as exc:
        return jsonify({"status": "error", "error": "Weather Service Unavailable", "message": str(exc)}), exc.status_code

    repo = _get_repo()
    reports = repo.list_reports()
    tz_name = current_app.config["CLUSTER_TIME_WINDOW_TZ"]
    start_hour = current_app.config["CLUSTER_NIGHT_START_HOUR"]
    end_hour = current_app.config["CLUSTER_NIGHT_END_HOUR"]

    if raw_night is None and reports:
        night_keys = [
            key
            for r in reports
            if (key := assign_night_key(r.timestamp, start_hour=start_hour, end_hour=end_hour, tz_name=tz_name))
            is not None
        ]
        night_filter = max(night_keys) if night_keys else None
    else:
        night_filter = str(raw_night).strip() if raw_night is not None else None

    hotspots = cluster_reports(reports, night_filter=night_filter, config=current_app.config)
    ranked = rank_hotspots(hotspots, cold_severity=cold_severity, config=current_app.config)

    provider = HaversineTravelTime(config=current_app.config)
    plan = create_dispatch_plan(
        ranked,
        repo.list_teams(),
        repo.list_shelters(),
        provider=provider,
        config=current_app.config,
    )
    plan["night"] = night_filter
    plan["simulated_scenario"] = simulated_scenario
    plan["cold_severity"] = cold_severity
    plan["is_synthetic"] = any(h.get("is_synthetic") for h in hotspots)
    plan["human_approval_required"] = True

    # Attach at most ONE briefing for the lead assignment (no per-assignment loop).
    if plan["assignments"]:
        lead = plan["assignments"][0]
        use_bedrock = (
            current_app.config.get("REPOSITORY_BACKEND") == "dynamodb"
            or bool(body.get("include_briefing", False))
        )
        if use_bedrock:
            plan["briefing"] = generate_briefing(lead, config=current_app.config)
        else:
            plan["briefing"] = {
                "text": render_briefing_template(lead),
                "source": "template",
                "fallback_reason": "local_mode_template",
                "token_usage": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
            }
    else:
        plan["briefing"] = {
            "text": "No team assignments were created for this plan.",
            "source": "template",
            "fallback_reason": "no_assignments",
            "token_usage": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
        }

    _save_plan(plan)
    return jsonify({"status": "success", "plan": plan}), 201


@dispatch_bp.post("/api/dispatch/approve")
def approve_plan():
    """Explicit human approval: mark proposed plan approved and teams assigned."""
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        return jsonify({"status": "error", "error": "Bad Request", "message": "Body must be JSON object."}), 400

    plan = _load_plan()
    if plan is None:
        return jsonify({"status": "error", "error": "Not Found", "message": "No dispatch plan exists to approve."}), 404

    requested_id = body.get("plan_id")
    if requested_id is not None and requested_id != plan.get("plan_id"):
        return jsonify({"status": "error", "error": "Not Found", "message": f"Plan '{requested_id}' not found."}), 404

    if plan.get("status") == "approved":
        return jsonify({"status": "error", "error": "Conflict", "message": "Plan is already approved."}), 409

    repo = _get_repo()
    team_primary_hotspot: dict[str, str] = {}
    for assignment in plan.get("assignments", []):
        assignment["status"] = "approved"
        team_primary_hotspot.setdefault(assignment["team_id"], assignment["hotspot_id"])

    updated_teams: list[str] = []
    for team_id, hotspot_id in team_primary_hotspot.items():
        team = repo.get_team(team_id)
        if team is not None:
            updated = Team(
                team_id=team.team_id,
                team_name=team.team_name,
                capacity=team.capacity,
                status="assigned",
                assigned_hotspot=hotspot_id,
                is_synthetic=team.is_synthetic,
            )
            repo.update_team(updated)
            updated_teams.append(team_id)

    plan["status"] = "approved"
    plan["approved_teams"] = sorted(updated_teams)
    _save_plan(plan)

    return jsonify({"status": "success", "plan": plan}), 200


@dispatch_bp.post("/api/dispatch/reroute")
def reroute_plan():
    """Reroute assignments away from a shelter that became full."""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"status": "error", "error": "Bad Request", "message": "Request body must be a JSON object."}), 400

    shelter_id = body.get("shelter_id")
    if not isinstance(shelter_id, str) or not shelter_id.strip():
        return jsonify({"status": "error", "error": "Bad Request", "message": "shelter_id must be a non-empty string."}), 400

    plan = _load_plan()
    if plan is None:
        return jsonify({"status": "error", "error": "Not Found", "message": "No dispatch plan exists to reroute."}), 404

    repo = _get_repo()
    provider = HaversineTravelTime(config=current_app.config)
    updated_plan = reroute(
        plan,
        shelter_id.strip(),
        repo.list_shelters(),
        provider=provider,
        config=current_app.config,
    )
    _save_plan(updated_plan)

    return jsonify({"status": "success", "plan": updated_plan}), 200


@dispatch_bp.post("/api/observations")
def submit_observation():
    """Record an actual headcount observation and update the Poisson-Gamma model."""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"status": "error", "error": "Bad Request", "message": "Request body must be a JSON object."}), 400

    zone_id = body.get("zone_id")
    cold_severity = body.get("cold_severity")
    actual_people = body.get("actual_people")
    obs_date = body.get("date")
    is_synthetic = body.get("is_synthetic", False)

    if not isinstance(zone_id, str) or not zone_id.strip():
        return jsonify({"status": "error", "error": "Bad Request", "message": "zone_id must be a non-empty string."}), 400
    if not isinstance(is_synthetic, bool):
        return jsonify({"status": "error", "error": "Bad Request", "message": "is_synthetic must be a real boolean."}), 400

    repo = _get_repo()
    forecaster = PoissonGammaForecaster(repository=repo, config=current_app.config)
    forecaster.fit(repo.list_nightly_logs())

    try:
        result = forecaster.update_with_observation(
            zone_id.strip(),
            cold_severity,
            actual_people,
            obs_date=obs_date,
            is_synthetic=is_synthetic,
            persist=True,
        )
    except ValidationError as exc:
        return jsonify({"status": "error", "error": "Bad Request", "message": str(exc)}), 400

    return jsonify({"status": "success", "observation": result}), 201


@dispatch_bp.get("/api/analytics")
def get_analytics():
    """Return rolling one-step-ahead backtest metrics (labelled synthetic when applicable)."""
    repo = _get_repo()
    logs = repo.list_nightly_logs()
    summary = rolling_backtest(logs, config=current_app.config)
    summary_without_rows = {k: v for k, v in summary.items() if k != "predictions"}
    return (
        jsonify(
            {
                "status": "success",
                "analytics": summary_without_rows,
                "note": (
                    "Metrics reflect a rolling no-leakage backtest on the stored logs. "
                    "When data_label is SYNTHETIC, these are not real-world accuracy results."
                ),
            }
        ),
        200,
    )
