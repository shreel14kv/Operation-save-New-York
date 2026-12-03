"""Citizen & Registered Resident Dashboard for locality alerts and community safety."""

from __future__ import annotations

from flask import Blueprint, g, render_template

from osny.db import get_db
from osny.services.notification_service import ensure_user_preferences
from osny.services.priority import enrich_and_rank_incidents
from osny.utils.auth_guards import role_required
from osny.utils.constants import SAFETY_INSTRUCTIONS_BY_TYPE

citizen_bp = Blueprint("citizen", __name__, url_prefix="/citizen")


@citizen_bp.route("/dashboard")
@role_required("citizen")
def dashboard():
    """Display local emergency posture, resident notifications, and safety guidance."""
    db = get_db()
    user = g.user
    prefs = ensure_user_preferences(user["id"])

    local_rows = db.execute(
        """
        SELECT i.*, t.name AS assigned_team_name, t.code AS assigned_team_code
        FROM incidents i
        LEFT JOIN teams t ON i.assigned_team_id = t.id
        WHERE i.verification_status = 'Approved'
          AND LOWER(TRIM(i.locality)) = LOWER(TRIM(?))
        ORDER BY i.reported_at DESC
        """,
        (user["locality"],),
    ).fetchall()
    local_incidents = enrich_and_rank_incidents(local_rows)

    city_rows = db.execute(
        """
        SELECT i.*, t.name AS assigned_team_name, t.code AS assigned_team_code
        FROM incidents i
        LEFT JOIN teams t ON i.assigned_team_id = t.id
        WHERE i.verification_status = 'Approved'
          AND i.status != 'Resolved'
        ORDER BY i.reported_at DESC
        LIMIT 8
        """
    ).fetchall()
    city_active = enrich_and_rank_incidents(city_rows)

    my_reports = [
        dict(r)
        for r in db.execute(
            "SELECT * FROM incidents WHERE reporter_id = ? ORDER BY reported_at DESC",
            (user["id"],),
        ).fetchall()
    ]

    my_volunteer_apps = [
        dict(r)
        for r in db.execute(
            "SELECT * FROM volunteer_applications WHERE user_id = ? ORDER BY created_at DESC",
            (user["id"],),
        ).fetchall()
    ]

    recent_alerts = [
        dict(r)
        for r in db.execute(
            """
            SELECT * FROM notifications
            WHERE user_id = ?
            ORDER BY is_read ASC, created_at DESC
            LIMIT 6
            """,
            (user["id"],),
        ).fetchall()
    ]

    return render_template(
        "citizen/dashboard.html",
        prefs=prefs,
        local_incidents=local_incidents,
        city_active=city_active,
        my_reports=my_reports,
        my_volunteer_apps=my_volunteer_apps,
        recent_alerts=recent_alerts,
        safety_guides=SAFETY_INSTRUCTIONS_BY_TYPE,
    )
