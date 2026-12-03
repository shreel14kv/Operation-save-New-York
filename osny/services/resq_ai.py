"""ResQ AI — Responsible, provider-agnostic Emergency Assistance AI service."""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict, deque
from typing import Any, Mapping

logger = logging.getLogger(__name__)

_RATE_LOCK = threading.Lock()
_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)

RESQ_SUGGESTED_QUESTIONS = {
    "en": [
        "What should I do during a flood?",
        "What are the basic precautions during an earthquake?",
        "How can I help people affected by a disaster?",
        "What should I keep in an emergency survival kit?",
        "How can I report an emergency?",
        "How can I become a volunteer?",
        "What should I do if someone needs basic first aid?",
        "How can I prepare my family for an emergency?",
    ],
    "hi": [
        "बाढ़ के दौरान मुझे क्या करना चाहिए?",
        "भूकंप के समय बुनियादी सावधानियां क्या हैं?",
        "आपदा से प्रभावित लोगों की मदद कैसे करें?",
        "आपातकालीन सर्वाइवल किट में क्या रखना चाहिए?",
        "मैं आपातकाल की रिपोर्ट कैसे कर सकता हूँ?",
        "मैं स्वयंसेवक (Volunteer) कैसे बन सकता हूँ?",
        "किसी को प्राथमिक उपचार (First Aid) की जरूरत हो तो क्या करें?",
        "अपने परिवार को आपातकाल के लिए कैसे तैयार करें?",
    ],
}

RESQ_CATEGORIES = [
    "General Safety",
    "Floods & Water Disasters",
    "Fire Emergencies",
    "Earthquakes",
    "Medical & First Aid",
    "Road Accidents",
    "Severe Weather",
    "Building Safety & Evacuation",
    "Disaster Preparedness & Supplies",
    "Volunteer Safety & Assistance",
    "Using OSNY Platform",
]


def clear_rate_limits() -> None:
    """Reset in-memory rate limit buckets (used in test setup)."""
    with _RATE_LOCK:
        _RATE_BUCKETS.clear()


