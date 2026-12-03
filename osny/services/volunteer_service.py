"""Volunteer application, verification, assignment, and history service."""

from __future__ import annotations

import logging
from typing import Any

from osny.db import get_db, utc_now_iso

logger = logging.getLogger(__name__)


def _generate_application_code(db) -> str:
    row = db.execute("SELECT COALESCE(MAX(id), 0) + 1 AS next_id FROM volunteer_applications").fetchone()
    next_id = int(row["next_id"])
    return f"VOL-2026-{next_id:03d}"


def create_volunteer_application(
    *,
    user_id: int,
    incident_id: int,
    full_name: str,
    mobile_number: str,
    borough: str,
    locality: str,
    available_time: str,
    availability_status: str,
    skills: str,
    assistance_type: str,
    preferred_role: str,
) -> dict[str, Any]:
    """Create a volunteer application linked to an incident and user."""
    db = get_db()
    now = utc_now_iso()

    existing = db.execute(
        "SELECT * FROM volunteer_applications WHERE user_id = ? AND incident_id = ?",
        (user_id, incident_id),
    ).fetchone()
    if existing:
        return dict(existing)

    app_code = _generate_application_code(db)
    cur = db.execute(
        """
        INSERT INTO volunteer_applications (
            application_code, user_id, incident_id, full_name, mobile_number,
            borough, locality, available_time, availability_status,
            skills, assistance_type, preferred_role, status,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Application Received', ?, ?)
        """,
        (
            app_code,
            user_id,
            incident_id,
            full_name.strip(),
            mobile_number.strip(),
            borough.strip(),
            locality.strip(),
            available_time.strip(),
            availability_status.strip(),
            skills.strip(),
            assistance_type.strip(),
            preferred_role.strip(),
            now,
            now,
        ),
    )
    app_id = cur.lastrowid
    row = db.execute(
        "SELECT * FROM volunteer_applications WHERE id = ?",
        (app_id,),
    ).fetchone()
    logger.info("Created volunteer application %s for incident_id=%s user_id=%s", app_code, incident_id, user_id)
    return dict(row)


def review_volunteer_application(
    *,
    application_id: int,
    reviewer_id: int,
    new_status: str,
    review_notes: str = "",
) -> dict[str, Any] | None:
    """Update volunteer application verification/approval status."""
    db = get_db()
    now = utc_now_iso()
    app_row = db.execute(
        "SELECT * FROM volunteer_applications WHERE id = ?",
        (application_id,),
    ).fetchone()
    if not app_row:
        return None

    db.execute(
        """
        UPDATE volunteer_applications
        SET status = ?, reviewed_by_id = ?, review_notes = ?, reviewed_at = ?, updated_at = ?
        WHERE id = ?
        """,
        (new_status, reviewer_id, review_notes.strip(), now, now, application_id),
    )

    # Notify the volunteer in-app about their application status update
    db.execute(
        """
        INSERT INTO notifications (
            user_id, incident_id, notification_type, title, message,
            locality, severity, is_read, created_at
        ) VALUES (?, ?, 'volunteer_update', ?, ?, ?, 'Low', 0, ?)
        """,
        (
            app_row["user_id"],
            app_row["incident_id"],
            f"Volunteer Application {new_status}: {app_row['application_code']}",
            f"Your volunteer application for {app_row['locality']} is now '{new_status}'. {review_notes.strip()}".strip(),
            app_row["locality"],
            now,
        ),
    )

    updated = db.execute(
        "SELECT * FROM volunteer_applications WHERE id = ?",
        (application_id,),
    ).fetchone()
    return dict(updated)


