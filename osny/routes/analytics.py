"""Interactive NYC Map (Leaflet + OpenStreetMap) and Chart.js Analytics Dashboard."""

from __future__ import annotations

from flask import Blueprint, render_template

from osny.services.analytics import get_chart_analytics
from osny.utils.auth_guards import login_required, role_required
from osny.utils.constants import INCIDENT_STATUSES, INCIDENT_TYPES, SEVERITIES

analytics_bp = Blueprint("analytics", __name__)


@analytics_bp.route("/map")
@login_required
def live_map():
    """Interactive NYC Emergency Incident & Response Team Map."""
    return render_template(
        "analytics/map.html",
        incident_types=INCIDENT_TYPES,
        severities=SEVERITIES,
        statuses=INCIDENT_STATUSES,
    )


@analytics_bp.route("/analytics")
@role_required("coordinator", "admin")
def dashboard():
    """Coordinator Analytics Dashboard powered by Chart.js."""
    data = get_chart_analytics()
    return render_template(
        "analytics/dashboard.html",
        analytics=data,
    )
