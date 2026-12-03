"""Website Notification Center, history, emergency alert details, and user preferences."""

from __future__ import annotations

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from osny.db import get_db, utc_now_iso
from osny.services.notification_service import ensure_user_preferences
from osny.utils.auth_guards import login_required
from osny.utils.constants import (
    NYC_BOROUGH_CENTERS,
    NYC_LOCALITIES,
    SAFETY_INSTRUCTIONS_BY_TYPE,
    SEVERITIES,
)

notifications_bp = Blueprint("notifications", __name__, url_prefix="/notifications")


@notifications_bp.route("/")
@login_required
def index():
    """Display the authenticated user's notification history and unread alerts."""
    db = get_db()
    filter_state = (request.args.get("filter") or "all").strip()

    sql = """
        SELECT n.*, i.tracking_code, i.incident_type, i.status AS incident_status
        FROM notifications n
        LEFT JOIN incidents i ON n.incident_id = i.id
        WHERE n.user_id = ?
    """
    if filter_state == "unread":
        sql += " AND n.is_read = 0"
    sql += " ORDER BY n.created_at DESC, n.id DESC"

    items = [dict(r) for r in db.execute(sql, (g.user["id"],)).fetchall()]
    unread_count = db.execute(
        "SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0",
        (g.user["id"],),
    ).fetchone()[0]

    return render_template(
        "notifications/index.html",
        notifications=items,
        unread_count=unread_count,
        filter_state=filter_state,
    )


@notifications_bp.route("/<int:notification_id>")
@login_required
def detail(notification_id: int):
    """Mark a notification read and present full emergency & safety details."""
    db = get_db()
    row = db.execute(
        "SELECT * FROM notifications WHERE id = ?",
        (notification_id,),
    ).fetchone()
    if row is None:
        abort(404)
    if row["user_id"] != g.user["id"]:
        abort(403)

    if not row["is_read"]:
        now = utc_now_iso()
        db.execute(
            "UPDATE notifications SET is_read = 1, read_at = ? WHERE id = ?",
            (now, notification_id),
        )
        db.commit()
        row = db.execute("SELECT * FROM notifications WHERE id = ?", (notification_id,)).fetchone()

    incident = None
    safety_tips = []
    if row["incident_id"]:
        inc_row = db.execute(
            """
            SELECT i.*, t.name AS assigned_team_name, t.code AS assigned_team_code
            FROM incidents i
            LEFT JOIN teams t ON i.assigned_team_id = t.id
            WHERE i.id = ?
            """,
            (row["incident_id"],),
        ).fetchone()
        if inc_row:
            incident = dict(inc_row)
            safety_tips = SAFETY_INSTRUCTIONS_BY_TYPE.get(
                incident["incident_type"],
                ["Follow official NYC emergency alerts and keep emergency corridors clear."],
            )

    return render_template(
        "notifications/detail.html",
        notification=dict(row),
        incident=incident,
        safety_tips=safety_tips,
    )


@notifications_bp.route("/<int:notification_id>/read", methods=["POST"])
@login_required
def mark_read(notification_id: int):
    """Mark single notification read."""
    db = get_db()
    row = db.execute("SELECT user_id FROM notifications WHERE id = ?", (notification_id,)).fetchone()
    if row is None:
        abort(404)
    if row["user_id"] != g.user["id"]:
        abort(403)

    db.execute(
        "UPDATE notifications SET is_read = 1, read_at = ? WHERE id = ? AND is_read = 0",
        (utc_now_iso(), notification_id),
    )
    db.commit()
    return redirect(request.referrer or url_for("notifications.index"))


@notifications_bp.route("/mark-all-read", methods=["POST"])
@login_required
def mark_all_read():
    """Mark all notifications read for current user."""
    db = get_db()
    db.execute(
        "UPDATE notifications SET is_read = 1, read_at = ? WHERE user_id = ? AND is_read = 0",
        (utc_now_iso(), g.user["id"]),
    )
    db.commit()
    flash("All notifications marked as read.", "success")
    return redirect(url_for("notifications.index"))


@notifications_bp.route("/preferences", methods=["GET", "POST"])
@login_required
def preferences():
    """Manage user locality, mobile number, channel opt-ins, and consent compliance."""
    db = get_db()
    prefs = ensure_user_preferences(g.user["id"])

    if request.method == "POST":
        borough = (request.form.get("borough") or g.user["borough"]).strip()
        locality = (request.form.get("locality") or g.user["locality"]).strip()
        custom_locality = (request.form.get("custom_locality") or "").strip()
        if locality == "__custom__" and custom_locality:
            locality = custom_locality
        mobile_number = (request.form.get("mobile_number") or "").strip()

        in_app_enabled = 1 if request.form.get("in_app_enabled") == "on" else 0
        email_enabled = 1 if request.form.get("email_enabled") == "on" else 0
        sms_enabled = 1 if request.form.get("sms_enabled") == "on" else 0
        sms_consent = 1 if request.form.get("sms_consent_confirmed") == "on" else 0
        critical_ack = 1 if request.form.get("critical_override_ack") == "on" else 0
        min_severity = (request.form.get("min_severity") or "Low").strip()
        if min_severity not in SEVERITIES:
            min_severity = "Low"

        if borough not in NYC_BOROUGH_CENTERS or not locality:
            flash("Please select a valid NYC borough and locality.", "danger")
            return render_template(
                "notifications/preferences.html",
                prefs=prefs,
                boroughs=list(NYC_BOROUGH_CENTERS.keys()),
                localities=NYC_LOCALITIES,
                severities=SEVERITIES,
            ), 400

        if sms_enabled and not sms_consent:
            flash(
                "SMS alerts require explicit SMS consent confirmation. SMS alerts were kept disabled.",
                "warning",
            )
            sms_enabled = 0

        now = utc_now_iso()
        db.execute(
            "UPDATE users SET borough = ?, locality = ?, mobile_number = ? WHERE id = ?",
            (borough, locality, mobile_number or None, g.user["id"]),
        )
        db.execute(
            """
            UPDATE notification_preferences
            SET in_app_enabled = ?,
                email_enabled = ?,
                sms_enabled = ?,
                sms_consent_confirmed = ?,
                sms_consent_at = CASE WHEN ? = 1 THEN COALESCE(sms_consent_at, ?) ELSE NULL END,
                critical_override_ack = ?,
                min_severity = ?,
                updated_at = ?
            WHERE user_id = ?
            """,
            (
                in_app_enabled,
                email_enabled,
                sms_enabled,
                sms_consent,
                sms_consent,
                now,
                critical_ack,
                min_severity,
                now,
                g.user["id"],
            ),
        )
        db.commit()
        flash("Locality and emergency notification preferences saved.", "success")
        return redirect(url_for("notifications.preferences"))

    return render_template(
        "notifications/preferences.html",
        prefs=prefs,
        boroughs=list(NYC_BOROUGH_CENTERS.keys()),
        localities=NYC_LOCALITIES,
        severities=SEVERITIES,
    )
