"""Report ingestion API routes (Bedrock extraction + manual review flagging)."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from backend.database.repositories import get_repository
from backend.services.report_service import ingest_report_text

reports_bp = Blueprint("reports", __name__)


@reports_bp.post("/api/reports")
def create_report():
    """Extract and ingest a volunteer sighting report from free text."""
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

    text = body.get("text")
    if not isinstance(text, str) or not text.strip():
        return (
            jsonify(
                {
                    "status": "error",
                    "error": "Bad Request",
                    "message": "text must be a non-empty string.",
                }
            ),
            400,
        )

    is_synthetic = body.get("is_synthetic", False)
    if not isinstance(is_synthetic, bool):
        return (
            jsonify(
                {
                    "status": "error",
                    "error": "Bad Request",
                    "message": "is_synthetic must be a real boolean.",
                }
            ),
            400,
        )

    repo = get_repository(current_app.config)
    result = ingest_report_text(
        text,
        timestamp=body.get("timestamp"),
        is_synthetic=is_synthetic,
        repository=repo,
        config=current_app.config,
    )

    if result["needs_manual_review"]:
        return jsonify(result), 422

    return jsonify(result), 201
