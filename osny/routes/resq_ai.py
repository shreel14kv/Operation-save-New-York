"""Backend API endpoints for ResQ AI Emergency Assistance Chatbot."""

from __future__ import annotations

import logging
import uuid

from flask import Blueprint, current_app, g, jsonify, request, session

from osny.db import get_db, utc_now_iso
from osny.services.resq_ai import (
    RESQ_CATEGORIES,
    RESQ_SUGGESTED_QUESTIONS,
    check_rate_limit,
    generate_resq_reply,
)

resq_bp = Blueprint("resq_ai", __name__, url_prefix="/api/resq-ai")
logger = logging.getLogger(__name__)


def _ensure_session_key() -> str:
    key = session.get("resq_session_key")
    if not key:
        key = str(uuid.uuid4())
        session["resq_session_key"] = key
    return key


@resq_bp.route("/config")
def get_config():
    """Return non-sensitive ResQ AI configuration, suggested questions, and current session history."""
    language = session.get("resq_language", "en")
    region = session.get("resq_region", current_app.config.get("RESQ_AI_DEFAULT_REGION", "NYC"))
    history = session.get("resq_history", [])
    consent_saved = bool(session.get("resq_consent_saved", False))
    share_location = bool(session.get("resq_share_location", False))

    return jsonify(
        {
            "language": language,
            "region": region,
            "consent_saved": consent_saved,
            "share_location": share_location,
            "categories": RESQ_CATEGORIES,
            "suggested_questions": RESQ_SUGGESTED_QUESTIONS,
            "history": history,
            "user_locality": g.user["locality"] if (g.get("user") and share_location) else None,
        }
    )


@resq_bp.route("/chat", methods=["POST"])
def chat():
    """Process a user prompt via the configured AI model with safety guards and rate limiting."""
    data = request.get_json(silent=True) or {}
    user_message = str(data.get("message") or "").strip()
    if not user_message:
        return jsonify({"ok": False, "error": "Please enter a question for ResQ AI."}), 400
    if len(user_message) > 1500:
        return jsonify({"ok": False, "error": "Please keep questions under 1500 characters."}), 400

    language = str(data.get("language") or session.get("resq_language") or "en").strip().lower()
    if language not in ("en", "hi"):
        language = "en"

    region = str(
        data.get("region")
        or session.get("resq_region")
        or current_app.config.get("RESQ_AI_DEFAULT_REGION", "NYC")
    ).strip().upper()
    if region not in ("NYC", "IN", "OTHER"):
        region = "NYC"

    category = str(data.get("category") or "General Safety").strip()
    if category not in RESQ_CATEGORIES:
        category = "General Safety"

    consent_saved = bool(data.get("consent_saved", session.get("resq_consent_saved", False)))
    share_location = bool(data.get("share_location", session.get("resq_share_location", False)))

    session["resq_language"] = language
    session["resq_region"] = region
    session["resq_consent_saved"] = consent_saved
    session["resq_share_location"] = share_location

    sess_key = _ensure_session_key()
    rate_key = f"user:{g.user['id']}" if g.get("user") else f"sess:{sess_key}:{request.remote_addr or 'local'}"
    limit = int(current_app.config.get("RESQ_AI_RATE_LIMIT_PER_MIN", 20))
    allowed, retry_after = check_rate_limit(rate_key, limit_per_minute=limit)
    if not allowed:
        return (
            jsonify(
                {
                    "ok": False,
                    "rate_limited": True,
                    "error": f"Rate limit reached. Please wait {retry_after} seconds before sending another message.",
                }
            ),
            429,
        )

    history = list(session.get("resq_history") or [])
    user_role = g.user["role"] if g.get("user") else "guest"
    shared_locality = (
        f"{g.user['locality']}, {g.user['borough']}"
        if (g.get("user") and share_location)
        else None
    )

    result = generate_resq_reply(
        user_message=user_message,
        history=history,
        language=language,
        region=region,
        category=category,
        user_role=user_role,
        shared_locality=shared_locality,
        config=current_app.config,
    )

    # Update session context retention (kept concise, no private PII)
    now = utc_now_iso()
    user_entry = {
        "role": "user",
        "category": category,
        "content": user_message,
        "created_at": now,
    }
    assistant_entry = {
        "role": "assistant",
        "category": category,
        "content": result["reply"],
        "provider_used": result.get("provider_used"),
        "unavailable": result.get("unavailable", False),
        "created_at": now,
        "message_id": None,
    }

    if result["ok"]:
        history.append(user_entry)
        history.append(assistant_entry)
        session["resq_history"] = history[-16:]

    # Persist to SQLite ONLY when user consented to save history
    if consent_saved and result["ok"]:
        db = get_db()
        conv = db.execute(
            "SELECT id FROM resq_conversations WHERE session_key = ?",
            (sess_key,),
        ).fetchone()
        user_id = g.user["id"] if g.get("user") else None
        if conv is None:
            cur = db.execute(
                """
                INSERT INTO resq_conversations (
                    session_key, user_id, consent_saved, language, region, created_at, updated_at
                ) VALUES (?, ?, 1, ?, ?, ?, ?)
                """,
                (sess_key, user_id, language, region, now, now),
            )
            conv_id = cur.lastrowid
        else:
            conv_id = conv["id"]
            db.execute(
                """
                UPDATE resq_conversations
                SET user_id = COALESCE(user_id, ?), consent_saved = 1, language = ?, region = ?, updated_at = ?
                WHERE id = ?
                """,
                (user_id, language, region, now, conv_id),
            )

        db.execute(
            """
            INSERT INTO resq_messages (conversation_id, role, category, content, provider_used, created_at)
            VALUES (?, 'user', ?, ?, NULL, ?)
            """,
            (conv_id, category, user_message, now),
        )
        cur_ai = db.execute(
            """
            INSERT INTO resq_messages (conversation_id, role, category, content, provider_used, created_at)
            VALUES (?, 'assistant', ?, ?, ?, ?)
            """,
            (conv_id, category, result["reply"], result.get("provider_used"), now),
        )
        assistant_entry["message_id"] = cur_ai.lastrowid
        db.commit()
        session["resq_history"] = history[-16:]

    logger.info(
        "ResQ AI interaction role=%s category=%s lang=%s region=%s ok=%s",
        user_role,
        category,
        language,
        region,
        result["ok"],
    )

    status_code = 200 if result["ok"] else 503
    return (
        jsonify(
            {
                "ok": result["ok"],
                "unavailable": result["unavailable"],
                "reply": result["reply"],
                "message_id": assistant_entry.get("message_id"),
                "provider_used": result.get("provider_used"),
                "language": language,
                "region": region,
            }
        ),
        status_code,
    )


