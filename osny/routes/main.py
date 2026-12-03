"""Landing page, health endpoint, and shared incident detail timeline route."""

from __future__ import annotations

from flask import Blueprint, abort, g, jsonify, render_template

from osny.db import get_db
from osny.services.analytics import get_board_summary, get_recent_activity
from osny.services.priority import compute_smart_priority, enrich_and_rank_incidents
from osny.utils.auth_guards import login_required
from osny.utils.constants import SAFETY_INSTRUCTIONS_BY_TYPE

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def index():
    """Public Emergency Operations overview showcasing verified data, live map, and updates."""
    db = get_db()
    summary = get_board_summary()
    recent_rows = db.execute(
        """
        SELECT i.*, t.name AS assigned_team_name, t.code AS assigned_team_code
        FROM incidents i
        LEFT JOIN teams t ON i.assigned_team_id = t.id
        WHERE i.verification_status = 'Approved'
        ORDER BY i.reported_at DESC
        LIMIT 8
        """
    ).fetchall()
    ranked_recent = enrich_and_rank_incidents(recent_rows)[:5]
    recent_updates = get_recent_activity(limit=6)
    teams = [
        dict(r)
        for r in db.execute(
            "SELECT id, name, code, specialty, base_borough, base_locality, status, leader_name FROM teams ORDER BY id ASC"
        ).fetchall()
    ]
    return render_template(
        "index.html",
        summary=summary,
        recent_incidents=ranked_recent,
        recent_updates=recent_updates,
        teams=teams,
    )


@main_bp.route("/incidents/<int:incident_id>")
@login_required
def incident_detail(incident_id: int):
    """Display full incident details, priority breakdown, safety instructions, and audit timeline."""
    db = get_db()
    row = db.execute(
        """
        SELECT i.*,
               t.name AS assigned_team_name,
               t.code AS assigned_team_code,
               t.leader_name AS assigned_team_leader,
               u.full_name AS reporter_name
        FROM incidents i
        LEFT JOIN teams t ON i.assigned_team_id = t.id
        LEFT JOIN users u ON i.reporter_id = u.id
        WHERE i.id = ?
        """,
        (incident_id,),
    ).fetchone()
    if row is None:
        abort(404)

    incident = dict(row)
    user = g.user

    is_owner = incident["reporter_id"] == user["id"]
    is_assigned_responder = (
        user["role"] == "responder"
        and user.get("team_id") is not None
        and incident.get("assigned_team_id") == user["team_id"]
    )
    if user["role"] not in ("coordinator", "admin") and not (
        is_owner or is_assigned_responder or incident["verification_status"] == "Approved"
    ):
        abort(403)

    incident.update(compute_smart_priority(incident))

    updates = [
        dict(r)
        for r in db.execute(
            """
            SELECT iu.*, u.full_name AS actor_name, u.role AS actor_role
            FROM incident_updates iu
            LEFT JOIN users u ON iu.user_id = u.id
            WHERE iu.incident_id = ?
            ORDER BY iu.created_at ASC, iu.id ASC
            """,
            (incident_id,),
        ).fetchall()
    ]

    free_teams = []
    if user["role"] in ("coordinator", "admin"):
        free_teams = [
            dict(r)
            for r in db.execute(
                "SELECT * FROM teams WHERE status = 'Free' ORDER BY name ASC"
            ).fetchall()
        ]

    my_volunteer_app = None
    if user["role"] in ("reporter", "citizen", "volunteer"):
        vrow = db.execute(
            "SELECT * FROM volunteer_applications WHERE user_id = ? AND incident_id = ?",
            (user["id"], incident_id),
        ).fetchone()
        if vrow:
            my_volunteer_app = dict(vrow)

    assigned_volunteers_count = db.execute(
        "SELECT COUNT(*) FROM volunteer_assignments WHERE incident_id = ? AND status IN ('Assigned', 'In Progress')",
        (incident_id,),
    ).fetchone()[0]

    safety_tips = SAFETY_INSTRUCTIONS_BY_TYPE.get(
        incident["incident_type"],
        ["Follow official emergency personnel instructions and keep clear of active zones."],
    )

    return render_template(
        "incidents/detail.html",
        incident=incident,
        updates=updates,
        free_teams=free_teams,
        safety_tips=safety_tips,
        my_volunteer_app=my_volunteer_app,
        assigned_volunteers_count=assigned_volunteers_count,
        can_see_reporter_identity=(user["role"] in ("coordinator", "admin") or is_owner),
    )


@main_bp.route("/health")
def health_check():
    """Simple operational health endpoint."""
    return jsonify({"status": "ok", "service": "Operation: Save New York"})
