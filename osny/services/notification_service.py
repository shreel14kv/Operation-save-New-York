"""Location-based emergency alert matching, duplicate prevention, preferences & dispatch."""

from __future__ import annotations

import logging
from typing import Any

from flask import current_app

from osny.db import get_db, utc_now_iso
from osny.services.notification_queue import get_queue_manager
from osny.utils.constants import SEVERITY_META

logger = logging.getLogger(__name__)


def _severity_meets_minimum(incident_severity: str, min_severity: str) -> bool:
    """Lower order number means higher urgency (Critical=1 .. Low=4)."""
    inc_order = SEVERITY_META.get(incident_severity, {}).get("order", 4)
    min_order = SEVERITY_META.get(min_severity, {}).get("order", 4)
    return inc_order <= min_order


def build_sms_alert_text(incident: dict[str, Any], base_url: str) -> str:
    """Construct concise SMS message with all required fields and verified updates pointer."""
    short_desc = (incident.get("description") or "").strip().replace("\n", " ")
    if len(short_desc) > 100:
        short_desc = short_desc[:97].rstrip() + "..."
    updates_url = f"{base_url.rstrip('/')}/incidents/{incident['id']}"
    return (
        f"[OSNY {incident['severity'].upper()} ALERT] {incident['incident_type']} in "
        f"{incident['locality']} ({incident['address']}). "
        f"Reported: {incident['reported_at']}. "
        f"{short_desc} "
        f"Verified updates: {updates_url}"
    )


