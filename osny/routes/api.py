"""REST/JSON API endpoints for live NYC map pins, Chart.js analytics, and notification polling."""

from __future__ import annotations

from flask import Blueprint, g, jsonify, request

from osny.db import get_db, utc_now_iso
from osny.services.analytics import get_chart_analytics
from osny.services.priority import enrich_and_rank_incidents
from osny.utils.auth_guards import login_required, role_required

api_bp = Blueprint("api", __name__, url_prefix="/api")


def _build_map_payload(include_volunteer_counts: bool = False) -> dict[str, object]:
    db = get_db()
    status_filter = (request.args.get("status") or "").strip()
    severity_filter = (request.args.get("severity") or "").strip()
    type_filter = (request.args.get("incident_type") or "").strip()

    sql = """
        SELECT i.*,
               t.name AS assigned_team_name,
               t.code AS assigned_team_code,
               (SELECT COUNT(*)
                FROM volunteer_assignments vas
                WHERE vas.incident_id = i.id
                  AND vas.status IN ('Assigned', 'In Progress')) AS volunteer_count
        FROM incidents i
        LEFT JOIN teams t ON i.assigned_team_id = t.id
        WHERE i.verification_status = 'Approved'
    """
    params: list[object] = []
    if status_filter:
        sql += " AND i.status = ?"
        params.append(status_filter)
    if severity_filter:
        sql += " AND i.severity = ?"
        params.append(severity_filter)
    if type_filter:
        sql += " AND i.incident_type = ?"
        params.append(type_filter)

    rows = db.execute(sql, params).fetchall()
    ranked = enrich_and_rank_incidents(rows)

    incidents_payload = []
    for item in ranked:
        payload = {
            "id": item["id"],
            "tracking_code": item["tracking_code"],
            "title": item["title"],
            "incident_type": item["incident_type"],
            "severity": item["severity"],
            "status": item["status"],
            "borough": item["borough"],
            "locality": item["locality"],
            "address": item["address"],
            "latitude": item["latitude"],
            "longitude": item["longitude"],
            "people_affected": item["people_affected"],
            "priority_score": item["total_score"],
            "wait_minutes": item["wait_minutes"],
            "assigned_team_name": item.get("assigned_team_name"),
            "assigned_team_code": item.get("assigned_team_code"),
            "reported_at": item["reported_at"],
            "is_demo": bool(item.get("is_demo", 0)),
        }
        if include_volunteer_counts:
            payload["volunteer_count"] = int(item.get("volunteer_count") or 0)
        incidents_payload.append(payload)

    teams_payload = [
        dict(r)
        for r in db.execute(
            "SELECT id, name, code, specialty, base_borough, base_locality, base_lat, base_lng, status, leader_name FROM teams"
        ).fetchall()
    ]
    return {"incidents": incidents_payload, "teams": teams_payload}


@api_bp.route("/public/map")
def public_map_incidents():
    """Public read-only verified incident locations (no PII) for landing page map."""
    return jsonify(_build_map_payload(include_volunteer_counts=False))


@api_bp.route("/incidents/map")
@login_required
def map_incidents():
    """Authenticated incident markers, volunteer counts, and response bases for Leaflet map."""
    return jsonify(_build_map_payload(include_volunteer_counts=True))


@api_bp.route("/analytics")
@role_required("coordinator", "admin")
def analytics_data():
    """Return aggregated analytics data for Chart.js."""
    return jsonify(get_chart_analytics())


@api_bp.route("/notifications/unread")
@login_required
def unread_notifications():
    """Return unread notification count and latest 5 items for the navbar bell."""
    db = get_db()
    unread_count = db.execute(
        "SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0",
        (g.user["id"],),
    ).fetchone()[0]

    recent = [
        dict(r)
        for r in db.execute(
            """
            SELECT id, incident_id, notification_type, title, message,
                   locality, severity, is_read, created_at
            FROM notifications
            WHERE user_id = ?
            ORDER BY is_read ASC, created_at DESC, id DESC
            LIMIT 5
            """,
            (g.user["id"],),
        ).fetchall()
    ]
    return jsonify({"unread_count": int(unread_count), "recent": recent})


@api_bp.route("/notifications/<int:notification_id>/read", methods=["POST"])
@login_required
def api_mark_read(notification_id: int):
    """AJAX mark notification read."""
    db = get_db()
    row = db.execute("SELECT user_id FROM notifications WHERE id = ?", (notification_id,)).fetchone()
    if row is None:
        return jsonify({"error": "Not found"}), 404
    if row["user_id"] != g.user["id"]:
        return jsonify({"error": "Forbidden"}), 403

    db.execute(
        "UPDATE notifications SET is_read = 1, read_at = ? WHERE id = ? AND is_read = 0",
        (utc_now_iso(), notification_id),
    )
    db.commit()
    return jsonify({"ok": True})
