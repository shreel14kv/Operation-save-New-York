"""Optional reporter-to-volunteer workflow, coordinator assignment, history, and privacy tests."""

from __future__ import annotations

import unittest

from osny.db import create_connection
from tests.helpers import cleanup_test_app, login_as, make_test_app


class VolunteerWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app, self.db_path = make_test_app()
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        cleanup_test_app(self.app, self.db_path)

    def test_reporting_never_depends_on_volunteering(self) -> None:
        login_as(self.client, "reporter")
        res = self.client.post(
            "/reporter/report",
            data={
                "title": "Water Main Break on Lexington",
                "incident_type": "Flood / Power Outage",
                "severity": "Medium",
                "people_affected": "10",
                "borough": "Manhattan",
                "locality": "Upper East Side",
                "address": "890 Lexington Ave",
                "description": "Street flooding slowing commuter traffic.",
                "volunteer_choice": "no",
            },
            follow_redirects=False,
        )
        self.assertEqual(res.status_code, 302)

        conn = create_connection(self.db_path)
        inc = conn.execute(
            "SELECT id FROM incidents WHERE title = 'Water Main Break on Lexington'"
        ).fetchone()
        vol = conn.execute(
            "SELECT * FROM volunteer_applications WHERE incident_id = ?", (inc["id"],)
        ).fetchone()
        conn.close()

        self.assertIsNotNone(inc)
        self.assertIsNone(vol)

    def test_end_to_end_reporter_volunteer_approval_assignment_and_privacy(self) -> None:
        # 1. Reporter reports emergency AND opts in to volunteer
        login_as(self.client, "reporter")
        res = self.client.post(
            "/reporter/report",
            data={
                "title": "Harlem Apartment Electrical Fire",
                "incident_type": "Fire",
                "severity": "High",
                "people_affected": "20",
                "borough": "Manhattan",
                "locality": "Harlem",
                "address": "215 W 125th St",
                "description": "Basement meter room smoke spreading to lobby.",
                "volunteer_choice": "yes",
                "vol_full_name": "Peter Parker",
                "vol_mobile_number": "+12125550114",
                "vol_locality": "Harlem",
                "vol_available_time": "Immediate / Next 5 Hours",
                "vol_availability_status": "Available Now",
                "vol_skills": ["First Aid / CPR", "Evacuation & Crowd Support"],
                "vol_assistance_type": "Helping residents evacuate and distributing water",
                "vol_preferred_role": "Evacuation Guide",
            },
            follow_redirects=True,
        )
        self.assertEqual(res.status_code, 200)

        conn = create_connection(self.db_path)
        inc = conn.execute(
            "SELECT * FROM incidents WHERE title = 'Harlem Apartment Electrical Fire'"
        ).fetchone()
        vol_app = conn.execute(
            "SELECT * FROM volunteer_applications WHERE incident_id = ?", (inc["id"],)
        ).fetchone()
        conn.close()

        self.assertIsNotNone(vol_app)
        self.assertEqual(vol_app["status"], "Application Received")
        self.client.post("/auth/logout")

        # Privacy check: responder cannot view coordinator volunteer roster or PII
        login_as(self.client, "responder")
        self.assertEqual(self.client.get("/coordinator/volunteers").status_code, 403)
        self.client.post("/auth/logout")

        # 2. Coordinator reviews -> Pending Verification -> Approved -> Assigns Task
        login_as(self.client, "coordinator")
        vol_page = self.client.get("/coordinator/volunteers")
        self.assertEqual(vol_page.status_code, 200)
        self.assertIn(vol_app["application_code"].encode(), vol_page.data)

        self.client.post(
            f"/coordinator/volunteers/{vol_app['id']}/review",
            data={"decision": "Pending Verification"},
        )
        self.client.post(
            f"/coordinator/volunteers/{vol_app['id']}/review",
            data={"decision": "Approved", "review_notes": "Cleared for perimeter assistance."},
        )
        self.client.post(
            f"/coordinator/volunteers/{vol_app['id']}/assign",
            data={
                "incident_id": str(inc["id"]),
                "task_title": "West 125th Evacuee Assembly Guidance",
                "task_location": "NW Corner 125th St & Adam Clayton Powell Blvd",
                "task_instructions": "Assist elderly residents at safe assembly tent outside safety tape.",
            },
        )
        self.client.post("/auth/logout")

        # 3. Volunteer views assigned task, instructions, updates availability, completes task -> history
        login_as(self.client, "reporter")
        v_dash = self.client.get("/volunteer/dashboard")
        self.assertEqual(v_dash.status_code, 200)
        self.assertIn(b"West 125th Evacuee Assembly Guidance", v_dash.data)
        self.assertIn(b"NW Corner 125th St", v_dash.data)

        self.client.post(
            "/volunteer/availability",
            data={"availability_status": "On Standby", "available_time": "Evenings"},
        )

        conn = create_connection(self.db_path)
        task_row = conn.execute(
            "SELECT id FROM volunteer_assignments WHERE application_id = ?", (vol_app["id"],)
        ).fetchone()
        conn.close()

        self.client.post(
            f"/volunteer/assignments/{task_row['id']}/status",
            data={"new_status": "In Progress"},
        )
        self.client.post(
            f"/volunteer/assignments/{task_row['id']}/status",
            data={"new_status": "Completed", "completion_notes": "All residents accounted for."},
        )

        conn = create_connection(self.db_path)
        final_app = conn.execute(
            "SELECT * FROM volunteer_applications WHERE id = ?", (vol_app["id"],)
        ).fetchone()
        final_task = conn.execute(
            "SELECT * FROM volunteer_assignments WHERE id = ?", (task_row["id"],)
        ).fetchone()
        conn.close()

        self.assertEqual(final_app["status"], "Completed")
        self.assertEqual(final_task["status"], "Completed")

        # History shows completed task
        v_dash_after = self.client.get("/volunteer/dashboard")
        self.assertIn(b"All residents accounted for.", v_dash_after.data)


if __name__ == "__main__":
    unittest.main()
