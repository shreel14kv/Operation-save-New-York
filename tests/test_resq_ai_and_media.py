"""Automated tests for ResQ AI chatbot (safety, AI APIs, Hindi/English, rate limits, privacy) and image assets."""

from __future__ import annotations

import json
import pathlib
import re
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from osny.db import create_connection
from osny.services.resq_ai import clear_rate_limits
from osny.utils.constants import CATEGORY_MEDIA, INCIDENT_TYPES
from tests.helpers import cleanup_test_app, login_as, make_test_app


class _MockAiHandler(BaseHTTPRequestHandler):
    captured_requests: list[dict] = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8")
        body = json.loads(raw)
        self.__class__.captured_requests.append(
            {
                "path": self.path,
                "headers": {k.lower(): v for k, v in self.headers.items()},
                "body": body,
            }
        )

        if ":generateContent" in self.path:
            resp = {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": "1. Call 112/911 immediately if anyone is in danger.\n2. Move to higher ground and avoid floodwaters."
                                }
                            ]
                        }
                    }
                ]
            }
        else:
            resp = {
                "choices": [
                    {
                        "message": {
                            "content": "Safe flood guidance: Avoid walking or driving through floodwater and follow verified alerts."
                        }
                    }
                ]
            }

        encoded = json.dumps(resp).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, format, *args):
        return


