"""Smart Priority Score engine combining severity, people affected, and waiting time."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from flask import current_app


def _parse_iso(ts: str | None) -> datetime:
    if not ts:
        return datetime.now(timezone.utc)
    try:
        dt = datetime.fromisoformat(ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return datetime.now(timezone.utc)


def compute_smart_priority(incident: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """Compute transparent Smart Priority Score & wait metrics for an incident."""
    cfg = current_app.config
    ref_now = now or datetime.now(timezone.utc)

    severity = incident.get("severity", "Low")
    status = incident.get("status", "Reported")
    people_affected = max(0, int(incident.get("people_affected") or 0))
    reported_dt = _parse_iso(incident.get("reported_at"))

    severity_weights = cfg.get(
        "PRIORITY_SEVERITY_WEIGHTS",
        {"Critical": 100.0, "High": 70.0, "Medium": 40.0, "Low": 15.0},
    )
    people_multiplier = float(cfg.get("PRIORITY_PEOPLE_MULTIPLIER", 2.0))
    people_cap = float(cfg.get("PRIORITY_PEOPLE_CAP", 60.0))
    wait_per_minute = float(cfg.get("PRIORITY_WAIT_PER_MINUTE", 0.5))
    wait_cap = float(cfg.get("PRIORITY_WAIT_CAP", 50.0))

    severity_pts = float(severity_weights.get(severity, 15.0))
    people_pts = round(min(people_affected * people_multiplier, people_cap), 1)

    if status == "Resolved":
        resolved_dt = _parse_iso(incident.get("resolved_at"))
        wait_minutes = max(0, int((resolved_dt - reported_dt).total_seconds() // 60))
        wait_pts = 0.0
        total_score = 0.0
        tier = "Resolved"
    else:
        wait_minutes = max(0, int((ref_now - reported_dt).total_seconds() // 60))
        wait_pts = round(min(wait_minutes * wait_per_minute, wait_cap), 1)
        total_score = round(severity_pts + people_pts + wait_pts, 1)
        if total_score >= 130 or severity == "Critical":
            tier = "Critical"
        elif total_score >= 90 or severity == "High":
            tier = "High"
        elif total_score >= 50 or severity == "Medium":
            tier = "Medium"
        else:
            tier = "Low"

    return {
        "total_score": total_score,
        "severity_pts": severity_pts,
        "people_pts": people_pts,
        "wait_pts": wait_pts,
        "wait_minutes": wait_minutes,
        "priority_tier": tier,
    }


def enrich_and_rank_incidents(rows: list[Any], now: datetime | None = None) -> list[dict[str, Any]]:
    """Convert SQLite rows to dicts enriched with Smart Priority Score, ranked by urgency."""
    ref_now = now or datetime.now(timezone.utc)
    enriched = []
    for row in rows:
        item = dict(row)
        item.update(compute_smart_priority(item, now=ref_now))
        enriched.append(item)

    enriched.sort(
        key=lambda x: (
            1 if x["status"] == "Resolved" else 0,
            -x["total_score"],
            x.get("reported_at", ""),
        )
    )
    return enriched
