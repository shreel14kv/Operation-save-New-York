"""Reporter dashboard, emergency incident submission, and optional volunteer registration."""

from __future__ import annotations

from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from osny.db import get_db, utc_now_iso
from osny.services.notification_service import trigger_locality_alerts
from osny.services.priority import enrich_and_rank_incidents
from osny.services.volunteer_service import create_volunteer_application
from osny.utils.auth_guards import role_required
from osny.utils.constants import (
    INCIDENT_TYPES,
    NYC_BOROUGH_CENTERS,
    NYC_LOCALITIES,
    SEVERITIES,
    VOLUNTEER_AVAILABILITY,
    VOLUNTEER_ROLES,
    VOLUNTEER_SKILLS,
    resolve_locality_coords,
)

reporter_bp = Blueprint("reporter", __name__, url_prefix="/reporter")


def _generate_tracking_code(db) -> str:
    row = db.execute("SELECT COALESCE(MAX(id), 0) + 1 AS next_id FROM incidents").fetchone()
    next_id = int(row["next_id"])
    return f"OSNY-2026-{next_id:03d}"


@reporter_bp.route("/dashboard")
@role_required("reporter", "citizen")
def dashboard():
    """Display incidents submitted by the logged-in reporter and their volunteer link status."""
    db = get_db()
    status_filter = (request.args.get("status") or "").strip()
    search_q = (request.args.get("q") or "").strip()

    query = """
        SELECT i.*,
               t.name AS assigned_team_name,
               t.code AS assigned_team_code,
               va.application_code AS volunteer_app_code,
               va.status AS volunteer_status
        FROM incidents i
        LEFT JOIN teams t ON i.assigned_team_id = t.id
        LEFT JOIN volunteer_applications va
               ON va.incident_id = i.id AND va.user_id = i.reporter_id
        WHERE i.reporter_id = ?
    """
    params: list[object] = [g.user["id"]]

    if status_filter:
        query += " AND i.status = ?"
        params.append(status_filter)
    if search_q:
        like_term = f"%{search_q}%"
        query += " AND (i.title LIKE ? OR i.locality LIKE ? OR i.address LIKE ? OR i.tracking_code LIKE ?)"
        params.extend([like_term, like_term, like_term, like_term])

    rows = db.execute(query, params).fetchall()
    incidents = enrich_and_rank_incidents(rows)

    all_mine = db.execute(
        "SELECT status, severity FROM incidents WHERE reporter_id = ?",
        (g.user["id"],),
    ).fetchall()
    counts = {
        "total": len(all_mine),
        "active": sum(1 for r in all_mine if r["status"] != "Resolved"),
        "resolved": sum(1 for r in all_mine if r["status"] == "Resolved"),
        "critical": sum(1 for r in all_mine if r["severity"] == "Critical" and r["status"] != "Resolved"),
    }

    return render_template(
        "reporter/dashboard.html",
        incidents=incidents,
        counts=counts,
        status_filter=status_filter,
        search_q=search_q,
    )


