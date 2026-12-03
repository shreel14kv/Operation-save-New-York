"""Blueprint registration for Operation: Save New York."""

from __future__ import annotations

from flask import Flask


def register_blueprints(app: Flask) -> None:
    """Attach all modular route blueprints to the Flask application."""
    from osny.routes.admin import admin_bp
    from osny.routes.analytics import analytics_bp
    from osny.routes.api import api_bp
    from osny.routes.auth import auth_bp
    from osny.routes.citizen import citizen_bp
    from osny.routes.coordinator import coordinator_bp
    from osny.routes.main import main_bp
    from osny.routes.notifications import notifications_bp
    from osny.routes.reporter import reporter_bp
    from osny.routes.resq_ai import resq_bp
    from osny.routes.responder import responder_bp
    from osny.routes.volunteer import volunteer_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(citizen_bp)
    app.register_blueprint(reporter_bp)
    app.register_blueprint(coordinator_bp)
    app.register_blueprint(responder_bp)
    app.register_blueprint(volunteer_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(notifications_bp)
    app.register_blueprint(analytics_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(resq_bp)
