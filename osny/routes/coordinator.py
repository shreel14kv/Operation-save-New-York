"""Coordinator Priority Board, Team Dispatch, Verification, Volunteer Management, and Alert Logs."""

from __future__ import annotations

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from osny.db import get_db, utc_now_iso
from osny.services.analytics import get_board_summary, get_recent_activity
from osny.services.notification_service import retry_failed_job_deliveries, trigger_locality_alerts
from osny.services.priority import enrich_and_rank_incidents
from osny.services.volunteer_service import (
    assign_volunteer_task,
    review_volunteer_application,
    update_volunteer_assignment_status,
)
from osny.utils.auth_guards import role_required
from osny.utils.constants import (
    INCIDENT_STATUSES,
    INCIDENT_TYPES,
    NYC_BOROUGH_CENTERS,
    NYC_LOCALITIES,
    SEVERITIES,
    VOLUNTEER_STATUSES,
    resolve_locality_coords,
)

coordinator_bp = Blueprint("coordinator", __name__, url_prefix="/coordinator")


@coordinator_bp.route("/board")
@role_required("coordinator", "admin")
def board():
    """Priority Board ranked by Smart Priority Score with KPIs, search, and multi-filters."""
    db = get_db()
    summary = get_board_summary()

    q = (request.args.get("q") or "").strip()
    incident_type = (request.args.get("incident_type") or "").strip()
    borough = (request.args.get("borough") or "").strip()
    locality = (request.args.get("locality") or "").strip()
    severity = (request.args.get("severity") or "").strip()
    status = (request.args.get("status") or "").strip()
    verification = (request.args.get("verification") or "").strip()

    sql = """
        SELECT i.*,
               t.name AS assigned_team_name,
               t.code AS assigned_team_code,
               u.full_name AS reporter_name
        FROM incidents i
        LEFT JOIN teams t ON i.assigned_team_id = t.id
        LEFT JOIN users u ON i.reporter_id = u.id
        WHERE 1=1
    """
    params: list[object] = []

    if q:
        like = f"%{q}%"
        sql += (
            " AND (i.tracking_code LIKE ? OR i.title LIKE ? OR i.description LIKE ? "
            "OR i.address LIKE ? OR i.locality LIKE ?)"
        )
        params.extend([like, like, like, like, like])
    if incident_type:
        sql += " AND i.incident_type = ?"
        params.append(incident_type)
    if borough:
        sql += " AND i.borough = ?"
        params.append(borough)
    if locality:
        sql += " AND LOWER(i.locality) = LOWER(?)"
        params.append(locality)
    if severity:
        sql += " AND i.severity = ?"
        params.append(severity)
    if status:
        sql += " AND i.status = ?"
        params.append(status)
    if verification:
        sql += " AND i.verification_status = ?"
        params.append(verification)

    rows = db.execute(sql, params).fetchall()
    ranked_incidents = enrich_and_rank_incidents(rows)

    free_teams = [
        dict(r)
        for r in db.execute(
            "SELECT * FROM teams WHERE status = 'Free' ORDER BY name ASC"
        ).fetchall()
    ]
    all_teams = [
        dict(r)
        for r in db.execute("SELECT * FROM teams ORDER BY status ASC, name ASC").fetchall()
    ]
    recent_updates = get_recent_activity(limit=8)
    recent_jobs = [
        dict(r)
        for r in db.execute(
            """
            SELECT nj.*, i.tracking_code, i.severity
            FROM notification_jobs nj
            JOIN incidents i ON nj.incident_id = i.id
            ORDER BY nj.created_at DESC
            LIMIT 4
            """
        ).fetchall()
    ]

    return render_template(
        "coordinator/board.html",
        summary=summary,
        incidents=ranked_incidents,
        free_teams=free_teams,
        all_teams=all_teams,
        recent_updates=recent_updates,
        recent_jobs=recent_jobs,
        incident_types=INCIDENT_TYPES,
        severities=SEVERITIES,
        statuses=INCIDENT_STATUSES,
        boroughs=list(NYC_BOROUGH_CENTERS.keys()),
        localities=NYC_LOCALITIES,
        filters={
            "q": q,
            "incident_type": incident_type,
            "borough": borough,
            "locality": locality,
            "severity": severity,
            "status": status,
            "verification": verification,
        },
    )


