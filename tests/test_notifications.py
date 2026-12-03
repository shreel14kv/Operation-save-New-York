"""Location-based alert notifications, SMS/Email real transport, queue, consent & dedup tests."""

from __future__ import annotations

import json
import socket
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from osny.db import create_connection
from osny.services.notification_service import trigger_locality_alerts
from tests.helpers import cleanup_test_app, login_as, make_test_app


class _SmsCaptureHandler(BaseHTTPRequestHandler):
    received_messages: list[dict] = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length).decode("utf-8")
        self.__class__.received_messages.append(json.loads(body))
        payload = json.dumps({"message_id": f"sms-ok-{len(self.__class__.received_messages)}"}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format, *args):
        return


class _MinimalSmtpServer:
    """Tiny local SMTP test server verifying real smtplib transactions."""

    def __init__(self) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(10)
        self.port = self.sock.getsockname()[1]
        self.messages: list[str] = []
        self._stop = False
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        while not self._stop:
            self.sock.settimeout(0.2)
            try:
                conn, _ = self.sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle_client, args=(conn,), daemon=True).start()

    def _handle_client(self, conn: socket.socket) -> None:
        try:
            conn.sendall(b"220 osny-test-smtp ESMTP\r\n")
            data_mode = False
            buffer = []
            f = conn.makefile("r", encoding="utf-8", errors="replace")
            while True:
                line = f.readline()
                if not line:
                    break
                if data_mode:
                    if line.strip() == ".":
                        self.messages.append("".join(buffer))
                        data_mode = False
                        buffer.clear()
                        conn.sendall(b"250 OK queued\r\n")
                    else:
                        buffer.append(line)
                    continue
                upper = line.strip().upper()
                if upper.startswith("EHLO") or upper.startswith("HELO"):
                    conn.sendall(b"250-osny-test-smtp\r\n250 OK\r\n")
                elif upper.startswith("MAIL FROM") or upper.startswith("RCPT TO"):
                    conn.sendall(b"250 OK\r\n")
                elif upper == "DATA":
                    data_mode = True
                    conn.sendall(b"354 End data with <CR><LF>.<CR><LF>\r\n")
                elif upper == "QUIT":
                    conn.sendall(b"221 Bye\r\n")
                    break
                else:
                    conn.sendall(b"250 OK\r\n")
        finally:
            conn.close()

    def close(self) -> None:
        self._stop = True
        try:
            self.sock.close()
        except OSError:
            pass