def assign_volunteer_task(
    *,
    application_id: int,
    assigned_by_id: int,
    incident_id: int,
    task_title: str,
    task_instructions: str,
    task_location: str,
) -> dict[str, Any]:
    """Assign an approved volunteer to a specific task in the affected locality."""
    db = get_db()
    now = utc_now_iso()

    app_row = db.execute(
        "SELECT * FROM volunteer_applications WHERE id = ?",
        (application_id,),
    ).fetchone()
    if not app_row:
        raise ValueError("Volunteer application not found.")
    if app_row["status"] not in ("Approved", "Assigned"):
        raise ValueError("Only Approved volunteers can be assigned to emergency tasks.")

    inc_row = db.execute("SELECT * FROM incidents WHERE id = ?", (incident_id,)).fetchone()
    if not inc_row:
        raise ValueError("Target incident not found.")

    cur = db.execute(
        """
        INSERT INTO volunteer_assignments (
            application_id, volunteer_user_id, incident_id, assigned_by_id,
            task_title, task_instructions, task_location, locality,
            status, assigned_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Assigned', ?, ?)
        """,
        (
            application_id,
            app_row["user_id"],
            incident_id,
            assigned_by_id,
            task_title.strip(),
            task_instructions.strip(),
            task_location.strip(),
            inc_row["locality"],
            now,
            now,
        ),
    )

    db.execute(
        """
        UPDATE volunteer_applications
        SET status = 'Assigned', updated_at = ?
        WHERE id = ?
        """,
        (now, application_id),
    )

    # Notify volunteer on the website about their assigned task
    db.execute(
        """
        INSERT INTO notifications (
            user_id, incident_id, notification_type, title, message,
            locality, severity, is_read, created_at
        ) VALUES (?, ?, 'volunteer_update', ?, ?, ?, ?, 0, ?)
        """,
        (
            app_row["user_id"],
            incident_id,
            f"Volunteer Task Assigned: {task_title.strip()}",
            f"Location: {task_location.strip()} ({inc_row['locality']}). Instructions: {task_instructions.strip()}",
            inc_row["locality"],
            inc_row["severity"],
            now,
        ),
    )

    assignment_id = cur.lastrowid
    row = db.execute("SELECT * FROM volunteer_assignments WHERE id = ?", (assignment_id,)).fetchone()
    return dict(row)


def update_volunteer_assignment_status(
    *,
    assignment_id: int,
    new_status: str,
    completion_notes: str = "",
) -> dict[str, Any] | None:
    """Update task progress (In Progress / Completed) and sync parent application."""
    db = get_db()
    now = utc_now_iso()
    row = db.execute(
        "SELECT * FROM volunteer_assignments WHERE id = ?",
        (assignment_id,),
    ).fetchone()
    if not row:
        return None

    completed_at = now if new_status == "Completed" else row["completed_at"]
    db.execute(
        """
        UPDATE volunteer_assignments
        SET status = ?, completion_notes = ?, completed_at = ?, updated_at = ?
        WHERE id = ?
        """,
        (new_status, completion_notes.strip(), completed_at, now, assignment_id),
    )

    if new_status == "Completed":
        open_tasks = db.execute(
            """
            SELECT COUNT(*) FROM volunteer_assignments
            WHERE application_id = ? AND status NOT IN ('Completed', 'Cancelled')
            """,
            (row["application_id"],),
        ).fetchone()[0]
        if open_tasks == 0:
            db.execute(
                """
                UPDATE volunteer_applications
                SET status = 'Completed', updated_at = ?
                WHERE id = ?
                """,
                (now, row["application_id"]),
            )

    updated = db.execute(
        "SELECT * FROM volunteer_assignments WHERE id = ?",
        (assignment_id,),
    ).fetchone()
    return dict(updated)


def update_user_availability(user_id: int, availability_status: str, available_time: str | None = None) -> int:
    """Update availability across the volunteer's active applications."""
    db = get_db()
    now = utc_now_iso()
    if available_time is not None and available_time.strip():
        cur = db.execute(
            """
            UPDATE volunteer_applications
            SET availability_status = ?, available_time = ?, updated_at = ?
            WHERE user_id = ? AND status NOT IN ('Completed', 'Rejected')
            """,
            (availability_status, available_time.strip(), now, user_id),
        )
    else:
        cur = db.execute(
            """
            UPDATE volunteer_applications
            SET availability_status = ?, updated_at = ?
            WHERE user_id = ? AND status NOT IN ('Completed', 'Rejected')
            """,
            (availability_status, now, user_id),
        )
    return cur.rowcount