@coordinator_bp.route("/incidents/<int:incident_id>/assign", methods=["POST"])
@role_required("coordinator", "admin")
def assign_team(incident_id: int):
    """Assign a free response team to an incident and transition it to Dispatched."""
    db = get_db()
    team_id_raw = (request.form.get("team_id") or "").strip()
    note = (request.form.get("note") or "").strip()

    inc_row = db.execute("SELECT * FROM incidents WHERE id = ?", (incident_id,)).fetchone()
    if inc_row is None:
        abort(404)
    incident = dict(inc_row)

    if incident["status"] == "Resolved":
        flash("Cannot assign a team to an already resolved incident.", "warning")
        return redirect(url_for("coordinator.board"))

    if not team_id_raw.isdigit():
        flash("Please select a valid response team.", "danger")
        return redirect(url_for("coordinator.board"))

    team_id = int(team_id_raw)
    team_row = db.execute("SELECT * FROM teams WHERE id = ?", (team_id,)).fetchone()
    if team_row is None:
        flash("Selected response team was not found.", "danger")
        return redirect(url_for("coordinator.board"))

    team = dict(team_row)
    if team["status"] != "Free":
        flash(
            f"Team {team['name']} is currently Busy on another assignment. Choose a Free unit.",
            "warning",
        )
        return redirect(url_for("coordinator.board"))

    now = utc_now_iso()
    previous_status = incident["status"]

    # If reassigning from an older busy team, release that team if no other active incidents remain
    old_team_id = incident.get("assigned_team_id")

    db.execute(
        """
        UPDATE incidents
        SET assigned_team_id = ?,
            assigned_by_id = ?,
            status = 'Dispatched',
            dispatched_at = COALESCE(dispatched_at, ?),
            updated_at = ?
        WHERE id = ?
        """,
        (team_id, g.user["id"], now, now, incident_id),
    )
    db.execute("UPDATE teams SET status = 'Busy' WHERE id = ?", (team_id,))

    if old_team_id and old_team_id != team_id:
        other_active = db.execute(
            "SELECT COUNT(*) FROM incidents WHERE assigned_team_id = ? AND status != 'Resolved'",
            (old_team_id,),
        ).fetchone()[0]
        if other_active == 0:
            db.execute("UPDATE teams SET status = 'Free' WHERE id = ?", (old_team_id,))

    audit_note = note or f"Assigned {team['name']} ({team['code']}) to respond in {incident['locality']}."
    db.execute(
        """
        INSERT INTO incident_updates (
            incident_id, user_id, previous_status, new_status, note, created_at
        ) VALUES (?, ?, ?, 'Dispatched', ?, ?)
        """,
        (incident_id, g.user["id"], previous_status, audit_note, now),
    )

    # Notify responders belonging to the assigned team in-app
    responders = db.execute(
        "SELECT id FROM users WHERE role = 'responder' AND team_id = ? AND is_active = 1",
        (team_id,),
    ).fetchall()
    for resp in responders:
        db.execute(
            """
            INSERT INTO notifications (
                user_id, incident_id, notification_type, title, message,
                locality, severity, is_read, created_at
            ) VALUES (?, ?, 'dispatch_update', ?, ?, ?, ?, 0, ?)
            """,
            (
                resp["id"],
                incident_id,
                f"Dispatch Order: {incident['tracking_code']} ({incident['severity']})",
                f"Unit {team['code']} dispatched to {incident['address']} ({incident['locality']}): {incident['title']}.",
                incident["locality"],
                incident["severity"],
                now,
            ),
        )

    db.commit()
    flash(
        f"Dispatched {team['name']} ({team['code']}) to {incident['tracking_code']}.",
        "success",
    )
    return redirect(request.referrer or url_for("coordinator.board"))