def check_rate_limit(client_key: str, limit_per_minute: int = 20) -> tuple[bool, int]:
    """Sliding-window rate limiter returning (allowed, retry_after_seconds)."""
    now = time.monotonic()
    cutoff = now - 60.0
    with _RATE_LOCK:
        bucket = _RATE_BUCKETS[client_key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= max(1, limit_per_minute):
            retry_after = max(1, int(60 - (now - bucket[0])) + 1)
            return False, retry_after
        bucket.append(now)
        return True, 0


def resolve_ai_provider(config: Mapping[str, Any]) -> str | None:
    """Determine active AI backend provider without exposing keys to callers."""
    preferred = str(config.get("RESQ_AI_PROVIDER") or "auto").strip().lower()
    has_gemini = bool(str(config.get("GEMINI_API_KEY") or "").strip())
    has_openai = bool(str(config.get("OPENAI_API_KEY") or "").strip())
    has_custom = bool(str(config.get("RESQ_AI_CUSTOM_URL") or "").strip())

    if preferred == "gemini":
        return "gemini" if has_gemini else None
    if preferred == "openai":
        return "openai" if has_openai else None
    if preferred == "custom":
        return "custom" if has_custom else None

    if has_gemini:
        return "gemini"
    if has_openai:
        return "openai"
    if has_custom:
        return "custom"
    return None


def get_emergency_number_for_region(region: str, config: Mapping[str, Any]) -> str:
    """Return configured emergency telephone number for the selected region."""
    reg = (region or config.get("RESQ_AI_DEFAULT_REGION") or "NYC").strip().upper()
    if reg in ("IN", "INDIA"):
        return str(config.get("EMERGENCY_NUMBER_INDIA") or "112")
    return str(config.get("EMERGENCY_NUMBER_DEFAULT") or "911")


def build_system_prompt(
    *,
    language: str,
    region: str,
    category: str,
    user_role: str,
    shared_locality: str | None,
    config: Mapping[str, Any],
) -> str:
    """Construct strict safety-first system prompt for ResQ AI."""
    emergency_num = get_emergency_number_for_region(region, config)
    india_num = str(config.get("EMERGENCY_NUMBER_INDIA") or "112")
    nyc_num = str(config.get("EMERGENCY_NUMBER_DEFAULT") or "911")
    lang_instruction = (
        "Respond in clear, simple Hindi (Devanagari script) so ordinary citizens can easily follow every step."
        if language == "hi"
        else "Respond in clear, simple, practical English without unnecessary jargon."
    )

    locality_note = (
        f"The user opted to share their locality: {shared_locality}. Keep advice contextually appropriate without inventing live local facts."
        if shared_locality
        else "No user locality was shared. Give general safe guidance and remind the user to check verified local alerts."
    )

    return f"""You are ResQ AI, the intelligent emergency assistance companion inside the Operation: Save New York (OSNY) platform.
{lang_instruction}

STRICT SAFETY & RESPONSIBILITY RULES (MANDATORY):
1. NEVER claim to replace professional emergency services, and NEVER claim to have contacted emergency authorities.
2. If the user describes active danger, injury, fire, collapse, gas leak, or entrapment, IMMEDIATELY instruct them to contact local emergency services first (Primary configured number: {emergency_num}; New York/US: {nyc_num}; India: {india_num}).
3. NEVER encourage untrained civilians to enter dangerous areas (floodwaters, burning/unstable buildings, downed power lines, hazmat zones) or perform hazardous rescue operations.
4. Provide ONLY safe, basic, step-by-step preparedness and basic first-aid awareness (e.g., call emergency services, keep airway clear, apply gentle direct pressure to bleeding, do not move someone with suspected spinal injury unless in immediate danger).
5. Clearly distinguish general educational safety advice from official verified emergency instructions issued by authorities.
6. NEVER invent real-time disaster status, fake sensor data, or unverified shelter addresses. If uncertain, state your limitation honestly and direct the user to local authorities or the OSNY Alert Center.
7. Context-aware triage: When a user reports an unfolding situation (e.g., flooding, smoke, medical issue), ask only 1-2 brief clarifying questions if needed, immediately list safe do's and key actions to avoid, recommend contacting {emergency_num}, and explain how to check verified updates.

PLATFORM INTEGRATION GUIDANCE (OSNY):
- Reporting an Emergency: Users can open 'Report Emergency' (/reporter/report) to submit incident category, severity, locality, address, map pin, and people affected.
- Emergency Alerts: Registered users receive locality alerts via Website Notification Bell (/notifications), Email, and SMS (when configured and consented under /notifications/preferences).
- Becoming a Volunteer: Users can opt in while reporting an emergency or apply via 'Volunteer Hub' (/volunteer/dashboard). Applications go through Application Received -> Pending Verification -> Approved -> Assigned -> Completed. Remind volunteers never to self-deploy into hazardous zones without coordinator approval.
- Incident Statuses (Role: {user_role}): Reported -> Dispatched -> In Progress -> Resolved.
- Current Selected Topic: {category}
- Location Context: {locality_note}
- Never expose or fabricate private incident reports or other users' personal details.

Format answers cleanly with short bullet steps so people under stress can read them quickly."""


def _call_gemini(
    *,
    system_prompt: str,
    history: list[dict[str, str]],
    user_message: str,
    config: Mapping[str, Any],
) -> tuple[str, str]:
    api_key = str(config.get("GEMINI_API_KEY") or "").strip()
    base_url = str(
        config.get("GEMINI_API_BASE_URL")
        or "https://generativelanguage.googleapis.com/v1beta"
    ).rstrip("/")
    model = str(config.get("RESQ_AI_MODEL") or "gemini-2.5-flash").strip()
    timeout = int(config.get("RESQ_AI_TIMEOUT", 20))

    contents = []
    for msg in history[-10:]:
        role = "model" if msg.get("role") == "assistant" else "user"
        contents.append({"role": role, "parts": [{"text": str(msg.get("content", ""))}]})
    contents.append({"role": "user", "parts": [{"text": user_message}]})

    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.3, "maxOutputTokens": 700},
    }

    url = f"{base_url}/models/{model}:generateContent"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    candidates = data.get("candidates") or []
    if not candidates:
        raise ValueError("AI provider returned no response candidates.")
    parts = candidates[0].get("content", {}).get("parts") or []
    text = "".join(str(p.get("text", "")) for p in parts).strip()
    if not text:
        raise ValueError("AI provider returned empty text.")
    return text, f"gemini:{model}"


