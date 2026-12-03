"""Background notification job queue & batch worker for scalable bulk delivery."""

from __future__ import annotations

import logging
import queue
import threading
from typing import Any

from flask import Flask, render_template

from osny.db import create_connection, utc_now_iso
from osny.services.notifiers.email_notifier import send_emergency_email
from osny.services.notifiers.sms_notifier import send_emergency_sms
from osny.utils.constants import SAFETY_INSTRUCTIONS_BY_TYPE, SEVERITY_META

logger = logging.getLogger(__name__)


class NotificationQueueManager:
    """In-process persistent-backed background queue for SMS & Email alert delivery."""

    def __init__(self, app: Flask) -> None:
        self.app = app
        self.db_path: str = app.config["DATABASE_PATH"]
        self.batch_size: int = int(app.config.get("NOTIFICATION_BATCH_SIZE", 50))
        self.queue: queue.Queue[int] = queue.Queue()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    def start(self) -> None:
        """Start daemon worker thread and re-queue any unfinished DB jobs."""
        if not self.app.config.get("NOTIFICATION_WORKER_ENABLED", True):
            return
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._worker_loop,
                name="osny-notification-worker",
                daemon=True,
            )
            self._thread.start()
        self._requeue_pending_jobs()

    def stop(self, timeout: float = 2.0) -> None:
        """Signal worker thread to exit cleanly."""
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)

    def enqueue_job(self, job_id: int) -> None:
        """Queue a notification job for asynchronous background processing."""
        if not self.app.config.get("NOTIFICATION_WORKER_ENABLED", True):
            return
        if self.app.config.get("NOTIFICATION_SYNC_IN_TESTS", False):
            self.process_job(job_id)
            return
        self.queue.put(job_id)

    def wait_until_idle(self, timeout: float = 5.0) -> bool:
        """Wait until all currently queued jobs finish processing (useful in tests)."""
        done_event = threading.Event()

        def _waiter() -> None:
            self.queue.join()
            done_event.set()

        t = threading.Thread(target=_waiter, daemon=True)
        t.start()
        return done_event.wait(timeout=timeout)

    def _requeue_pending_jobs(self) -> None:
        conn = create_connection(self.db_path)
        try:
            rows = conn.execute(
                "SELECT id FROM notification_jobs WHERE status IN ('queued', 'processing') ORDER BY id ASC"
            ).fetchall()
            for row in rows:
                self.queue.put(int(row["id"]))
        except Exception:
            logger.exception("Failed scanning pending notification jobs on startup.")
        finally:
            conn.close()

    def _worker_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                job_id = self.queue.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                self.process_job(job_id)
            except Exception:
                logger.exception("Unhandled error processing notification job_id=%s", job_id)
            finally:
                self.queue.task_done()

    def process_job(self, job_id: int) -> None:
        """Process all pending email and SMS deliveries for a job in batches."""
        conn = create_connection(self.db_path)
        try:
            job = conn.execute(
                "SELECT * FROM notification_jobs WHERE id = ?", (job_id,)
            ).fetchone()
            if not job:
                return

            incident_row = conn.execute(
                "SELECT * FROM incidents WHERE id = ?", (job["incident_id"],)
            ).fetchone()
            if not incident_row:
                conn.execute(
                    "UPDATE notification_jobs SET status = 'completed_with_errors', completed_at = ? WHERE id = ?",
                    (utc_now_iso(), job_id),
                )
                conn.commit()
                return

            incident = dict(incident_row)
            conn.execute(
                "UPDATE notification_jobs SET status = 'processing' WHERE id = ?",
                (job_id,),
            )
            conn.commit()

            while True:
                batch = conn.execute(
                    """
                    SELECT d.*, u.full_name, u.email, u.mobile_number
                    FROM notification_deliveries d
                    JOIN users u ON u.id = d.user_id
                    WHERE d.job_id = ? AND d.status = 'pending'
                    ORDER BY d.id ASC
                    LIMIT ?
                    """,
                    (job_id, self.batch_size),
                ).fetchall()
                if not batch:
                    break

                for delivery in batch:
                    self._deliver_one(conn, dict(delivery), incident)
                conn.commit()

            # Summarize final job outcome
            counts = conn.execute(
                """
                SELECT
                    SUM(CASE WHEN status IN ('sent', 'failed', 'skipped') THEN 1 ELSE 0 END) AS processed,
                    SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed_cnt
                FROM notification_deliveries
                WHERE job_id = ?
                """,
                (job_id,),
            ).fetchone()
            processed = int(counts["processed"] or 0)
            failed_cnt = int(counts["failed_cnt"] or 0)
            final_status = "completed_with_errors" if failed_cnt > 0 else "completed"

            conn.execute(
                """
                UPDATE notification_jobs
                SET status = ?, processed_count = ?, completed_at = ?
                WHERE id = ?
                """,
                (final_status, processed, utc_now_iso(), job_id),
            )
            conn.commit()
        finally:
            conn.close()

    def _deliver_one(self, conn, delivery: dict[str, Any], incident: dict[str, Any]) -> None:
        now = utc_now_iso()
        channel = delivery["channel"]
        base_url = str(self.app.config.get("PUBLIC_BASE_URL", "http://127.0.0.1:5000")).rstrip("/")
        updates_url = f"{base_url}/incidents/{incident['id']}"
        preferences_url = f"{base_url}/notifications/preferences"

        try:
            if channel == "email":
                safety_tips = SAFETY_INSTRUCTIONS_BY_TYPE.get(
                    incident["incident_type"],
                    [
                        "Follow official NYC emergency directives and keep emergency lanes clear.",
                        "Monitor OSNY verified incident updates before returning to the area.",
                    ],
                )
                severity_color = SEVERITY_META.get(incident["severity"], {}).get("color", "#dc2626")
                with self.app.app_context():
                    html_body = render_template(
                        "emails/emergency_alert.html",
                        incident=incident,
                        recipient=delivery,
                        safety_instructions=safety_tips,
                        severity_color=severity_color,
                        updates_url=updates_url,
                        preferences_url=preferences_url,
                    )
                    text_body = render_template(
                        "emails/emergency_alert.txt",
                        incident=incident,
                        recipient=delivery,
                        safety_instructions=safety_tips,
                        updates_url=updates_url,
                        preferences_url=preferences_url,
                    )

                result = send_emergency_email(
                    to_email=delivery.get("recipient_address") or delivery.get("email"),
                    subject=delivery.get("subject") or f"[OSNY {incident['severity']} Alert] {incident['title']}",
                    text_body=text_body,
                    html_body=html_body,
                    config=self.app.config,
                )
            elif channel == "sms":
                result = send_emergency_sms(
                    to_number=delivery.get("recipient_address") or delivery.get("mobile_number"),
                    message=delivery["body_preview"],
                    config=self.app.config,
                    metadata={
                        "incident_id": incident["id"],
                        "tracking_code": incident["tracking_code"],
                        "locality": incident["locality"],
                        "severity": incident["severity"],
                    },
                )
            else:
                return

            sent_at = now if result.success else None
            conn.execute(
                """
                UPDATE notification_deliveries
                SET status = ?,
                    attempt_count = attempt_count + 1,
                    provider_name = ?,
                    provider_message_id = ?,
                    error_message = ?,
                    sent_at = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    result.status,
                    result.provider_name,
                    result.provider_message_id,
                    result.error_message,
                    sent_at,
                    now,
                    delivery["id"],
                ),
            )
        except Exception as exc:
            logger.exception("Error delivering %s notification id=%s", channel, delivery["id"])
            conn.execute(
                """
                UPDATE notification_deliveries
                SET status = 'failed',
                    attempt_count = attempt_count + 1,
                    error_message = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (f"Unexpected delivery error: {exc}", now, delivery["id"]),
            )


def get_queue_manager(app: Flask | None = None) -> NotificationQueueManager | None:
    """Return initialized NotificationQueueManager for current Flask app."""
    from flask import current_app

    target_app = app or current_app
    return target_app.extensions.get("notification_queue")