@coordinator_bp.route("/incidents/<int:incident_id>/verify", methods=["POST"])
@role_required("coordinator", "admin")
def verify_incident(incident_id: int):
    """Approve or reject a pending incident report; approving triggers locality alerts."""
    db = get_db()
    inc_row = db.execute("SELECT * FROM incidents WHERE id = ?", (incident_id,)).fetchone()
    if inc_row is None:
        abort(404)

    decision = (request.form.get("decision") or "").strip()
    if decision not in ("Approved", "Rejected"):
        flash("Invalid verification decision.", "danger")
        return redirect(url_for("coordinator.board"))

    now = utc_now_iso()
    db.execute(
        """
        UPDATE incidents
        SET verification_status = ?, verified_by_id = ?, verified_at = ?, updated_at = ?
        WHERE id = ?
        """,
        (decision, g.user["id"], now, now, incident_id),
    )
    db.execute(
        """
        INSERT INTO incident_updates (
            incident_id, user_id, previous_status, new_status, note, created_at
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            incident_id,
            g.user["id"],
            inc_row["status"],
            inc_row["status"],
            f"Coordinator marked incident verification as '{decision}'.",
            now,
        ),
    )
    db.commit()

    if decision == "Approved":
        alert_res = trigger_locality_alerts(incident_id)
        if alert_res.get("dispatched"):
            flash(
                f"Incident {inc_row['tracking_code']} approved and locality alerts dispatched to "
                f"{alert_res['matched_users']} user(s) in {inc_row['locality']}.",
                "success",
            )
        else:
            flash(
                f"Incident {inc_row['tracking_code']} approved ({alert_res.get('reason')}).",
                "info",
            )
    else:
        flash(f"Incident {inc_row['tracking_code']} marked as Rejected.", "warning")

    return redirect(request.referrer or url_for("coordinator.board"))


@coordinator_bp.route("/teams")
@role_required("coordinator", "admin")
def teams():
    """Display response teams, Free/Busy availability, and current active assignments."""
    db = get_db()
    rows = db.execute(
        """
        SELECT t.*,
               (SELECT COUNT(*) FROM users u WHERE u.team_id = t.id AND u.role = 'responder') AS member_count,
               (SELECT GROUP_CONCAT(i.tracking_code || ' — ' || i.title, ' | ')
                FROM incidents i
                WHERE i.assigned_team_id = t.id AND i.status != 'Resolved') AS active_assignments
        FROM teams t
        ORDER BY t.status ASC, t.name ASC
        """
    ).fetchall()
    team_list = [dict(r) for r in rows]
    return render_template(
        "coordinator/teams.html",
        teams=team_list,
        boroughs=list(NYC_BOROUGH_CENTERS.keys()),
        localities=NYC_LOCALITIES,
    )


@coordinator_bp.route("/teams/create", methods=["POST"])
@role_required("coordinator", "admin")
def create_team():
    """Add a new NYC / Fantastic Four response squad."""
    db = get_db()
    name = (request.form.get("name") or "").strip()
    code = (request.form.get("code") or "").strip().upper()
    specialty = (request.form.get("specialty") or "").strip()
    borough = (request.form.get("base_borough") or "").strip()
    locality = (request.form.get("base_locality") or "").strip()
    leader = (request.form.get("leader_name") or "").strip()
    channel = (request.form.get("contact_channel") or "").strip() or "NYC-TAC-1"

    if not all([name, code, specialty, borough, locality, leader]) or borough not in NYC_BOROUGH_CENTERS:
        flash("All team fields are required with a valid NYC borough.", "danger")
        return redirect(url_for("coordinator.teams"))

    lat, lng = resolve_locality_coords(locality, borough)
    dup = db.execute(
        "SELECT id FROM teams WHERE LOWER(name) = LOWER(?) OR LOWER(code) = LOWER(?)",
        (name, code),
    ).fetchone()
    if dup:
        flash("A response team with that name or code already exists.", "warning")
        return redirect(url_for("coordinator.teams"))

    db.execute(
        """
        INSERT INTO teams (
            name, code, specialty, base_borough, base_locality,
            base_lat, base_lng, status, leader_name, contact_channel, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, 'Free', ?, ?, ?)
        """,
        (name, code, specialty, borough, locality, lat, lng, leader, channel, utc_now_iso()),
    )
    db.commit()
    flash(f"Response squad {name} ({code}) added and marked Free.", "success")
    return redirect(url_for("coordinator.teams"))


@coordinator_bp.route("/volunteers")
@role_required("coordinator", "admin")
def volunteers():
    """Volunteer Management Dashboard: review, verify, approve/reject, and assign tasks."""
    db = get_db()
    status_filter = (request.args.get("status") or "").strip()
    locality_filter = (request.args.get("locality") or "").strip()

    sql = """
        SELECT va.*,
               i.tracking_code AS incident_code,
               i.title AS incident_title,
               i.severity AS incident_severity,
               i.locality AS incident_locality,
               i.status AS incident_status,
               u.email AS user_email
        FROM volunteer_applications va
        LEFT JOIN incidents i ON va.incident_id = i.id
        JOIN users u ON va.user_id = u.id
        WHERE 1=1
    """
    params: list[object] = []
    if status_filter:
        sql += " AND va.status = ?"
        params.append(status_filter)
    if locality_filter:
        sql += " AND LOWER(va.locality) = LOWER(?)"
        params.append(locality_filter)

    sql += " ORDER BY va.created_at DESC"
    applications = [dict(r) for r in db.execute(sql, params).fetchall()]

    assignments = [
        dict(r)
        for r in db.execute(
            """
            SELECT vas.*,
                   va.application_code,
                   va.full_name AS volunteer_name,
                   va.mobile_number AS volunteer_mobile,
                   i.tracking_code AS incident_code,
                   i.title AS incident_title
            FROM volunteer_assignments vas
            JOIN volunteer_applications va ON vas.application_id = va.id
            JOIN incidents i ON vas.incident_id = i.id
            ORDER BY vas.assigned_at DESC
            """
        ).fetchall()
    ]

    active_incidents = [
        dict(r)
        for r in db.execute(
            "SELECT id, tracking_code, title, locality, address, severity FROM incidents WHERE status != 'Resolved' ORDER BY reported_at DESC"
        ).fetchall()
    ]

    counts = {
        "total": len(applications),
        "pending": sum(1 for a in applications if a["status"] in ("Application Received", "Pending Verification")),
        "approved": sum(1 for a in applications if a["status"] == "Approved"),
        "assigned": sum(1 for a in applications if a["status"] == "Assigned"),
        "completed": sum(1 for a in applications if a["status"] == "Completed"),
    }

    return render_template(
        "coordinator/volunteers.html",
        applications=applications,
        assignments=assignments,
        active_incidents=active_incidents,
        counts=counts,
        volunteer_statuses=VOLUNTEER_STATUSES,
        localities=NYC_LOCALITIES,
        status_filter=status_filter,
        locality_filter=locality_filter,
    )


@coordinator_bp.route("/volunteers/<int:application_id>/review", methods=["POST"])
@role_required("coordinator", "admin")
def review_volunteer(application_id: int):
    """Approve, reject, or move volunteer application to Pending Verification."""
    decision = (request.form.get("decision") or "").strip()
    notes = (request.form.get("review_notes") or "").strip()

    if decision not in ("Pending Verification", "Approved", "Rejected"):
        flash("Invalid volunteer review decision.", "danger")
        return redirect(url_for("coordinator.volunteers"))

    updated = review_volunteer_application(
        application_id=application_id,
        reviewer_id=g.user["id"],
        new_status=decision,
        review_notes=notes,
    )
    if updated is None:
        abort(404)

    get_db().commit()
    flash(f"Volunteer application {updated['application_code']} updated to '{decision}'.", "success")
    return redirect(url_for("coordinator.volunteers"))


@coordinator_bp.route("/volunteers/<int:application_id>/assign", methods=["POST"])
@role_required("coordinator", "admin")
def assign_volunteer(application_id: int):
    """Assign an approved volunteer to a locality emergency task."""
    incident_id_raw = (request.form.get("incident_id") or "").strip()
    task_title = (request.form.get("task_title") or "").strip()
    task_location = (request.form.get("task_location") or "").strip()
    task_instructions = (request.form.get("task_instructions") or "").strip()

    if not incident_id_raw.isdigit() or not all([task_title, task_location, task_instructions]):
        flash("Incident, task title, location, and instructions are required.", "danger")
        return redirect(url_for("coordinator.volunteers"))

    try:
        assign_volunteer_task(
            application_id=application_id,
            assigned_by_id=g.user["id"],
            incident_id=int(incident_id_raw),
            task_title=task_title,
            task_instructions=task_instructions,
            task_location=task_location,
        )
        get_db().commit()
        flash("Volunteer assigned to emergency task and notified.", "success")
    except ValueError as exc:
        flash(str(exc), "warning")

    return redirect(url_for("coordinator.volunteers"))


@coordinator_bp.route("/volunteers/assignments/<int:assignment_id>/complete", methods=["POST"])
@role_required("coordinator", "admin")
def complete_volunteer_task(assignment_id: int):
    """Coordinator marks a volunteer task completed."""
    notes = (request.form.get("completion_notes") or "Verified completed by coordinator.").strip()
    updated = update_volunteer_assignment_status(
        assignment_id=assignment_id,
        new_status="Completed",
        completion_notes=notes,
    )
    if updated is None:
        abort(404)
    get_db().commit()
    flash("Volunteer assignment marked Completed.", "success")
    return redirect(url_for("coordinator.volunteers"))


@coordinator_bp.route("/notifications")
@role_required("coordinator", "admin")
def notification_monitor():
    """Monitor background emergency alert jobs and SMS/Email delivery statuses."""
    db = get_db()
    jobs = [
        dict(r)
        for r in db.execute(
            """
            SELECT nj.*,
                   i.tracking_code,
                   i.title AS incident_title,
                   i.severity,
                   SUM(CASE WHEN nd.status = 'sent' THEN 1 ELSE 0 END) AS sent_count,
                   SUM(CASE WHEN nd.status = 'pending' THEN 1 ELSE 0 END) AS pending_count,
                   SUM(CASE WHEN nd.status = 'failed' THEN 1 ELSE 0 END) AS failed_count,
                   SUM(CASE WHEN nd.status = 'skipped' THEN 1 ELSE 0 END) AS skipped_count
            FROM notification_jobs nj
            JOIN incidents i ON nj.incident_id = i.id
            LEFT JOIN notification_deliveries nd ON nd.job_id = nj.id
            GROUP BY nj.id
            ORDER BY nj.created_at DESC
            """
        ).fetchall()
    ]

    deliveries = [
        dict(r)
        for r in db.execute(
            """
            SELECT nd.*,
                   u.full_name AS recipient_name,
                   i.tracking_code
            FROM notification_deliveries nd
            JOIN users u ON nd.user_id = u.id
            JOIN incidents i ON nd.incident_id = i.id
            ORDER BY nd.updated_at DESC, nd.id DESC
            LIMIT 100
            """
        ).fetchall()
    ]

    return render_template(
        "coordinator/notifications.html",
        jobs=jobs,
        deliveries=deliveries,
    )


@coordinator_bp.route("/notifications/jobs/<int:job_id>/retry", methods=["POST"])
@role_required("coordinator", "admin")
def retry_notification_job(job_id: int):
    """Retry failed SMS/Email deliveries for a notification job."""
    requeued = retry_failed_job_deliveries(job_id)
    if requeued > 0:
        flash(f"Re-queued {requeued} failed delivery item(s) for retry.", "info")
    else:
        flash("No failed deliveries found for that alert job.", "warning")
    return redirect(url_for("coordinator.notification_monitor"))