class ResQAiAndMediaTests(unittest.TestCase):
    def setUp(self) -> None:
        clear_rate_limits()

    def test_all_category_and_template_images_exist_and_serve_200(self) -> None:
        app, db_path = make_test_app()
        client = app.test_client()
        try:
            static_root = pathlib.Path("osny/static")
            for cat in INCIDENT_TYPES:
                self.assertIn(cat, CATEGORY_MEDIA)
                media = CATEGORY_MEDIA[cat]
                self.assertTrue((static_root / media["image"]).exists(), f"Missing {media['image']}")
                self.assertTrue((static_root / media["fallback"]).exists(), f"Missing {media['fallback']}")
                self.assertGreater((static_root / media["image"]).stat().st_size, 1000)
                with client.get(f"/static/{media['image']}") as r_img:
                    self.assertEqual(r_img.status_code, 200)

            for extra_img in (
                "img/photos/hero-operations-team.jpg",
                "img/photos/workflow-reporting.jpg",
                "img/photos/workflow-alerts.jpg",
                "img/photos/workflow-coordination.jpg",
                "img/photos/volunteer-supplies.jpg",
                "img/photos/volunteer-medical.jpg",
                "img/photos/volunteer-teamwork.jpg",
                "img/fallbacks/fallback-hero.svg",
                "img/fallbacks/fallback-volunteer.svg",
            ):
                self.assertTrue((static_root / extra_img).exists(), f"Missing {extra_img}")
                with client.get(f"/static/{extra_img}") as r_extra:
                    self.assertEqual(r_extra.status_code, 200)

            home = client.get("/")
            self.assertEqual(home.status_code, 200)
            self.assertIn(b"hero-operations-team.jpg", home.data)
            self.assertIn(b"volunteer-supplies.jpg", home.data)
            self.assertIn(b"ResQ AI", home.data)
        finally:
            cleanup_test_app(app, db_path)

    def test_resq_ai_unconfigured_fails_honestly_and_never_fakes_model(self) -> None:
        app, db_path = make_test_app(
            GEMINI_API_KEY="",
            OPENAI_API_KEY="",
            RESQ_AI_CUSTOM_URL="",
        )
        client = app.test_client()
        try:
            res = client.post(
                "/api/resq-ai/chat",
                json={"message": "What should I do during a flood?", "language": "en", "region": "IN"},
            )
            self.assertEqual(res.status_code, 503)
            data = res.get_json()
            self.assertFalse(data["ok"])
            self.assertTrue(data["unavailable"])
            self.assertIn("112", data["reply"])
        finally:
            cleanup_test_app(app, db_path)

    def test_resq_ai_gemini_api_context_hindi_privacy_consent_feedback_and_ratelimit(self) -> None:
        _MockAiHandler.captured_requests = []
        server = HTTPServer(("127.0.0.1", 0), _MockAiHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        secret_sentinel = "SECRET-GEMINI-KEY-DO-NOT-EXPOSE"
        app, db_path = make_test_app(
            RESQ_AI_PROVIDER="gemini",
            GEMINI_API_KEY=secret_sentinel,
            GEMINI_API_BASE_URL=f"http://127.0.0.1:{port}",
            RESQ_AI_MODEL="gemini-2.5-flash",
            RESQ_AI_RATE_LIMIT_PER_MIN=3,
        )
        client = app.test_client()
        try:
            # Key must never leak to frontend config or HTML
            home_html = client.get("/").data.decode("utf-8")
            cfg_json = client.get("/api/resq-ai/config").data.decode("utf-8")
            self.assertNotIn(secret_sentinel, home_html)
            self.assertNotIn(secret_sentinel, cfg_json)

            login_as(client, "reporter")

            # Turn 1: English + India region (112) + consent_saved=False + share_location=True
            r1 = client.post(
                "/api/resq-ai/chat",
                json={
                    "message": "There is flooding in my locality. What should I do?",
                    "language": "en",
                    "region": "IN",
                    "category": "Floods & Water Disasters",
                    "consent_saved": False,
                    "share_location": True,
                },
            )
            self.assertEqual(r1.status_code, 200)
            d1 = r1.get_json()
            self.assertTrue(d1["ok"])
            self.assertEqual(d1["provider_used"], "gemini:gemini-2.5-flash")

            # Check sent system prompt and privacy (locality included, reporter PII NOT included)
            req1 = _MockAiHandler.captured_requests[0]
            self.assertEqual(req1["headers"].get("x-goog-api-key"), secret_sentinel)
            sys_txt = req1["body"]["system_instruction"]["parts"][0]["text"]
            self.assertIn("112", sys_txt)
            self.assertIn("Midtown Manhattan", sys_txt)
            self.assertNotIn("reporter@osny.nyc", sys_txt)
            self.assertNotIn("+12125550114", sys_txt)

            # Because consent_saved=False, DB must have 0 persisted messages
            conn = create_connection(db_path)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM resq_messages").fetchone()[0], 0)
            conn.close()

            # Turn 2: Hindi + consent_saved=True + conversation continuity check
            r2 = client.post(
                "/api/resq-ai/chat",
                json={
                    "message": "बाढ़ में बिजली के खंभों के पास क्या सावधानी रखें?",
                    "language": "hi",
                    "region": "IN",
                    "category": "Floods & Water Disasters",
                    "consent_saved": True,
                    "share_location": False,
                },
            )
            self.assertEqual(r2.status_code, 200)
            d2 = r2.get_json()
            self.assertIsNotNone(d2["message_id"])

            req2 = _MockAiHandler.captured_requests[1]
            # Multi-turn history passed to model (Turn 1 user + Turn 1 model + Turn 2 user = 3 contents)
            self.assertEqual(len(req2["body"]["contents"]), 3)
            sys_txt2 = req2["body"]["system_instruction"]["parts"][0]["text"]
            self.assertIn("Hindi", sys_txt2)
            self.assertIn("No user locality was shared", sys_txt2)

            # Feedback & unsafe reporting persisted
            fb = client.post(
                "/api/resq-ai/feedback",
                json={"rating": "helpful", "message_id": d2["message_id"]},
            )
            self.assertEqual(fb.status_code, 200)
            unsafe_fb = client.post(
                "/api/resq-ai/feedback",
                json={
                    "rating": "unsafe_report",
                    "message_id": d2["message_id"],
                    "reason": "Test safety review",
                },
            )
            self.assertEqual(unsafe_fb.status_code, 200)

            conn = create_connection(db_path)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM resq_messages").fetchone()[0], 2)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM resq_feedback").fetchone()[0], 2)
            conn.close()

            # Turn 3 succeeds; Turn 4 hits rate limit (limit=3/min)
            r3 = client.post("/api/resq-ai/chat", json={"message": "Survival kit checklist?"})
            self.assertEqual(r3.status_code, 200)
            r4 = client.post("/api/resq-ai/chat", json={"message": "One more question"})
            self.assertEqual(r4.status_code, 429)

            # Clear chat deletes consented DB conversation & session history
            clr = client.post("/api/resq-ai/clear")
            self.assertEqual(clr.status_code, 200)
            conn = create_connection(db_path)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM resq_conversations").fetchone()[0], 0)
            conn.close()
        finally:
            server.shutdown()
            server.server_close()
            cleanup_test_app(app, db_path)

    def test_resq_ai_openai_provider_and_csrf_protection(self) -> None:
        _MockAiHandler.captured_requests = []
        server = HTTPServer(("127.0.0.1", 0), _MockAiHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        app, db_path = make_test_app(
            WTF_CSRF_ENABLED=True,
            RESQ_AI_PROVIDER="openai",
            OPENAI_API_KEY="sk-test-openai-key",
            OPENAI_BASE_URL=f"http://127.0.0.1:{port}",
            RESQ_AI_MODEL="gpt-4o-mini",
        )
        client = app.test_client()
        try:
            # Missing CSRF token rejected
            no_csrf = client.post("/api/resq-ai/chat", json={"message": "Fire safety?"})
            self.assertEqual(no_csrf.status_code, 403)

            # Extract meta CSRF token from homepage
            home = client.get("/")
            m = re.search(rb'<meta name="csrf-token" content="([^"]+)"', home.data)
            self.assertIsNotNone(m)
            token = m.group(1).decode("utf-8")

            ok_res = client.post(
                "/api/resq-ai/chat",
                headers={"X-CSRFToken": token},
                json={"message": "What should I do during a flood?", "region": "NYC"},
            )
            self.assertEqual(ok_res.status_code, 200)
            payload = ok_res.get_json()
            self.assertEqual(payload["provider_used"], "openai:gpt-4o-mini")
            self.assertIn("Avoid walking or driving through floodwater", payload["reply"])
        finally:
            server.shutdown()
            server.server_close()
            cleanup_test_app(app, db_path)


if __name__ == "__main__":
    unittest.main()
