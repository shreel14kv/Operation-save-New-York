"""Authentication, password hashing, and strict role-based access control tests."""

from __future__ import annotations

import unittest

from osny.db import create_connection
from tests.helpers import cleanup_test_app, login_as, make_test_app


class AuthAndRbacTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app, self.db_path = make_test_app()
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        cleanup_test_app(self.app, self.db_path)

    def test_passwords_are_hashed_in_sqlite(self) -> None:
        conn = create_connection(self.db_path)
        try:
            row = conn.execute(
                "SELECT password_hash FROM users WHERE username = 'reporter'"
            ).fetchone()
            self.assertIsNotNone(row)
            self.assertNotEqual(row["password_hash"], "SaveNY2026!")
            self.assertIn(":", row["password_hash"])
        finally:
            conn.close()

    def test_public_endpoints_and_login_redirects(self) -> None:
        res_home = self.client.get("/")
        self.assertEqual(res_home.status_code, 200)
        self.assertIn(b"Operation: Save New York", res_home.data)

        res_pub_map = self.client.get("/api/public/map")
        self.assertEqual(res_pub_map.status_code, 200)
        payload = res_pub_map.get_json()
        self.assertGreaterEqual(len(payload["incidents"]), 1)
        self.assertIn("is_demo", payload["incidents"][0])

        # Protected endpoints require authentication
        for path in ("/coordinator/board", "/reporter/dashboard", "/responder/dashboard", "/admin/dashboard", "/api/incidents/map"):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 302)
            self.assertIn("/auth/login", resp.headers["Location"])

    def test_role_based_access_boundaries(self) -> None:
        # Reporter access
        login_as(self.client, "reporter")
        self.assertEqual(self.client.get("/reporter/dashboard").status_code, 200)
        self.assertEqual(self.client.get("/volunteer/dashboard").status_code, 200)
        self.assertEqual(self.client.get("/coordinator/board").status_code, 403)
        self.assertEqual(self.client.get("/coordinator/volunteers").status_code, 403)
        self.assertEqual(self.client.get("/responder/dashboard").status_code, 403)
        self.assertEqual(self.client.get("/admin/dashboard").status_code, 403)
        self.client.post("/auth/logout")

        # Citizen access
        login_as(self.client, "citizen")
        self.assertEqual(self.client.get("/citizen/dashboard").status_code, 200)
        self.assertEqual(self.client.get("/volunteer/dashboard").status_code, 200)
        self.assertEqual(self.client.get("/coordinator/board").status_code, 403)
        self.client.post("/auth/logout")

        # Responder access + strict team isolation
        login_as(self.client, "responder")  # Johnny Storm (FF-TORCH)
        resp_dash = self.client.get("/responder/dashboard")
        self.assertEqual(resp_dash.status_code, 200)
        self.assertIn(b"OSNY-2026-003", resp_dash.data)
        self.assertNotIn(b"OSNY-2026-002", resp_dash.data)  # Assigned to FF-THING, not FF-TORCH
        self.assertEqual(self.client.get("/coordinator/board").status_code, 403)
        self.assertEqual(self.client.get("/reporter/dashboard").status_code, 403)

        # Attempting to update another squad's incident returns 403
        conn = create_connection(self.db_path)
        other_inc_id = conn.execute(
            "SELECT id FROM incidents WHERE tracking_code = 'OSNY-2026-002'"
        ).fetchone()["id"]
        conn.close()
        res_forbidden = self.client.post(
            f"/responder/incidents/{other_inc_id}/status",
            data={"new_status": "Resolved"},
        )
        self.assertEqual(res_forbidden.status_code, 403)
        self.client.post("/auth/logout")

        # Coordinator cannot access Admin Governance Console
        login_as(self.client, "coordinator")
        self.assertEqual(self.client.get("/coordinator/board").status_code, 200)
        self.assertEqual(self.client.get("/analytics").status_code, 200)
        self.assertEqual(self.client.get("/admin/dashboard").status_code, 403)
        self.client.post("/auth/logout")

        # Admin can access Admin Governance Console and Coordinator Operations Center
        login_as(self.client, "admin")
        self.assertEqual(self.client.get("/admin/dashboard").status_code, 200)
        self.assertEqual(self.client.get("/coordinator/board").status_code, 200)

    def test_user_registration_with_locality_and_preferences(self) -> None:
        res = self.client.post(
            "/auth/register",
            data={
                "full_name": "Elena Vance",
                "username": "elena_ny",
                "email": "elena@example.org",
                "mobile_number": "+12125550188",
                "borough": "Queens",
                "locality": "Astoria",
                "role": "citizen",
                "password": "Password123!",
                "confirm_password": "Password123!",
                "sms_consent": "on",
            },
            follow_redirects=False,
        )
        self.assertEqual(res.status_code, 302)
        self.assertIn("/citizen/dashboard", res.headers["Location"])
        self.assertEqual(self.client.get("/citizen/dashboard").status_code, 200)


if __name__ == "__main__":
    unittest.main()
