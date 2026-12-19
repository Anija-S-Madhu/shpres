"""Hotspot clustering API routes."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from backend.database.repositories import get_repository
from backend.ml.clustering import assign_night_key, cluster_reports
from backend.utils.exceptions import ValidationError

hotspots_bp = Blueprint("hotspots", __name__)


def _parse_optional_eps(raw_value: str | None) -> float | None:
    if raw_value is None:
        return None
    try:
        eps = float(raw_value)
    except ValueError as exc:
        raise ValidationError("eps_m must be a valid positive number.") from exc
    if eps <= 0:
        raise ValidationError("eps_m must be > 0.")
    return eps


@hotspots_bp.get("/api/hotspots")
def get_hotspots():
    """Cluster outreach reports into hotspots and return aggregated estimates.

    Optional query params:
      - ``night``: YYYY-MM-DD (defaults to latest available night) or ``all``.
      - ``eps_m``: DBSCAN radius in metres (defaults to config value).
    """
    raw_night = request.args.get("night")
    raw_eps = request.args.get("eps_m")

    try:
        eps_m = _parse_optional_eps(raw_eps)
    except ValidationError as exc:
        return jsonify({"status": "error", "error": "Bad Request", "message": str(exc)}), 400

    repo = get_repository(current_app.config)
    reports = repo.list_reports()
    if not reports:
        return (
            jsonify(
                {
                    "status": "success",
                    "night": raw_night,
                    "eps_meters": eps_m or current_app.config["CLUSTER_EPS_METERS"],
                    "hotspot_count": 0,
                    "is_synthetic": False,
                    "hotspots": [],
                }
            ),
            200,
        )

    tz_name = current_app.config["CLUSTER_TIME_WINDOW_TZ"]
    start_hour = current_app.config["CLUSTER_NIGHT_START_HOUR"]
    end_hour = current_app.config["CLUSTER_NIGHT_END_HOUR"]

    if raw_night is None:
        night_keys = [
            key
            for r in reports
            if (key := assign_night_key(r.timestamp, start_hour=start_hour, end_hour=end_hour, tz_name=tz_name))
            is not None
        ]
        night_filter = max(night_keys) if night_keys else None
    elif raw_night.strip().lower() == "all":
        night_filter = None
    else:
        night_filter = raw_night.strip()

    try:
        hotspots = cluster_reports(
            reports,
            eps_meters=eps_m,
            night_filter=night_filter,
            config=current_app.config,
        )
    except ValidationError as exc:
        return jsonify({"status": "error", "error": "Bad Request", "message": str(exc)}), 400

    return (
        jsonify(
            {
                "status": "success",
                "night": night_filter if night_filter is not None else "all",
                "eps_meters": eps_m or current_app.config["CLUSTER_EPS_METERS"],
                "aggregation_note": (
                    "Counts use median of report min/max/midpoint values (not sum), "
                    "because DBSCAN proximity does not prove distinct individuals."
                ),
                "is_synthetic": any(h["is_synthetic"] for h in hotspots),
                "hotspot_count": len(hotspots),
                "hotspots": hotspots,
            }
        ),
        200,
    )
