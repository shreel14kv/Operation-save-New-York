"""Session-based authentication, registration, profile, and role landing redirects."""

from __future__ import annotations

from urllib.parse import urlparse

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from osny.db import get_db, utc_now_iso
from osny.services.notification_service import ensure_user_preferences
from osny.utils.auth_guards import login_required, role_home_endpoint
from osny.utils.constants import NYC_BOROUGH_CENTERS, NYC_LOCALITIES

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


def _safe_next_url(next_arg: str | None) -> str | None:
    if not next_arg:
        return None
    parsed = urlparse(next_arg)
    if parsed.netloc or parsed.scheme:
        return None
    if not next_arg.startswith("/"):
        return None
    return next_arg


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Authenticate user with username or email and hashed password."""
    if g.get("user") is not None:
        return redirect(url_for(role_home_endpoint(g.user["role"])))

    if request.method == "POST":
        identifier = (request.form.get("identifier") or "").strip()
        password = request.form.get("password") or ""

        db = get_db()
        user_row = db.execute(
            """
            SELECT * FROM users
            WHERE (LOWER(username) = LOWER(?) OR LOWER(email) = LOWER(?))
              AND is_active = 1
            """,
            (identifier, identifier),
        ).fetchone()

        if user_row is None or not check_password_hash(user_row["password_hash"], password):
            flash("Invalid username/email or password.", "danger")
            return render_template("auth/login.html", identifier=identifier), 401

        session.clear()
        session["user_id"] = user_row["id"]
        session["role"] = user_row["role"]
        flash(f"Welcome back, {user_row['full_name']}!", "success")

        next_url = _safe_next_url(request.args.get("next") or request.form.get("next"))
        return redirect(next_url or url_for(role_home_endpoint(user_row["role"])))

    return render_template("auth/login.html", identifier="")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Register a new reporter, responder, or coordinator account with saved NYC locality."""
    if g.get("user") is not None:
        return redirect(url_for(role_home_endpoint(g.user["role"])))

    db = get_db()
    teams = [dict(r) for r in db.execute("SELECT id, name, code FROM teams ORDER BY name ASC").fetchall()]

    if request.method == "POST":
        full_name = (request.form.get("full_name") or "").strip()
        username = (request.form.get("username") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        mobile_number = (request.form.get("mobile_number") or "").strip()
        borough = (request.form.get("borough") or "").strip()
        locality = (request.form.get("locality") or "").strip()
        custom_locality = (request.form.get("custom_locality") or "").strip()
        if locality == "__custom__" and custom_locality:
            locality = custom_locality

        role = (request.form.get("role") or "reporter").strip()
        team_id_raw = (request.form.get("team_id") or "").strip()
        password = request.form.get("password") or ""
        confirm_password = request.form.get("confirm_password") or ""
        sms_consent = request.form.get("sms_consent") == "on"

        errors = []
        if not full_name:
            errors.append("Full name is required.")
        if not username or len(username) < 3:
            errors.append("Username must be at least 3 characters.")
        if not email or "@" not in email:
            errors.append("A valid email address is required.")
        if borough not in NYC_BOROUGH_CENTERS:
            errors.append("Please select a valid NYC borough.")
        if not locality:
            errors.append("Please specify your NYC locality / neighborhood.")
        if role not in ("citizen", "reporter", "volunteer", "responder", "coordinator"):
            errors.append("Invalid role selected.")
        if len(password) < 6:
            errors.append("Password must be at least 6 characters.")
        if password != confirm_password:
            errors.append("Passwords do not match.")

        team_id = None
        if role == "responder":
            if not team_id_raw.isdigit():
                errors.append("Responders must select an assigned response squad.")
            else:
                team_id = int(team_id_raw)
                t_exists = db.execute("SELECT id FROM teams WHERE id = ?", (team_id,)).fetchone()
                if not t_exists:
                    errors.append("Selected response squad does not exist.")

        if not errors:
            dup = db.execute(
                "SELECT id FROM users WHERE LOWER(username) = LOWER(?) OR LOWER(email) = LOWER(?)",
                (username, email),
            ).fetchone()
            if dup:
                errors.append("An account with that username or email already exists.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template(
                "auth/register.html",
                teams=teams,
                boroughs=list(NYC_BOROUGH_CENTERS.keys()),
                localities=NYC_LOCALITIES,
                form_data=request.form,
            ), 400

        now = utc_now_iso()
        cur = db.execute(
            """
            INSERT INTO users (
                full_name, username, email, mobile_number, borough, locality,
                password_hash, role, team_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                full_name,
                username,
                email,
                mobile_number or None,
                borough,
                locality,
                generate_password_hash(password),
                role,
                team_id,
                now,
            ),
        )
        new_user_id = cur.lastrowid
        db.execute(
            """
            INSERT INTO notification_preferences (
                user_id, in_app_enabled, email_enabled, sms_enabled,
                sms_consent_confirmed, sms_consent_at, critical_override_ack,
                min_severity, updated_at
            ) VALUES (?, 1, 1, ?, ?, ?, 1, 'Low', ?)
            """,
            (
                new_user_id,
                1 if sms_consent else 0,
                1 if sms_consent else 0,
                now if sms_consent else None,
                now,
            ),
        )
        db.commit()

        session.clear()
        session["user_id"] = new_user_id
        session["role"] = role
        flash(
            f"Account created! Locality emergency alerts are active for {locality}.",
            "success",
        )
        return redirect(url_for(role_home_endpoint(role)))

    return render_template(
        "auth/register.html",
        teams=teams,
        boroughs=list(NYC_BOROUGH_CENTERS.keys()),
        localities=NYC_LOCALITIES,
        form_data={},
    )


@auth_bp.route("/logout", methods=["POST"])
def logout():
    """End authenticated user session."""
    session.clear()
    flash("You have been signed out safely.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    """Update user profile & locality metadata."""
    db = get_db()
    prefs = ensure_user_preferences(g.user["id"])

    if request.method == "POST":
        full_name = (request.form.get("full_name") or "").strip()
        mobile_number = (request.form.get("mobile_number") or "").strip()
        borough = (request.form.get("borough") or "").strip()
        locality = (request.form.get("locality") or "").strip()
        custom_locality = (request.form.get("custom_locality") or "").strip()
        if locality == "__custom__" and custom_locality:
            locality = custom_locality

        if not full_name or borough not in NYC_BOROUGH_CENTERS or not locality:
            flash("Please provide your full name, NYC borough, and locality.", "danger")
        else:
            db.execute(
                """
                UPDATE users
                SET full_name = ?, mobile_number = ?, borough = ?, locality = ?
                WHERE id = ?
                """,
                (full_name, mobile_number or None, borough, locality, g.user["id"]),
            )
            db.commit()
            flash("Profile and saved locality updated.", "success")
            return redirect(url_for("auth.profile"))

    return render_template(
        "auth/profile.html",
        prefs=prefs,
        boroughs=list(NYC_BOROUGH_CENTERS.keys()),
        localities=NYC_LOCALITIES,
    )