def ensure_user_preferences(user_id: int) -> dict[str, Any]:
    """Ensure a notification_preferences row exists for user_id and return it."""
    db = get_db()
    row = db.execute(
        "SELECT * FROM notification_preferences WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    if row:
        return dict(row)

    now = utc_now_iso()
    db.execute(
        """
        INSERT INTO notification_preferences (
            user_id, in_app_enabled, email_enabled, sms_enabled,
            sms_consent_confirmed, sms_consent_at, critical_override_ack,
            min_severity, updated_at
        ) VALUES (?, 1, 1, 1, 1, ?, 1, 'Low', ?)
        """,
        (user_id, now, now),
    )
    db.commit()
    row = db.execute(
        "SELECT * FROM notification_preferences WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    return dict(row)


def trigger_locality_alerts(incident_id: int) -> dict[str, Any]:
    """
    Identify users in the affected locality, create website alerts immediately,
    and enqueue scalable background Email & SMS deliveries.

    Enforces:
    - Only approved incidents trigger public locality alerts.
    - Duplicate prevention per (incident_id) and (incident_id, user_id, channel).
    - Respects user preferences and SMS consent / critical life-safety override policy.
    """
    db = get_db()
    inc_row = db.execute("SELECT * FROM incidents WHERE id = ?", (incident_id,)).fetchone()
    if not inc_row:
        return {"dispatched": False, "reason": "Incident not found."}

    incident = dict(inc_row)
    if incident["verification_status"] != "Approved":
        return {"dispatched": False, "reason": "Incident pending verification/approval."}

    # Duplicate incident alert prevention
    existing_job = db.execute(
        "SELECT id, status FROM notification_jobs WHERE incident_id = ?",
        (incident_id,),
    ).fetchone()
    if existing_job or incident.get("alert_dispatched_at"):
        return {
            "dispatched": False,
            "reason": "Alerts already triggered for this incident (duplicate prevented).",
            "job_id": existing_job["id"] if existing_job else None,
        }

    now = utc_now_iso()
    locality = incident["locality"].strip()
    is_critical = incident["severity"] == "Critical"
    base_url = str(current_app.config.get("PUBLIC_BASE_URL", "http://127.0.0.1:5000"))

    # Match all active registered users whose saved locality matches the affected locality
    matching_users = db.execute(
        """
        SELECT u.*,
               COALESCE(p.in_app_enabled, 1) AS in_app_enabled,
               COALESCE(p.email_enabled, 1) AS email_enabled,
               COALESCE(p.sms_enabled, 1) AS sms_enabled,
               COALESCE(p.sms_consent_confirmed, 1) AS sms_consent_confirmed,
               COALESCE(p.critical_override_ack, 1) AS critical_override_ack,
               COALESCE(p.min_severity, 'Low') AS min_severity
        FROM users u
        LEFT JOIN notification_preferences p ON p.user_id = u.id
        WHERE u.is_active = 1
          AND LOWER(TRIM(u.locality)) = LOWER(TRIM(?))
        ORDER BY u.id ASC
        """,
        (locality,),
    ).fetchall()

    cur = db.execute(
        """
        INSERT INTO notification_jobs (
            incident_id, locality, status, total_recipients, processed_count, created_at
        ) VALUES (?, ?, 'queued', 0, 0, ?)
        """,
        (incident_id, locality, now),
    )
    job_id = cur.lastrowid

    sms_text = build_sms_alert_text(incident, base_url)
    email_subject = (
        f"[OSNY {incident['severity'].upper()} ALERT] {incident['incident_type']} "
        f"in {incident['locality']} ({incident['tracking_code']})"
    )
    web_title = f"{incident['severity'].upper()} {incident['incident_type']} Alert: {incident['locality']}"
    web_message = (
        f"{incident['title']} at {incident['address']}. "
        f"People affected: {incident['people_affected']}. "
        f"Reported: {incident['reported_at']}."
    )

    queued_external_count = 0
    web_count = 0

    for row in matching_users:
        user = dict(row)
        meets_threshold = _severity_meets_minimum(incident["severity"], user["min_severity"])

        # 1. Website Notification Channel (immediate in-app visibility)
        send_web = bool(user["in_app_enabled"] and meets_threshold) or is_critical
        if send_web:
            res = db.execute(
                """
                INSERT OR IGNORE INTO notifications (
                    user_id, incident_id, notification_type, title, message,
                    locality, severity, is_read, created_at
                ) VALUES (?, ?, 'emergency_alert', ?, ?, ?, ?, 0, ?)
                """,
                (
                    user["id"],
                    incident_id,
                    web_title,
                    web_message,
                    incident["locality"],
                    incident["severity"],
                    now,
                ),
            )
            if res.rowcount > 0:
                web_count += 1

        # 2. Email Channel
        email_allowed = bool(user["email_enabled"] and meets_threshold) or (
            is_critical and bool(user["critical_override_ack"])
        )
        if email_allowed:
            res = db.execute(
                """
                INSERT OR IGNORE INTO notification_deliveries (
                    job_id, incident_id, user_id, channel, recipient_address,
                    subject, body_preview, status, created_at, updated_at
                ) VALUES (?, ?, ?, 'email', ?, ?, ?, 'pending', ?, ?)
                """,
                (
                    job_id,
                    incident_id,
                    user["id"],
                    user.get("email"),
                    email_subject,
                    web_message,
                    now,
                    now,
                ),
            )
            if res.rowcount > 0:
                queued_external_count += 1
        else:
            db.execute(
                """
                INSERT OR IGNORE INTO notification_deliveries (
                    job_id, incident_id, user_id, channel, recipient_address,
                    subject, body_preview, status, error_message, created_at, updated_at
                ) VALUES (?, ?, ?, 'email', ?, ?, ?, 'skipped', ?, ?, ?)
                """,
                (
                    job_id,
                    incident_id,
                    user["id"],
                    user.get("email"),
                    email_subject,
                    web_message,
                    "Skipped per user email notification preference.",
                    now,
                    now,
                ),
            )

        # 3. SMS Channel (strictly checks SMS consent for legal compliance)
        has_sms_consent = bool(user["sms_consent_confirmed"])
        sms_allowed = has_sms_consent and (
            bool(user["sms_enabled"] and meets_threshold) or is_critical
        )
        if sms_allowed:
            res = db.execute(
                """
                INSERT OR IGNORE INTO notification_deliveries (
                    job_id, incident_id, user_id, channel, recipient_address,
                    subject, body_preview, status, created_at, updated_at
                ) VALUES (?, ?, ?, 'sms', ?, ?, ?, 'pending', ?, ?)
                """,
                (
                    job_id,
                    incident_id,
                    user["id"],
                    user.get("mobile_number"),
                    None,
                    sms_text,
                    now,
                    now,
                ),
            )
            if res.rowcount > 0:
                queued_external_count += 1
        else:
            reason = (
                "Skipped: User SMS consent not confirmed (legal compliance)."
                if not has_sms_consent
                else "Skipped per user SMS notification preference."
            )
            db.execute(
                """
                INSERT OR IGNORE INTO notification_deliveries (
                    job_id, incident_id, user_id, channel, recipient_address,
                    subject, body_preview, status, error_message, created_at, updated_at
                ) VALUES (?, ?, ?, 'sms', ?, ?, ?, 'skipped', ?, ?, ?)
                """,
                (
                    job_id,
                    incident_id,
                    user["id"],
                    user.get("mobile_number"),
                    None,
                    sms_text,
                    reason,
                    now,
                    now,
                ),
            )

    if queued_external_count == 0:
        db.execute(
            """
            UPDATE notification_jobs
            SET total_recipients = 0, status = 'completed', completed_at = ?
            WHERE id = ?
            """,
            (now, job_id),
        )
    else:
        db.execute(
            "UPDATE notification_jobs SET total_recipients = ? WHERE id = ?",
            (queued_external_count, job_id),
        )

    db.execute(
        "UPDATE incidents SET alert_dispatched_at = ?, updated_at = ? WHERE id = ?",
        (now, now, incident_id),
    )
    db.commit()

    if queued_external_count > 0:
        qm = get_queue_manager()
        if qm is not None:
            qm.enqueue_job(job_id)

    logger.info(
        "Triggered locality alerts for incident_id=%s (%s): web=%s external_queued=%s job_id=%s",
        incident_id,
        locality,
        web_count,
        queued_external_count,
        job_id,
    )
    return {
        "dispatched": True,
        "job_id": job_id,
        "locality": locality,
        "matched_users": len(matching_users),
        "web_notifications": web_count,
        "external_queued": queued_external_count,
    }


def retry_failed_job_deliveries(job_id: int) -> int:
    """Re-queue all failed SMS/Email deliveries for a given notification job."""
    db = get_db()
    now = utc_now_iso()
    cur = db.execute(
        """
        UPDATE notification_deliveries
        SET status = 'pending', error_message = NULL, updated_at = ?
        WHERE job_id = ? AND status = 'failed'
        """,
        (now, job_id),
    )
    requeued = cur.rowcount
    if requeued > 0:
        db.execute(
            """
            UPDATE notification_jobs
            SET status = 'queued', completed_at = NULL
            WHERE id = ?
            """,
            (job_id,),
        )
        db.commit()
        qm = get_queue_manager()
        if qm is not None:
            qm.enqueue_job(job_id)
    return requeued
