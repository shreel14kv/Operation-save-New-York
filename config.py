"""Application configuration for Operation: Save New York."""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


class Config:
    """Base configuration shared across environments."""

    SECRET_KEY = os.environ.get(
        "OSNY_SECRET_KEY", "osny-dev-secret-key-change-in-production"
    )
    DATABASE_PATH = os.environ.get(
        "OSNY_DATABASE_PATH", str(BASE_DIR / "instance" / "osny.db")
    )
    PUBLIC_BASE_URL = os.environ.get("OSNY_PUBLIC_BASE_URL", "http://127.0.0.1:5000")

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    # Real Email (SMTP) configuration — left unset unless explicitly configured
    SMTP_HOST = os.environ.get("SMTP_HOST", "").strip()
    SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
    SMTP_USERNAME = os.environ.get("SMTP_USERNAME", "").strip()
    SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
    SMTP_FROM_EMAIL = os.environ.get("SMTP_FROM_EMAIL", "").strip()
    SMTP_USE_TLS = _env_bool("SMTP_USE_TLS", True)
    SMTP_USE_SSL = _env_bool("SMTP_USE_SSL", False)
    SMTP_TIMEOUT = int(os.environ.get("SMTP_TIMEOUT", "10"))

    # Real SMS (Twilio REST or custom HTTP SMS Gateway) — left unset unless configured
    TWILIO_ACCOUNT_SID = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
    TWILIO_AUTH_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
    TWILIO_FROM_NUMBER = os.environ.get("TWILIO_FROM_NUMBER", "").strip()
    SMS_WEBHOOK_URL = os.environ.get("SMS_WEBHOOK_URL", "").strip()
    SMS_API_KEY = os.environ.get("SMS_API_KEY", "").strip()
    SMS_TIMEOUT = int(os.environ.get("SMS_TIMEOUT", "10"))

    # Background Queue & Scalability settings
    NOTIFICATION_WORKER_ENABLED = _env_bool("NOTIFICATION_WORKER_ENABLED", True)
    NOTIFICATION_BATCH_SIZE = int(os.environ.get("NOTIFICATION_BATCH_SIZE", "50"))
    NOTIFICATION_SYNC_IN_TESTS = False

    # Smart Priority Score parameters
    PRIORITY_SEVERITY_WEIGHTS = {
        "Critical": 100.0,
        "High": 70.0,
        "Medium": 40.0,
        "Low": 15.0,
    }
    PRIORITY_PEOPLE_MULTIPLIER = 2.0
    PRIORITY_PEOPLE_CAP = 60.0
    PRIORITY_WAIT_PER_MINUTE = 0.5
    PRIORITY_WAIT_CAP = 50.0

    # ResQ AI Chatbot Integration (keys kept strictly server-side via environment variables)
    RESQ_AI_PROVIDER = os.environ.get("RESQ_AI_PROVIDER", "auto").strip().lower()
    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
    GEMINI_API_BASE_URL = os.environ.get(
        "GEMINI_API_BASE_URL", "https://generativelanguage.googleapis.com/v1beta"
    ).strip().rstrip("/")
    OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()
    OPENAI_BASE_URL = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")
    RESQ_AI_CUSTOM_URL = os.environ.get("RESQ_AI_CUSTOM_URL", "").strip()
    RESQ_AI_CUSTOM_KEY = os.environ.get("RESQ_AI_CUSTOM_KEY", "").strip()
    RESQ_AI_MODEL = os.environ.get("RESQ_AI_MODEL", "").strip()
    RESQ_AI_TIMEOUT = int(os.environ.get("RESQ_AI_TIMEOUT", "20"))
    RESQ_AI_RATE_LIMIT_PER_MIN = int(os.environ.get("RESQ_AI_RATE_LIMIT_PER_MIN", "20"))

    # Configurable Regional Emergency Numbers
    EMERGENCY_NUMBER_DEFAULT = os.environ.get("OSNY_EMERGENCY_NUMBER", "911").strip()
    EMERGENCY_NUMBER_INDIA = os.environ.get("OSNY_EMERGENCY_NUMBER_INDIA", "112").strip()
    RESQ_AI_DEFAULT_REGION = os.environ.get("RESQ_AI_REGION", "NYC").strip().upper()


class TestConfig(Config):
    """Configuration used by automated tests."""

    TESTING = True
    WTF_CSRF_ENABLED = False
    NOTIFICATION_WORKER_ENABLED = True
