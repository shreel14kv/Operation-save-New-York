"""Shared test helpers for Operation: Save New York."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from config import TestConfig
from osny import create_app


def make_test_app(**config_overrides):
    """Create an isolated Flask app backed by a temporary SQLite database."""
    fd, db_path = tempfile.mkstemp(prefix="osny_test_", suffix=".db")
    os.close(fd)

    class CustomTestConfig(TestConfig):
        DATABASE_PATH = db_path
        SECRET_KEY = "test-secret-key"
        WTF_CSRF_ENABLED = False
        NOTIFICATION_WORKER_ENABLED = True
        NOTIFICATION_SYNC_IN_TESTS = False
        SMTP_HOST = ""
        TWILIO_ACCOUNT_SID = ""
        TWILIO_AUTH_TOKEN = ""
        TWILIO_FROM_NUMBER = ""
        SMS_WEBHOOK_URL = ""

    for k, v in config_overrides.items():
        setattr(CustomTestConfig, k, v)

    app = create_app(CustomTestConfig)
    return app, db_path


def cleanup_test_app(app, db_path: str) -> None:
    """Stop background worker and remove temporary SQLite files."""
    qm = app.extensions.get("notification_queue")
    if qm is not None:
        qm.stop(timeout=2.0)

    for suffix in ("", "-wal", "-shm"):
        p = Path(f"{db_path}{suffix}")
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass


def login_as(client, username: str, password: str = "SaveNY2026!"):
    """Helper to authenticate test client via login endpoint."""
    return client.post(
        "/auth/login",
        data={"identifier": username, "password": password},
        follow_redirects=False,
    )
