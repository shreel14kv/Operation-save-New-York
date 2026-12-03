"""Flask application factory for Operation: Save New York."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from flask import Flask, g, render_template

from config import Config
from osny.db import close_db, get_db, init_db
from osny.routes import register_blueprints
from osny.services.notification_queue import NotificationQueueManager
from osny.services.resq_ai import resolve_ai_provider
from osny.utils.auth_guards import get_csrf_token, load_current_user, mask_phone_number, validate_csrf
from osny.utils.constants import CATEGORY_MEDIA, SEVERITY_META, STATUS_META


def _format_dt_filter(value: str | None) -> str:
    if not value:
        return "—"
    try:
        dt = datetime.fromisoformat(value)
        return dt.strftime("%b %d, %Y %H:%M UTC")
    except ValueError:
        return str(value)


def create_app(config_object: Any = Config) -> Flask:
    """Construct and configure the Operation: Save New York Flask application."""
    app = Flask(__name__)
    app.config.from_object(config_object)

    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        )

    init_db(app, seed=True)

    app.teardown_appcontext(close_db)
    app.before_request(load_current_user)
    app.before_request(validate_csrf)

    @app.context_processor
    def inject_globals() -> dict[str, Any]:
        unread_count = 0
        recent_notifications: list[dict[str, Any]] = []
        if g.get("user") is not None:
            db = get_db()
            unread_count = db.execute(
                "SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0",
                (g.user["id"],),
            ).fetchone()[0]
            recent_notifications = [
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
        return {
            "current_user": g.get("user"),
            "csrf_token": get_csrf_token,
            "unread_notification_count": int(unread_count),
            "recent_notifications": recent_notifications,
            "SEVERITY_META": SEVERITY_META,
            "STATUS_META": STATUS_META,
            "CATEGORY_MEDIA": CATEGORY_MEDIA,
            "RESQ_AI_CONFIG": {
                "configured": resolve_ai_provider(app.config) is not None,
                "default_region": app.config.get("RESQ_AI_DEFAULT_REGION", "NYC"),
                "emergency_nyc": app.config.get("EMERGENCY_NUMBER_DEFAULT", "911"),
                "emergency_india": app.config.get("EMERGENCY_NUMBER_INDIA", "112"),
            },
            "mask_phone": mask_phone_number,
        }

    app.jinja_env.filters["fmt_dt"] = _format_dt_filter

    register_blueprints(app)

    @app.errorhandler(403)
    def forbidden(_err):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(_err):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def server_error(_err):
        return render_template("errors/500.html"), 500

    queue_manager = NotificationQueueManager(app)
    app.extensions["notification_queue"] = queue_manager
    queue_manager.start()

    return app