@resq_bp.route("/clear", methods=["POST"])
def clear_chat():
    """Clear current session history and delete any consented DB conversation for this session."""
    sess_key = session.get("resq_session_key")
    session.pop("resq_history", None)
    if sess_key:
        db = get_db()
        db.execute("DELETE FROM resq_conversations WHERE session_key = ?", (sess_key,))
        db.commit()
    return jsonify({"ok": True})


@resq_bp.route("/feedback", methods=["POST"])
def submit_feedback():
    """Record user feedback (helpful / not_helpful / unsafe_report) on an AI reply."""
    data = request.get_json(silent=True) or {}
    rating = str(data.get("rating") or "").strip()
    reason = str(data.get("reason") or "").strip()[:500]
    message_id = data.get("message_id")
    excerpt = str(data.get("excerpt") or "").strip()[:400]

    if rating not in ("helpful", "not_helpful", "unsafe_report"):
        return jsonify({"ok": False, "error": "Invalid feedback type."}), 400

    db = get_db()
    now = utc_now_iso()
    user_id = g.user["id"] if g.get("user") else None

    target_msg_id = None
    if isinstance(message_id, int) or (isinstance(message_id, str) and message_id.isdigit()):
        row = db.execute("SELECT id FROM resq_messages WHERE id = ?", (int(message_id),)).fetchone()
        if row:
            target_msg_id = row["id"]

    # If session wasn't persisted yet, create a lightweight anonymized feedback record row if needed
    if target_msg_id is None:
        sess_key = _ensure_session_key()
        conv = db.execute(
            "SELECT id FROM resq_conversations WHERE session_key = ?", (sess_key,)
        ).fetchone()
        if conv is None:
            cur = db.execute(
                """
                INSERT INTO resq_conversations (
                    session_key, user_id, consent_saved, language, region, created_at, updated_at
                ) VALUES (?, ?, 0, ?, ?, ?, ?)
                """,
                (
                    sess_key,
                    user_id,
                    session.get("resq_language", "en"),
                    session.get("resq_region", "NYC"),
                    now,
                    now,
                ),
            )
            conv_id = cur.lastrowid
        else:
            conv_id = conv["id"]

        cur_m = db.execute(
            """
            INSERT INTO resq_messages (conversation_id, role, category, content, provider_used, created_at)
            VALUES (?, 'assistant', 'Feedback Excerpt', ?, NULL, ?)
            """,
            (conv_id, excerpt or "[Unstored response]", now),
        )
        target_msg_id = cur_m.lastrowid

    db.execute(
        """
        INSERT INTO resq_feedback (message_id, user_id, rating, reason, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (target_msg_id, user_id, rating, reason or None, now),
    )
    db.commit()
    return jsonify({"ok": True})
