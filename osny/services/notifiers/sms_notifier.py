"""Real SMS adapter supporting Twilio REST API or HTTP SMS Gateway."""

from __future__ import annotations

import base64
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Mapping

from osny.services.notifiers.email_notifier import DeliveryResult

logger = logging.getLogger(__name__)


def send_emergency_sms(
    *,
    to_number: str | None,
    message: str,
    config: Mapping[str, Any],
    metadata: dict[str, Any] | None = None,
) -> DeliveryResult:
    """Send an SMS alert via Twilio or configured SMS webhook. Fails honestly if unconfigured."""
    if not to_number or not str(to_number).strip():
        return DeliveryResult(
            success=False,
            status="failed",
            provider_name="sms",
            error_message="Recipient mobile number is missing.",
        )

    cleaned_number = str(to_number).strip()
    twilio_sid = str(config.get("TWILIO_ACCOUNT_SID") or "").strip()
    twilio_token = str(config.get("TWILIO_AUTH_TOKEN") or "").strip()
    twilio_from = str(config.get("TWILIO_FROM_NUMBER") or "").strip()
    webhook_url = str(config.get("SMS_WEBHOOK_URL") or "").strip()
    timeout = int(config.get("SMS_TIMEOUT", 10))

    if twilio_sid and twilio_token and twilio_from:
        url = f"https://api.twilio.com/2010-04-01/Accounts/{twilio_sid}/Messages.json"
        form_data = urllib.parse.urlencode(
            {
                "To": cleaned_number,
                "From": twilio_from,
                "Body": message,
            }
        ).encode("utf-8")
        creds = base64.b64encode(f"{twilio_sid}:{twilio_token}".encode("utf-8")).decode("ascii")
        req = urllib.request.Request(
            url,
            data=form_data,
            headers={
                "Authorization": f"Basic {creds}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
                return DeliveryResult(
                    success=True,
                    status="sent",
                    provider_name="twilio",
                    provider_message_id=payload.get("sid"),
                )
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, ValueError) as exc:
            logger.exception("Twilio SMS error for %s", cleaned_number)
            return DeliveryResult(
                success=False,
                status="failed",
                provider_name="twilio",
                error_message=f"Twilio API error: {exc}",
            )

    if webhook_url:
        headers = {"Content-Type": "application/json"}
        api_key = str(config.get("SMS_API_KEY") or "").strip()
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        body_bytes = json.dumps(
            {
                "to": cleaned_number,
                "body": message,
                "metadata": metadata or {},
            }
        ).encode("utf-8")
        req = urllib.request.Request(webhook_url, data=body_bytes, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw_resp = resp.read().decode("utf-8", errors="replace")
                msg_id = None
                try:
                    parsed = json.loads(raw_resp)
                    if isinstance(parsed, dict):
                        msg_id = str(parsed.get("message_id") or parsed.get("id") or "") or None
                except ValueError:
                    msg_id = None
                if 200 <= resp.status < 300:
                    return DeliveryResult(
                        success=True,
                        status="sent",
                        provider_name="sms_webhook",
                        provider_message_id=msg_id,
                    )
                return DeliveryResult(
                    success=False,
                    status="failed",
                    provider_name="sms_webhook",
                    error_message=f"SMS gateway returned HTTP {resp.status}",
                )
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as exc:
            logger.exception("SMS gateway error for %s", cleaned_number)
            return DeliveryResult(
                success=False,
                status="failed",
                provider_name="sms_webhook",
                error_message=f"SMS gateway error: {exc}",
            )

    msg = "SMS provider not configured (set TWILIO_* or SMS_WEBHOOK_URL). Delivery not simulated."
    logger.warning("SMS delivery skipped/failed for %s: %s", cleaned_number, msg)
    return DeliveryResult(
        success=False,
        status="failed",
        provider_name="sms_unconfigured",
        error_message=msg,
    )