class NotificationSystemTests(unittest.TestCase):
    def test_unconfigured_providers_fail_honestly_while_web_alerts_deliver(self) -> None:
        app, db_path = make_test_app()
        client = app.test_client()
        try:
            login_as(client, "reporter")
            res = client.post(
                "/reporter/report",
                data={
                    "title": "Midtown Gas Valve Rupture",
                    "incident_type": "Gas Leak / Hazmat",
                    "severity": "High",
                    "people_affected": "18",
                    "borough": "Manhattan",
                    "locality": "Midtown Manhattan",
                    "address": "120 W 45th St",
                    "description": "Strong natural gas odor reported outside commercial kitchen.",
                    "volunteer_choice": "no",
                },
                follow_redirects=False,
            )
            self.assertEqual(res.status_code, 302)

            app.extensions["notification_queue"].wait_until_idle(timeout=5.0)

            conn = create_connection(db_path)
            inc = conn.execute(
                "SELECT id FROM incidents WHERE title = 'Midtown Gas Valve Rupture'"
            ).fetchone()
            # Midtown users received website alert; Brooklyn user (maya_reporter) did not
            web_users = [
                r["username"]
                for r in conn.execute(
                    """
                    SELECT u.username
                    FROM notifications n
                    JOIN users u ON n.user_id = u.id
                    WHERE n.incident_id = ? AND n.notification_type = 'emergency_alert'
                    """,
                    (inc["id"],),
                ).fetchall()
            ]
            self.assertIn("citizen", web_users)
            self.assertIn("reporter", web_users)
            self.assertIn("coordinator", web_users)
            self.assertNotIn("maya_reporter", web_users)

            # Unconfigured SMS and Email must honestly record 'failed', never simulated 'sent'
            deliveries = conn.execute(
                "SELECT status, error_message FROM notification_deliveries WHERE incident_id = ?",
                (inc["id"],),
            ).fetchall()
            self.assertGreater(len(deliveries), 0)
            for d in deliveries:
                self.assertEqual(d["status"], "failed")
                self.assertIn("not simulated", d["error_message"].lower())

            # Duplicate prevention check
            with app.app_context():
                dup_res = trigger_locality_alerts(inc["id"])
                self.assertFalse(dup_res["dispatched"])
                self.assertIn("duplicate", dup_res["reason"].lower())
            conn.close()

            # Citizen reads alert notification and unread counter drops
            client.post("/auth/logout")
            login_as(client, "citizen")
            unread = client.get("/api/notifications/unread").get_json()
            self.assertGreaterEqual(unread["unread_count"], 1)
            target_notif_id = unread["recent"][0]["id"]
            detail_res = client.get(f"/notifications/{target_notif_id}")
            self.assertEqual(detail_res.status_code, 200)
            self.assertIn(b"Safety Guidance", detail_res.data)
        finally:
            cleanup_test_app(app, db_path)

    def test_real_smtp_email_and_http_sms_delivery_plus_consent_and_verification(self) -> None:
        _SmsCaptureHandler.received_messages = []
        sms_server = HTTPServer(("127.0.0.1", 0), _SmsCaptureHandler)
        sms_port = sms_server.server_address[1]
        sms_thread = threading.Thread(target=sms_server.serve_forever, daemon=True)
        sms_thread.start()

        smtp_server = _MinimalSmtpServer()

        app, db_path = make_test_app(
            SMTP_HOST="127.0.0.1",
            SMTP_PORT=smtp_server.port,
            SMTP_USE_TLS=False,
            SMTP_USE_SSL=False,
            SMTP_FROM_EMAIL="alerts@osny.nyc",
            SMS_WEBHOOK_URL=f"http://127.0.0.1:{sms_port}/send",
            NOTIFICATION_BATCH_SIZE=10,
        )
        client = app.test_client()
        try:
            # Citizen revokes SMS consent -> SMS should be skipped for non-critical and even strictly check consent
            login_as(client, "citizen")
            client.post(
                "/notifications/preferences",
                data={
                    "borough": "Manhattan",
                    "locality": "Midtown Manhattan",
                    "mobile_number": "+12125550111",
                    "min_severity": "Low",
                    "in_app_enabled": "on",
                    "email_enabled": "on",
                    # sms_consent_confirmed intentionally omitted (revoked)
                },
            )
            client.post("/auth/logout")

            # Reporter submits incident requiring verification first -> alerts held while Pending
            login_as(client, "reporter")
            client.post(
                "/reporter/report",
                data={
                    "title": "Midtown Scaffolding Wind Hazard",
                    "incident_type": "Structural Collapse",
                    "severity": "High",
                    "people_affected": "12",
                    "borough": "Manhattan",
                    "locality": "Midtown Manhattan",
                    "address": "500 5th Ave",
                    "description": "Loose steel bracing swinging over avenue sidewalk.",
                    "require_verification": "on",
                    "volunteer_choice": "no",
                },
            )
            conn = create_connection(db_path)
            inc = conn.execute(
                "SELECT * FROM incidents WHERE title = 'Midtown Scaffolding Wind Hazard'"
            ).fetchone()
            self.assertEqual(inc["verification_status"], "Pending")
            held_jobs = conn.execute(
                "SELECT COUNT(*) FROM notification_jobs WHERE incident_id = ?", (inc["id"],)
            ).fetchone()[0]
            self.assertEqual(held_jobs, 0)
            conn.close()
            self.client_logout = client.post("/auth/logout")

            # Coordinator verifies -> alerts fire across background worker
            login_as(client, "coordinator")
            client.post(
                f"/coordinator/incidents/{inc['id']}/verify",
                data={"decision": "Approved"},
            )
            app.extensions["notification_queue"].wait_until_idle(timeout=5.0)

            conn = create_connection(db_path)
            job = conn.execute(
                "SELECT * FROM notification_jobs WHERE incident_id = ?", (inc["id"],)
            ).fetchone()
            self.assertIsNotNone(job)
            self.assertEqual(job["status"], "completed")

            citizen_sms = conn.execute(
                """
                SELECT nd.status, nd.error_message
                FROM notification_deliveries nd
                JOIN users u ON nd.user_id = u.id
                WHERE nd.incident_id = ? AND u.username = 'citizen' AND nd.channel = 'sms'
                """,
                (inc["id"],),
            ).fetchone()
            self.assertEqual(citizen_sms["status"], "skipped")
            self.assertIn("consent", citizen_sms["error_message"].lower())

            reporter_sent = conn.execute(
                """
                SELECT channel, status, provider_message_id
                FROM notification_deliveries nd
                JOIN users u ON nd.user_id = u.id
                WHERE nd.incident_id = ? AND u.username = 'reporter'
                """,
                (inc["id"],),
            ).fetchall()
            conn.close()

            self.assertEqual({r["channel"]: r["status"] for r in reporter_sent}, {"email": "sent", "sms": "sent"})
            self.assertGreaterEqual(len(_SmsCaptureHandler.received_messages), 1)
            self.assertGreaterEqual(len(smtp_server.messages), 1)
            self.assertIn("Midtown Scaffolding Wind Hazard", smtp_server.messages[0])
            self.assertIn("Verified updates:", _SmsCaptureHandler.received_messages[0]["body"])
        finally:
            sms_server.shutdown()
            sms_server.server_close()
            smtp_server.close()
            cleanup_test_app(app, db_path)


if __name__ == "__main__":
    unittest.main()