def _call_openai_compatible(
    *,
    url: str,
    api_key: str,
    model: str,
    system_prompt: str,
    history: list[dict[str, str]],
    user_message: str,
    timeout: int,
    provider_label: str,
) -> tuple[str, str]:
    messages = [{"role": "system", "content": system_prompt}]
    for msg in history[-10:]:
        role = "assistant" if msg.get("role") == "assistant" else "user"
        messages.append({"role": role, "content": str(msg.get("content", ""))})
    messages.append({"role": "user", "content": user_message})

    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0.3,
        "max_tokens": 700,
    }
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    choices = data.get("choices") or []
    if not choices:
        raise ValueError("AI provider returned no choices.")
    text = str(choices[0].get("message", {}).get("content") or "").strip()
    if not text:
        raise ValueError("AI provider returned empty message content.")
    return text, f"{provider_label}:{model}"


def generate_resq_reply(
    *,
    user_message: str,
    history: list[dict[str, str]],
    language: str,
    region: str,
    category: str,
    user_role: str,
    shared_locality: str | None,
    config: Mapping[str, Any],
) -> dict[str, Any]:
    """Generate a live AI response via configured AI API provider."""
    provider = resolve_ai_provider(config)
    emergency_num = get_emergency_number_for_region(region, config)

    if provider is None:
        unavailable_msg = (
            f"ResQ AI लाइव AI मॉडल सेवा अभी इस सर्वर पर कॉन्फ़िगर नहीं है (API कुंजी सेट नहीं है)। "
            f"यदि आप तत्काल खतरे में हैं, तो कृपया तुरंत स्थानीय आपातकालीन सेवाओं ({emergency_num} / 112) को कॉल करें। "
            f"आप घटना की रिपोर्ट 'Report Emergency' के माध्यम से भी कर सकते हैं।"
            if language == "hi"
            else f"ResQ AI live language-model service is currently unavailable because no backend AI provider key is configured (set GEMINI_API_KEY, OPENAI_API_KEY, or RESQ_AI_CUSTOM_URL). "
            f"If you are facing an immediate emergency, contact local emergency services right away ({emergency_num} in US / 112 in India). "
            f"You can still submit a report via Report Emergency or review verified safety advisories on the platform."
        )
        return {
            "ok": False,
            "unavailable": True,
            "provider_used": None,
            "reply": unavailable_msg,
        }

    system_prompt = build_system_prompt(
        language=language,
        region=region,
        category=category,
        user_role=user_role,
        shared_locality=shared_locality,
        config=config,
    )
    timeout = int(config.get("RESQ_AI_TIMEOUT", 20))

    try:
        if provider == "gemini":
            text, provider_used = _call_gemini(
                system_prompt=system_prompt,
                history=history,
                user_message=user_message,
                config=config,
            )
        elif provider == "openai":
            base_url = str(config.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
            model = str(config.get("RESQ_AI_MODEL") or "gpt-4o-mini").strip()
            text, provider_used = _call_openai_compatible(
                url=f"{base_url}/chat/completions",
                api_key=str(config.get("OPENAI_API_KEY") or "").strip(),
                model=model,
                system_prompt=system_prompt,
                history=history,
                user_message=user_message,
                timeout=timeout,
                provider_label="openai",
            )
        else:
            custom_url = str(config.get("RESQ_AI_CUSTOM_URL") or "").strip()
            model = str(config.get("RESQ_AI_MODEL") or "resq-custom").strip()
            text, provider_used = _call_openai_compatible(
                url=custom_url,
                api_key=str(config.get("RESQ_AI_CUSTOM_KEY") or "").strip(),
                model=model,
                system_prompt=system_prompt,
                history=history,
                user_message=user_message,
                timeout=timeout,
                provider_label="custom",
            )
        return {
            "ok": True,
            "unavailable": False,
            "provider_used": provider_used,
            "reply": text,
        }
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, ValueError, KeyError) as exc:
        logger.warning("ResQ AI provider (%s) error: %s", provider, exc)
        err_msg = (
            f"ResQ AI सेवा अस्थायी रूप से उपलब्ध नहीं है। यदि यह तत्काल आपातकाल है, तो तुरंत {emergency_num} पर कॉल करें।"
            if language == "hi"
            else f"ResQ AI is temporarily unable to reach the AI service. Please try again shortly—or if this is an active emergency, contact local emergency services ({emergency_num}) immediately."
        )
        return {
            "ok": False,
            "unavailable": True,
            "provider_used": provider,
            "reply": err_msg,
        }
