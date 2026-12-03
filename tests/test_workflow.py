"""End-to-end emergency workflow tests: Report -> Assign -> In Progress -> Resolve."""

from __future__ import annotations

import unittest

from osny.db import create_connection
from tests.helpers import cleanup_test_app, login_as, make_test_app


class EmergencyWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app, self.db_path = make_test_app()
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        cleanup_test_app(self.app, self.db_path)

    def test_full_incident_lifecycle_and_team_availability(self) -> None:
        # 1. Reporter logs a live incident in Queens / Astoria
        login_as(self.client, "reporter")
        res = self.client.post(
            "/reporter/report",
            data={
                "title": "Astoria Substation Arc Flash",
                "incident_type": "Explosion",
                "severity": "Critical",
                "people_affected": "24",
                "borough": "Queens",
                "locality": "Astoria",
                "address": "24-15 Steinway St, Astoria, NY",
                "latitude": "40.7644",
                "longitude": "-73.9235",
                "description": "High-voltage feeder explosion causing localized outages.",
                "volunteer_choice": "no",
            },
            follow_redirects=True,
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Astoria Substation Arc Flash", res.data)

        conn = create_connection(self.db_path)
        inc = conn.execute(
            "SELECT * FROM incidents WHERE title = 'Astoria Substation Arc Flash'"
        ).fetchone()
        self.assertIsNotNone(inc)
        self.assertEqual(inc["is_demo"], 0)
        self.assertEqual(inc["status"], "Reported")
        self.assertEqual(inc["verification_status"], "Approved")

        # Verify Free team FF-SHIELD & Busy team FF-TORCH
        shield_team = conn.execute("SELECT * FROM teams WHERE code = 'FF-SHIELD'").fetchone()
        torch_team = conn.execute("SELECT * FROM teams WHERE code = 'FF-TORCH'").fetchone()
        self.assertEqual(shield_team["status"], "Free")
        self.assertEqual(torch_team["status"], "Busy")
        conn.close()
        self.client.post("/auth/logout")

        # 2. Coordinator tries assigning Busy team (blocked) then assigns Free team FF-SHIELD
        login_as(self.client, "coordinator")
        board_res = self.client.get("/coordinator/board?severity=Critical&q=Astoria")
        self.assertEqual(board_res.status_code, 200)
        self.assertIn(b"Astoria Substation Arc Flash", board_res.data)

        busy_attempt = self.client.post(
            f"/coordinator/incidents/{inc['id']}/assign",
            data={"team_id": str(torch_team["id"])},
            follow_redirects=True,
        )
        self.assertIn(b"currently Busy", busy_attempt.data)

        assign_res = self.client.post(
            f"/coordinator/incidents/{inc['id']}/assign",
            data={"team_id": str(shield_team["id"]), "note": "Deploy containment shield immediately."},
            follow_redirects=True,
        )
        self.assertEqual(assign_res.status_code, 200)

        conn = create_connection(self.db_path)
        updated_inc = conn.execute("SELECT * FROM incidents WHERE id = ?", (inc["id"],)).fetchone()
        updated_team = conn.execute("SELECT * FROM teams WHERE id = ?", (shield_team["id"],)).fetchone()
        self.assertEqual(updated_inc["status"], "Dispatched")
        self.assertEqual(updated_team["status"], "Busy")
        conn.close()
        self.client.post("/auth/logout")

        # 3. Assigned Responder (Sue Storm - FF-SHIELD) moves incident In Progress -> Resolved
        login_as(self.client, "sue_responder")
        resp_dash = self.client.get("/responder/dashboard")
        self.assertEqual(resp_dash.status_code, 200)
        self.assertIn(b"Astoria Substation Arc Flash", resp_dash.data)

        self.client.post(
            f"/responder/incidents/{inc['id']}/status",
            data={"new_status": "In Progress", "note": "Perimeter secured."},
        )
        self.client.post(
            f"/responder/incidents/{inc['id']}/status",
            data={"new_status": "Resolved", "note": "Power isolated and scene cleared."},
        )

        conn = create_connection(self.db_path)
        final_inc = conn.execute("SELECT * FROM incidents WHERE id = ?", (inc["id"],)).fetchone()
        released_team = conn.execute("SELECT * FROM teams WHERE id = ?", (shield_team["id"],)).fetchone()
        updates = conn.execute(
            "SELECT * FROM incident_updates WHERE incident_id = ? ORDER BY id ASC",
            (inc["id"],),
        ).fetchall()
        conn.close()

        self.assertEqual(final_inc["status"], "Resolved")
        self.assertIsNotNone(final_inc["resolved_at"])
        self.assertEqual(released_team["status"], "Free")
        self.assertEqual([u["new_status"] for u in updates], ["Reported", "Dispatched", "In Progress", "Resolved"])


if __name__ == "__main__":
    unittest.main()
