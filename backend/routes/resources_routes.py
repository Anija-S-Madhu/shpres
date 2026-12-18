"""Resource routes for shelters and outreach teams."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from backend.database.repositories import LocalJSONRepository
from backend.utils.exceptions import (
    InsufficientCapacityError,
    NotFoundError,
    ValidationError,
)

resources_bp = Blueprint("resources", __name__)


def _get_repo() -> LocalJSONRepository:
    return LocalJSONRepository(data_dir=current_app.config["DATA_DIR"])


@resources_bp.get("/api/shelters")
def list_shelters():
    """Return all shelters with derived ``available_beds``."""
    repo = _get_repo()
    shelters = [s.to_dict(include_derived=True) for s in repo.list_shelters()]
    return (
        jsonify(
            {
                "status": "success",
                "count": len(shelters),
                "is_synthetic": any(s["is_synthetic"] for s in shelters),
                "shelters": shelters,
            }
        ),
        200,
    )


@resources_bp.post("/api/shelters/update")
def update_shelter_beds():
    """Adjust shelter occupancy via ``bed_delta`` (+ occupy, - release)."""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return (
            jsonify(
                {
                    "status": "error",
                    "error": "Bad Request",
                    "message": "Request body must be a JSON object.",
                }
            ),
            400,
        )

    shelter_id = body.get("shelter_id")
    bed_delta = body.get("bed_delta")

    if not isinstance(shelter_id, str) or not shelter_id.strip():
        return (
            jsonify(
                {
                    "status": "error",
                    "error": "Bad Request",
                    "message": "shelter_id must be a non-empty string.",
                }
            ),
            400,
        )

    repo = _get_repo()
    try:
        updated = repo.update_shelter_beds(shelter_id.strip(), bed_delta)
    except InsufficientCapacityError as exc:
        return (
            jsonify({"status": "error", "error": "Conflict", "message": str(exc)}),
            409,
        )
    except NotFoundError as exc:
        return (
            jsonify({"status": "error", "error": "Not Found", "message": str(exc)}),
            404,
        )
    except ValidationError as exc:
        return (
            jsonify({"status": "error", "error": "Bad Request", "message": str(exc)}),
            400,
        )

    return (
        jsonify(
            {
                "status": "success",
                "shelter": updated.to_dict(include_derived=True),
            }
        ),
        200,
    )


@resources_bp.get("/api/teams")
def list_teams():
    """Return all outreach teams and their current status."""
    repo = _get_repo()
    teams = [t.to_dict() for t in repo.list_teams()]
    return (
        jsonify(
            {
                "status": "success",
                "count": len(teams),
                "is_synthetic": any(t["is_synthetic"] for t in teams),
                "teams": teams,
            }
        ),
        200,
    )
