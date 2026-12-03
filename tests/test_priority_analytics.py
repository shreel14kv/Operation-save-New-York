"""Smart Priority Score ranking and Analytics API tests."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from osny.services.priority import compute_smart_priority, enrich_and_rank_incidents
from tests.helpers import cleanup_test_app, login_as, make_test_app


class PriorityAndAnalyticsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app, self.db_path = make_test_app()
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        cleanup_test_app(self.app, self.db_path)

    def test_smart_priority_score_formula_and_ranking(self) -> None:
        now = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
        recent_iso = (now - timedelta(minutes=10)).isoformat()
        older_iso = (now - timedelta(minutes=60)).isoformat()

        with self.app.app_context():
            low_recent = {
                "id": 1,
                "severity": "Low",
                "status": "Reported",
                "people_affected": 2,
                "reported_at": recent_iso,
            }
            high_older = {
                "id": 2,
                "severity": "High",
                "status": "Reported",
                "people_affected": 20,
                "reported_at": older_iso,
            }
            critical_active = {
                "id": 3,
                "severity": "Critical",
                "status": "Reported",
                "people_affected": 30,
                "reported_at": recent_iso,
            }
            resolved_critical = {
                "id": 4,
                "severity": "Critical",
                "status": "Resolved",
                "people_affected": 50,
                "reported_at": older_iso,
                "resolved_at": recent_iso,
            }

            s_crit = compute_smart_priority(critical_active, now=now)
            s_high = compute_smart_priority(high_older, now=now)
            s_res = compute_smart_priority(resolved_critical, now=now)

            self.assertEqual(s_crit["severity_pts"], 100.0)
            self.assertEqual(s_crit["people_pts"], 60.0)  # capped at 60
            self.assertEqual(s_crit["wait_pts"], 5.0)     # 10m * 0.5
            self.assertEqual(s_crit["total_score"], 165.0)
            self.assertEqual(s_res["total_score"], 0.0)
            self.assertGreater(s_high["wait_pts"], s_crit["wait_pts"])

            ranked = enrich_and_rank_incidents(
                [low_recent, resolved_critical, high_older, critical_active],
                now=now,
            )
            self.assertEqual([r["id"] for r in ranked], [3, 2, 1, 4])

    def test_analytics_and_map_endpoints(self) -> None:
        login_as(self.client, "coordinator")
        res_page = self.client.get("/analytics")
        self.assertEqual(res_page.status_code, 200)

        res_map_page = self.client.get("/map")
        self.assertEqual(res_map_page.status_code, 200)

        res_api = self.client.get("/api/analytics")
        self.assertEqual(res_api.status_code, 200)
        data = res_api.get_json()
        self.assertIn("summary", data)
        self.assertIn("trends", data)
        self.assertIn("response_times", data)
        self.assertGreaterEqual(data["summary"]["demo_count"], 7)

        res_map_api = self.client.get("/api/incidents/map")
        self.assertEqual(res_map_api.status_code, 200)
        map_data = res_map_api.get_json()
        self.assertGreaterEqual(len(map_data["incidents"]), 1)
        self.assertIn("volunteer_count", map_data["incidents"][0])


if __name__ == "__main__":
    unittest.main()
