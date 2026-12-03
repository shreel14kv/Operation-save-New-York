"""Render verification for all role views and strict CSRF protection checks."""

from __future__ import annotations

import re
import unittest

from tests.helpers import cleanup_test_app, make_test_app


def _extract_csrf(html_bytes: bytes) -> str:
    match = re.search(rb'name="csrf_token"\s+value="([^"]+)"', html_bytes)
    return match.group(1).decode("utf-8") if match else ""


class PagesAndCsrfTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app, self.db_path = make_test_app(WTF_CSRF_ENABLED=True)
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        cleanup_test_app(self.app, self.db_path)

    def _csrf_login(self, username: str) -> None:
        page = self.client.get("/auth/login")
        self.assertEqual(page.status_code, 200)
        token = _extract_csrf(page.data)
        self.assertTrue(token)
        res = self.client.post(
            "/auth/login",
            data={"identifier": username, "password": "SaveNY2026!", "csrf_token": token},
            follow_redirects=False,
        )
        self.assertEqual(res.status_code, 302)

    def _csrf_logout(self) -> None:
        home = self.client.get("/")
        token = _extract_csrf(home.data)
        self.client.post("/auth/logout", data={"csrf_token": token})

    def test_csrf_blocks_unprotected_post(self) -> None:
        res = self.client.post(
            "/auth/login",
            data={"identifier": "coordinator", "password": "SaveNY2026!"},
        )
        self.assertEqual(res.status_code, 403)

    def test_all_pages_render_cleanly_across_roles(self) -> None:
        # Public routes
        for path in ("/", "/auth/login", "/auth/register", "/health", "/api/public/map"):
            self.assertEqual(self.client.get(path).status_code, 200, f"Failed GET {path}")

        # Coordinator pages
        self._csrf_login("coordinator")
        for path in (
            "/coordinator/board",
            "/coordinator/teams",
            "/coordinator/volunteers",
            "/coordinator/notifications",
            "/analytics",
            "/map",
            "/incidents/1",
            "/notifications/",
            "/notifications/preferences",
            "/auth/profile",
        ):
            self.assertEqual(self.client.get(path).status_code, 200, f"Coordinator failed GET {path}")
        self._csrf_logout()

        # Admin page
        self._csrf_login("admin")
        self.assertEqual(self.client.get("/admin/dashboard").status_code, 200)
        self._csrf_logout()

        # Reporter + Volunteer pages
        self._csrf_login("reporter")
        for path in ("/reporter/dashboard", "/reporter/report", "/volunteer/dashboard"):
            self.assertEqual(self.client.get(path).status_code, 200, f"Reporter failed GET {path}")
        self._csrf_logout()

        # Citizen page
        self._csrf_login("citizen")
        self.assertEqual(self.client.get("/citizen/dashboard").status_code, 200)
        self._csrf_logout()

        # Standalone Volunteer role + application POST with CSRF
        self._csrf_login("volunteer")
        v_page = self.client.get("/volunteer/dashboard")
        self.assertEqual(v_page.status_code, 200)
        token = _extract_csrf(v_page.data)
        apply_res = self.client.post(
            "/volunteer/apply",
            data={
                "csrf_token": token,
                "full_name": "David Chen",
                "mobile_number": "+12125550135",
                "borough": "Manhattan",
                "locality": "Midtown Manhattan",
                "available_time": "Weekends",
                "availability_status": "Available Now",
                "skills": ["Supply & Shelter Logistics"],
                "assistance_type": "Shelter supply organization",
                "preferred_role": "Supply & Shelter Coordinator",
            },
            follow_redirects=True,
        )
        self.assertEqual(apply_res.status_code, 200)
        self._csrf_logout()

        # Responder page
        self._csrf_login("responder")
        self.assertEqual(self.client.get("/responder/dashboard").status_code, 200)


if __name__ == "__main__":
    unittest.main()
