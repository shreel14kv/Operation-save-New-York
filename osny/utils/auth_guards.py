"""Authentication, role-based access control, CSRF protection, and privacy helpers."""

from __future__ import annotations

import functools
import secrets
from typing import Callable

from flask import abort, current_app, flash, g, redirect, request, session, url_for

from osny.db import get_db


def load_current_user() -> None:
    """Populate g.user from the authenticated session user_id."""
    user_id = session.get("user_id")
    if user_id is None:
        g.user = None
        return

    row = get_db().execute(
        """
        SELECT u.*, t.name AS team_name, t.code AS team_code, t.status AS team_status
        FROM users u
        LEFT JOIN teams t ON u.team_id = t.id
        WHERE u.id = ? AND u.is_active = 1
        """,
        (user_id,),
    ).fetchone()
    if row is None:
        session.clear()
        g.user = None
    else:
        g.user = dict(row)


def login_required(view: Callable) -> Callable:
    """Require an authenticated user session."""

    @functools.wraps(view)
    def wrapped_view(*args, **kwargs):
        if g.get("user") is None:
            flash("Please sign in to access this operational view.", "warning")
            return redirect(url_for("auth.login", next=request.full_path))
        return view(*args, **kwargs)

    return wrapped_view


def role_required(*allowed_roles: str) -> Callable:
    """Restrict access to users whose role is in allowed_roles."""

    def decorator(view: Callable) -> Callable:
        @functools.wraps(view)
        def wrapped_view(*args, **kwargs):
            user = g.get("user")
            if user is None:
                flash("Authentication required to continue.", "warning")
                return redirect(url_for("auth.login", next=request.full_path))
            if user["role"] not in allowed_roles:
                abort(403)
            return view(*args, **kwargs)

        return wrapped_view

    return decorator


def get_csrf_token() -> str:
    """Return or generate a per-session CSRF token."""
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def validate_csrf() -> None:
    """Validate CSRF token for state-changing form submissions unless disabled in tests."""
    if not current_app.config.get("WTF_CSRF_ENABLED", True):
        return
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        expected = session.get("_csrf_token")
        provided = (
            request.form.get("csrf_token")
            or request.headers.get("X-CSRFToken")
            or ""
        )
        if not expected or not secrets.compare_digest(str(expected), str(provided)):
            abort(403, description="Invalid or missing security token. Please refresh and try again.")


def role_home_endpoint(role: str) -> str:
    """Return default landing route name for a user role."""
    mapping = {
        "citizen": "citizen.dashboard",
        "reporter": "reporter.dashboard",
        "volunteer": "volunteer.dashboard",
        "coordinator": "coordinator.board",
        "responder": "responder.dashboard",
        "admin": "admin.dashboard",
    }
    return mapping.get(role, "main.index")


def mask_phone_number(phone: str | None) -> str:
    """Mask mobile number except last 4 digits for privacy outside authorized detail views."""
    if not phone:
        return "Not provided"
    cleaned = str(phone).strip()
    if len(cleaned) <= 4:
        return "****"
    return f"{'*' * (len(cleaned) - 4)}{cleaned[-4:]}"