@reporter_bp.route("/report", methods=["GET", "POST"])
@role_required("reporter", "citizen", "coordinator", "admin")
def report_incident():
    """Submit a new emergency report and optionally register as a locality volunteer."""
    db = get_db()

    if request.method == "POST":
        title = (request.form.get("title") or "").strip()
        incident_type = (request.form.get("incident_type") or "").strip()
        severity = (request.form.get("severity") or "").strip()
        people_raw = (request.form.get("people_affected") or "1").strip()
        borough = (request.form.get("borough") or "").strip()
        locality = (request.form.get("locality") or "").strip()
        custom_locality = (request.form.get("custom_locality") or "").strip()
        if locality == "__custom__" and custom_locality:
            locality = custom_locality

        address = (request.form.get("address") or "").strip()
        lat_raw = (request.form.get("latitude") or "").strip()
        lng_raw = (request.form.get("longitude") or "").strip()
        incident_time = (request.form.get("incident_time") or "").strip()
        description = (request.form.get("description") or "").strip()
        require_verification = request.form.get("require_verification") == "on"

        # Optional Feature 2 fields
        volunteer_choice = (request.form.get("volunteer_choice") or "no").strip().lower()
        wants_to_volunteer = volunteer_choice == "yes"

        errors = []
        if not title or len(title) < 4:
            errors.append("Please enter a brief, descriptive incident title.")
        if incident_type not in INCIDENT_TYPES:
            errors.append("Please select a valid incident type.")
        if severity not in SEVERITIES:
            errors.append("Please select a valid severity level.")

        try:
            people_affected = max(0, int(people_raw))
        except ValueError:
            people_affected = -1
            errors.append("People affected must be a whole number.")

        if borough not in NYC_BOROUGH_CENTERS:
            errors.append("Please select a valid NYC borough.")
        if not locality:
            errors.append("Please select or enter the affected NYC locality.")
        if not address:
            errors.append("Street address or landmark location is required.")
        if not description or len(description) < 10:
            errors.append("Please provide a clear description (at least 10 characters).")

        default_lat, default_lng = resolve_locality_coords(locality, borough)
        try:
            latitude = float(lat_raw) if lat_raw else default_lat
            longitude = float(lng_raw) if lng_raw else default_lng
        except ValueError:
            latitude, longitude = default_lat, default_lng

        # Validate volunteer registration ONLY when user opted in (completely optional otherwise)
        v_name = (request.form.get("vol_full_name") or "").strip()
        v_mobile = (request.form.get("vol_mobile_number") or "").strip()
        v_locality = (request.form.get("vol_locality") or locality).strip()
        v_borough = (request.form.get("vol_borough") or borough).strip()
        v_avail_time = (request.form.get("vol_available_time") or "").strip()
        v_avail_status = (request.form.get("vol_availability_status") or "Available Now").strip()
        v_skills_list = request.form.getlist("vol_skills")
        v_skills_extra = (request.form.get("vol_skills_extra") or "").strip()
        v_assistance = (request.form.get("vol_assistance_type") or "").strip()
        v_role = (request.form.get("vol_preferred_role") or "").strip()

        if wants_to_volunteer:
            if not v_name:
                errors.append("Volunteer full name is required when opting in to volunteer.")
            if not v_mobile:
                errors.append("Volunteer mobile number is required so coordinators can reach you.")
            if not v_locality:
                errors.append("Volunteer locality is required.")
            if not v_avail_time:
                errors.append("Please specify your available time window to volunteer.")
            combined_skills = ", ".join([s for s in v_skills_list if s] + ([v_skills_extra] if v_skills_extra else []))
            if not combined_skills:
                errors.append("Please select or describe at least one volunteer skill.")
            if not v_assistance:
                errors.append("Please describe the kind of assistance you can provide.")
            if not v_role:
                errors.append("Please choose a preferred volunteer role.")
        else:
            combined_skills = ""

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template(
                "reporter/report_form.html",
                incident_types=INCIDENT_TYPES,
                severities=SEVERITIES,
                boroughs=list(NYC_BOROUGH_CENTERS.keys()),
                localities=NYC_LOCALITIES,
                volunteer_skills=VOLUNTEER_SKILLS,
                volunteer_roles=VOLUNTEER_ROLES,
                volunteer_availability=VOLUNTEER_AVAILABILITY,
                form_data=request.form,
                selected_skills=v_skills_list,
            ), 400

        now = utc_now_iso()
        if not incident_time:
            incident_time = now

        tracking_code = _generate_tracking_code(db)
        verification_status = "Pending" if require_verification else "Approved"
        verified_by = None if require_verification else g.user["id"]
        verified_at = None if require_verification else now

        cur = db.execute(
            """
            INSERT INTO incidents (
                tracking_code, title, incident_type, severity, people_affected,
                borough, locality, address, latitude, longitude, description,
                status, verification_status, verified_by_id, verified_at,
                reporter_id, incident_time, reported_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Reported', ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tracking_code,
                title,
                incident_type,
                severity,
                people_affected,
                borough,
                locality,
                address,
                latitude,
                longitude,
                description,
                verification_status,
                verified_by,
                verified_at,
                g.user["id"],
                incident_time,
                now,
                now,
            ),
        )
        incident_id = cur.lastrowid

        db.execute(
            """
            INSERT INTO incident_updates (
                incident_id, user_id, previous_status, new_status, note, created_at
            ) VALUES (?, ?, NULL, 'Reported', ?, ?)
            """,
            (
                incident_id,
                g.user["id"],
                (
                    f"Incident reported in {locality} ({borough}). Pending coordinator verification before locality broadcast."
                    if require_verification
                    else f"Incident reported and verified in {locality} ({borough})."
                ),
                now,
            ),
        )

        volunteer_app = None
        if wants_to_volunteer:
            volunteer_app = create_volunteer_application(
                user_id=g.user["id"],
                incident_id=incident_id,
                full_name=v_name,
                mobile_number=v_mobile,
                borough=v_borough if v_borough in NYC_BOROUGH_CENTERS else borough,
                locality=v_locality,
                available_time=v_avail_time,
                availability_status=v_avail_status,
                skills=combined_skills,
                assistance_type=v_assistance,
                preferred_role=v_role,
            )

        db.commit()

        # Trigger automatic location-based alerts when approved
        alert_summary = None
        if verification_status == "Approved":
            alert_summary = trigger_locality_alerts(incident_id)

        msg_parts = [f"Emergency report {tracking_code} submitted successfully."]
        if alert_summary and alert_summary.get("dispatched"):
            msg_parts.append(
                f"Locality alerts triggered for {alert_summary['matched_users']} registered user(s) in {locality}."
            )
        elif verification_status == "Pending":
            msg_parts.append("Report queued for coordinator verification before public alert broadcast.")
        if volunteer_app:
            msg_parts.append(
                f"Volunteer application {volunteer_app['application_code']} received (Status: {volunteer_app['status']})."
            )
        flash(" ".join(msg_parts), "success")

        if g.user["role"] in ("coordinator", "admin"):
            return redirect(url_for("coordinator.board"))
        if g.user["role"] == "citizen":
            return redirect(url_for("citizen.dashboard"))
        return redirect(url_for("reporter.dashboard"))

    return render_template(
        "reporter/report_form.html",
        incident_types=INCIDENT_TYPES,
        severities=SEVERITIES,
        boroughs=list(NYC_BOROUGH_CENTERS.keys()),
        localities=NYC_LOCALITIES,
        volunteer_skills=VOLUNTEER_SKILLS,
        volunteer_roles=VOLUNTEER_ROLES,
        volunteer_availability=VOLUNTEER_AVAILABILITY,
        form_data={},
        selected_skills=[],
    )
