"""Responder field console strictly scoped to incidents assigned to the responder's team."""

from __future__ import annotations

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from osny.db import get_db, utc_now_iso
from osny.services.priority import enrich_and_rank_incidents
from osny.utils.auth_guards import role_required

responder_bp = Blueprint("responder", __name__, url_prefix="/responder")


@responder_bp.route("/dashboard")
@role_required("responder")
def dashboard():
    """Show ONLY incidents assigned to the current responder's response team."""
    db = get_db()
    team_id = g.user.get("team_id")
    team = None
    assigned_incidents = []

    if team_id is not None:
        team_row = db.execute("SELECT * FROM teams WHERE id = ?", (team_id,)).fetchone()
        if team_row:
            team = dict(team_row)

        rows = db.execute(
            """
            SELECT i.*, t.name AS assigned_team_name, t.code AS assigned_team_code
            FROM incidents i
            JOIN teams t ON i.assigned_team_id = t.id
            WHERE i.assigned_team_id = ?
            ORDER BY i.reported_at DESC
            """,
            (team_id,),
        ).fetchall()
        assigned_incidents = enrich_and_rank_incidents(rows)

    active_assigned = [inc for inc in assigned_incidents if inc["status"] != "Resolved"]
    resolved_assigned = [inc for inc in assigned_incidents if inc["status"] == "Resolved"]

    return render_template(
        "responder/dashboard.html",
        team=team,
        active_incidents=active_assigned,
        resolved_incidents=resolved_assigned,
    )


@responder_bp.route("/incidents/<int:incident_id>/status", methods=["POST"])
@role_required("responder")
def update_status(incident_id: int):
    """Update assigned incident status (Dispatched -> In Progress -> Resolved) from the field."""
    db = get_db()
    team_id = g.user.get("team_id")
    if team_id is None:
        abort(403, description="Responder account has no assigned team.")

    row = db.execute("SELECT * FROM incidents WHERE id = ?", (incident_id,)).fetchone()
    if row is None:
        abort(404)

    incident = dict(row)
    if incident["assigned_team_id"] != team_id:
        abort(403, description="Access denied: responders may only update incidents assigned to their team.")

    new_status = (request.form.get("new_status") or "").strip()
    field_note = (request.form.get("note") or "").strip()

    allowed_transitions = {
        "Dispatched": {"In Progress", "Resolved"},
        "In Progress": {"Resolved"},
    }
    current_status = incident["status"]
    if new_status not in allowed_transitions.get(current_status, set()):
        flash(
            f"Cannot transition incident {incident['tracking_code']} from '{current_status}' to '{new_status}'.",
            "warning",
        )
        return redirect(url_for("responder.dashboard"))

    now = utc_now_iso()
    in_progress_at = incident["in_progress_at"] or (now if new_status in ("In Progress", "Resolved") else None)
    resolved_at = now if new_status == "Resolved" else incident["resolved_at"]

    db.execute(
        """
        UPDATE incidents
        SET status = ?, in_progress_at = ?, resolved_at = ?, updated_at = ?
        WHERE id = ?
        """,
        (new_status, in_progress_at, resolved_at, now, incident_id),
    )

    default_note = (
        f"Field unit updated status from {current_status} to {new_status}."
        if not field_note
        else field_note
    )
    db.execute(
        """
        INSERT INTO incident_updates (
            incident_id, user_id, previous_status, new_status, note, created_at
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        (incident_id, g.user["id"], current_status, new_status, default_note, now),
    )

    # Automatically release team back to Free when all its assigned incidents are resolved
    if new_status == "Resolved":
        remaining_active = db.execute(
            """
            SELECT COUNT(*) FROM incidents
            WHERE assigned_team_id = ? AND status != 'Resolved'
            """,
            (team_id,),
        ).fetchone()[0]
        if remaining_active == 0:
            db.execute("UPDATE teams SET status = 'Free' WHERE id = ?", (team_id,))

    db.commit()
    flash(f"Incident {incident['tracking_code']} updated to '{new_status}'.", "success")
    return redirect(url_for("responder.dashboard"))
