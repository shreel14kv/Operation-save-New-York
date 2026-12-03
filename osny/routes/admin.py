"""System Administrator Governance Console."""

from __future__ import annotations

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for

from osny.db import get_db
from osny.services.analytics import get_board_summary, get_recent_activity
from osny.utils.auth_guards import role_required

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/dashboard")
@role_required("admin")
def dashboard():
    """System administration overview: user governance, provider integration status, and audit."""
    db = get_db()
    summary = get_board_summary()
    recent_activity = get_recent_activity(limit=10)

    users = [
        dict(r)
        for r in db.execute(
            """
            SELECT u.*, t.name AS team_name, t.code AS team_code
            FROM users u
            LEFT JOIN teams t ON u.team_id = t.id
            ORDER BY u.created_at DESC, u.id ASC
            """
        ).fetchall()
    ]

    role_counts = {}
    for u in users:
        role_counts[u["role"]] = role_counts.get(u["role"], 0) + 1

    teams = [
        dict(r)
        for r in db.execute("SELECT * FROM teams ORDER BY status ASC, name ASC").fetchall()
    ]

    cfg = current_app.config
    provider_status = {
        "smtp_configured": bool(cfg.get("SMTP_HOST")),
        "smtp_host": cfg.get("SMTP_HOST") or "Not configured",
        "twilio_configured": bool(
            cfg.get("TWILIO_ACCOUNT_SID")
            and cfg.get("TWILIO_AUTH_TOKEN")
            and cfg.get("TWILIO_FROM_NUMBER")
        ),
        "sms_webhook_configured": bool(cfg.get("SMS_WEBHOOK_URL")),
        "worker_enabled": bool(cfg.get("NOTIFICATION_WORKER_ENABLED", True)),
        "batch_size": int(cfg.get("NOTIFICATION_BATCH_SIZE", 50)),
    }

    return render_template(
        "admin/dashboard.html",
        summary=summary,
        recent_activity=recent_activity,
        users=users,
        role_counts=role_counts,
        teams=teams,
        provider_status=provider_status,
    )


@admin_bp.route("/users/<int:user_id>/role", methods=["POST"])
@role_required("admin")
def update_user_role(user_id: int):
    """Update a user's role or assigned squad."""
    db = get_db()
    target = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if target is None:
        abort(404)

    new_role = (request.form.get("role") or "").strip()
    team_id_raw = (request.form.get("team_id") or "").strip()
    if new_role not in ("citizen", "reporter", "volunteer", "coordinator", "responder", "admin"):
        flash("Invalid role specified.", "danger")
        return redirect(url_for("admin.dashboard"))

    if target["id"] == g.user["id"] and new_role != "admin":
        flash("Administrators cannot demote their own active session account.", "warning")
        return redirect(url_for("admin.dashboard"))

    team_id = int(team_id_raw) if team_id_raw.isdigit() else None
    if new_role == "responder" and team_id is None:
        flash("Responder accounts require an assigned squad.", "warning")
        return redirect(url_for("admin.dashboard"))

    db.execute(
        "UPDATE users SET role = ?, team_id = ? WHERE id = ?",
        (new_role, team_id if new_role in ("responder", "coordinator") else None, user_id),
    )
    db.commit()
    flash(f"Updated role for {target['full_name']} to '{new_role}'.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/users/<int:user_id>/toggle", methods=["POST"])
@role_required("admin")
def toggle_user_active(user_id: int):
    """Activate or deactivate a user account."""
    db = get_db()
    target = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if target is None:
        abort(404)
    if target["id"] == g.user["id"]:
        flash("Cannot deactivate your own signed-in administrator account.", "warning")
        return redirect(url_for("admin.dashboard"))

    next_state = 0 if target["is_active"] else 1
    db.execute("UPDATE users SET is_active = ? WHERE id = ?", (next_state, user_id))
    db.commit()
    flash(
        f"Account '{target['username']}' is now {'Active' if next_state else 'Deactivated'}.",
        "info",
    )
    return redirect(url_for("admin.dashboard"))
