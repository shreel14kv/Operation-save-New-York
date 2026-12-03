"""Volunteer dashboard & standalone application for reporters, citizens, and volunteers."""

from __future__ import annotations

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from osny.db import get_db
from osny.services.volunteer_service import (
    create_volunteer_application,
    update_user_availability,
    update_volunteer_assignment_status,
)
from osny.utils.auth_guards import role_required
from osny.utils.constants import (
    NYC_BOROUGH_CENTERS,
    NYC_LOCALITIES,
    VOLUNTEER_AVAILABILITY,
    VOLUNTEER_ROLES,
    VOLUNTEER_SKILLS,
)

volunteer_bp = Blueprint("volunteer", __name__, url_prefix="/volunteer")


@volunteer_bp.route("/dashboard")
@role_required("reporter", "citizen", "volunteer")
def dashboard():
    """Show volunteer application status, assigned tasks, instructions, availability & history."""
    db = get_db()
    applications = [
        dict(r)
        for r in db.execute(
            """
            SELECT va.*,
                   i.tracking_code AS incident_code,
                   i.title AS incident_title,
                   i.severity AS incident_severity,
                   i.address AS incident_address,
                   i.status AS incident_status
            FROM volunteer_applications va
            LEFT JOIN incidents i ON va.incident_id = i.id
            WHERE va.user_id = ?
            ORDER BY va.created_at DESC
            """,
            (g.user["id"],),
        ).fetchall()
    ]

    assignments = [
        dict(r)
        for r in db.execute(
            """
            SELECT vas.*,
                   va.application_code,
                   i.tracking_code AS incident_code,
                   i.title AS incident_title,
                   i.severity AS incident_severity
            FROM volunteer_assignments vas
            JOIN volunteer_applications va ON vas.application_id = va.id
            JOIN incidents i ON vas.incident_id = i.id
            WHERE vas.volunteer_user_id = ?
            ORDER BY vas.assigned_at DESC
            """,
            (g.user["id"],),
        ).fetchall()
    ]

    active_assignments = [a for a in assignments if a["status"] in ("Assigned", "In Progress")]
    history_assignments = [a for a in assignments if a["status"] in ("Completed", "Cancelled")]

    active_incidents = [
        dict(r)
        for r in db.execute(
            """
            SELECT id, tracking_code, title, locality, severity
            FROM incidents
            WHERE verification_status = 'Approved' AND status != 'Resolved'
            ORDER BY reported_at DESC
            """
        ).fetchall()
    ]

    current_availability = (
        applications[0]["availability_status"] if applications else "Available Now"
    )
    current_available_time = (
        applications[0]["available_time"] if applications else ""
    )

    return render_template(
        "volunteer/dashboard.html",
        applications=applications,
        active_assignments=active_assignments,
        history_assignments=history_assignments,
        active_incidents=active_incidents,
        availability_options=VOLUNTEER_AVAILABILITY,
        volunteer_skills=VOLUNTEER_SKILLS,
        volunteer_roles=VOLUNTEER_ROLES,
        boroughs=list(NYC_BOROUGH_CENTERS.keys()),
        localities=NYC_LOCALITIES,
        current_availability=current_availability,
        current_available_time=current_available_time,
    )


@volunteer_bp.route("/apply", methods=["POST"])
@role_required("reporter", "citizen", "volunteer")
def apply():
    """Submit a standalone volunteer application from the Volunteer Dashboard."""
    full_name = (request.form.get("full_name") or "").strip()
    mobile_number = (request.form.get("mobile_number") or "").strip()
    borough = (request.form.get("borough") or g.user["borough"]).strip()
    locality = (request.form.get("locality") or g.user["locality"]).strip()
    available_time = (request.form.get("available_time") or "").strip()
    availability_status = (request.form.get("availability_status") or "Available Now").strip()
    skills_list = request.form.getlist("skills")
    skills_extra = (request.form.get("skills_extra") or "").strip()
    assistance_type = (request.form.get("assistance_type") or "").strip()
    preferred_role = (request.form.get("preferred_role") or "").strip()
    incident_id_raw = (request.form.get("incident_id") or "").strip()

    combined_skills = ", ".join([s for s in skills_list if s] + ([skills_extra] if skills_extra else []))
    incident_id = int(incident_id_raw) if incident_id_raw.isdigit() else None

    if not all([full_name, mobile_number, locality, available_time, combined_skills, assistance_type, preferred_role]):
        flash("Please complete all required volunteer registration fields.", "danger")
        return redirect(url_for("volunteer.dashboard"))

    app_record = create_volunteer_application(
        user_id=g.user["id"],
        incident_id=incident_id,
        full_name=full_name,
        mobile_number=mobile_number,
        borough=borough if borough in NYC_BOROUGH_CENTERS else g.user["borough"],
        locality=locality,
        available_time=available_time,
        availability_status=availability_status,
        skills=combined_skills,
        assistance_type=assistance_type,
        preferred_role=preferred_role,
    )
    get_db().commit()
    flash(
        f"Volunteer application {app_record['application_code']} received (Status: {app_record['status']}).",
        "success",
    )
    return redirect(url_for("volunteer.dashboard"))


@volunteer_bp.route("/availability", methods=["POST"])
@role_required("reporter", "citizen", "volunteer")
def update_availability():
    """Allow volunteers to update their live availability status and schedule."""
    availability_status = (request.form.get("availability_status") or "").strip()
    available_time = (request.form.get("available_time") or "").strip()

    if availability_status not in VOLUNTEER_AVAILABILITY:
        flash("Please choose a valid availability option.", "danger")
        return redirect(url_for("volunteer.dashboard"))

    updated_rows = update_user_availability(
        g.user["id"], availability_status, available_time
    )
    get_db().commit()

    if updated_rows > 0:
        flash(f"Volunteer availability updated to '{availability_status}'.", "success")
    else:
        flash("No active volunteer applications found to update.", "info")
    return redirect(url_for("volunteer.dashboard"))


@volunteer_bp.route("/assignments/<int:assignment_id>/status", methods=["POST"])
@role_required("reporter", "citizen", "volunteer")
def update_assignment(assignment_id: int):
    """Allow assigned volunteer to start or complete their assigned emergency task."""
    db = get_db()
    row = db.execute(
        "SELECT * FROM volunteer_assignments WHERE id = ?",
        (assignment_id,),
    ).fetchone()
    if row is None:
        abort(404)
    if row["volunteer_user_id"] != g.user["id"]:
        abort(403)

    new_status = (request.form.get("new_status") or "").strip()
    notes = (request.form.get("completion_notes") or "").strip()
    if new_status not in ("In Progress", "Completed"):
        flash("Invalid volunteer task status.", "danger")
        return redirect(url_for("volunteer.dashboard"))

    update_volunteer_assignment_status(
        assignment_id=assignment_id,
        new_status=new_status,
        completion_notes=notes,
    )
    db.commit()
    flash(f"Volunteer task updated to '{new_status}'.", "success")
    return redirect(url_for("volunteer.dashboard"))
