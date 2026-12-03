"""Database analytics and coordinator summary aggregations."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from osny.db import get_db


def _minutes_between(start_iso: str | None, end_iso: str | None) -> float | None:
    if not start_iso or not end_iso:
        return None
    try:
        start = datetime.fromisoformat(start_iso)
        end = datetime.fromisoformat(end_iso)
        diff = (end - start).total_seconds() / 60.0
        return round(max(0.0, diff), 1)
    except ValueError:
        return None


def get_board_summary() -> dict[str, Any]:
    """Return operational KPIs, volunteer totals, alert metrics, and counts by type/borough/status."""
    db = get_db()
    rows = [dict(r) for r in db.execute("SELECT * FROM incidents").fetchall()]
    teams = [dict(r) for r in db.execute("SELECT status FROM teams").fetchall()]
    vol_apps = [dict(r) for r in db.execute("SELECT status, availability_status FROM volunteer_applications").fetchall()]
    deliv_counts = db.execute(
        """
        SELECT
            COUNT(*) AS total_deliveries,
            SUM(CASE WHEN status = 'sent' THEN 1 ELSE 0 END) AS sent_count,
            SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) AS pending_count,
            SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed_count,
            SUM(CASE WHEN status = 'skipped' THEN 1 ELSE 0 END) AS skipped_count
        FROM notification_deliveries
        """
    ).fetchone()
    web_alerts_count = db.execute("SELECT COUNT(*) FROM notifications").fetchone()[0]

    active = [r for r in rows if r["status"] != "Resolved"]
    critical_active = [r for r in active if r["severity"] == "Critical"]
    unassigned = [r for r in rows if r["status"] == "Reported"]
    resolved = [r for r in rows if r["status"] == "Resolved"]
    verified_count = sum(1 for r in rows if r["verification_status"] == "Approved")
    pending_verification_count = sum(1 for r in rows if r["verification_status"] == "Pending")
    demo_count = sum(1 for r in rows if r.get("is_demo", 0) == 1)
    live_count = len(rows) - demo_count

    dispatch_times = [
        m for r in rows if (m := _minutes_between(r["reported_at"], r["dispatched_at"])) is not None
    ]
    resolve_times = [
        m for r in resolved if (m := _minutes_between(r["reported_at"], r["resolved_at"])) is not None
    ]

    by_type: dict[str, int] = {}
    by_borough: dict[str, int] = {}
    by_status: dict[str, int] = {"Reported": 0, "Dispatched": 0, "In Progress": 0, "Resolved": 0}
    by_severity: dict[str, int] = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}

    for r in rows:
        by_type[r["incident_type"]] = by_type.get(r["incident_type"], 0) + 1
        by_borough[r["borough"]] = by_borough.get(r["borough"], 0) + 1
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1
        by_severity[r["severity"]] = by_severity.get(r["severity"], 0) + 1

    free_teams = sum(1 for t in teams if t["status"] == "Free")
    busy_teams = sum(1 for t in teams if t["status"] == "Busy")

    available_volunteers = sum(
        1 for v in vol_apps if v["status"] == "Approved" and v.get("availability_status") != "Unavailable"
    )
    assigned_volunteers = sum(1 for v in vol_apps if v["status"] == "Assigned")
    pending_volunteers = sum(
        1 for v in vol_apps if v["status"] in ("Application Received", "Pending Verification")
    )

    return {
        "total_incidents": len(rows),
        "active_count": len(active),
        "critical_active_count": len(critical_active),
        "unassigned_count": len(unassigned),
        "resolved_count": len(resolved),
        "verified_count": verified_count,
        "pending_verification_count": pending_verification_count,
        "demo_count": demo_count,
        "live_count": live_count,
        "free_teams_count": free_teams,
        "busy_teams_count": busy_teams,
        "available_volunteers_count": available_volunteers,
        "assigned_volunteers_count": assigned_volunteers,
        "pending_volunteers_count": pending_volunteers,
        "total_volunteers_count": len(vol_apps),
        "avg_dispatch_minutes": round(sum(dispatch_times) / len(dispatch_times), 1)
        if dispatch_times
        else 0.0,
        "avg_resolve_minutes": round(sum(resolve_times) / len(resolve_times), 1)
        if resolve_times
        else 0.0,
        "by_type": dict(sorted(by_type.items(), key=lambda item: -item[1])),
        "by_borough": dict(sorted(by_borough.items(), key=lambda item: -item[1])),
        "by_status": by_status,
        "by_severity": by_severity,
        "alert_stats": {
            "web_alerts": int(web_alerts_count or 0),
            "total_deliveries": int(deliv_counts["total_deliveries"] or 0),
            "sent": int(deliv_counts["sent_count"] or 0),
            "pending": int(deliv_counts["pending_count"] or 0),
            "failed": int(deliv_counts["failed_count"] or 0),
            "skipped": int(deliv_counts["skipped_count"] or 0),
        },
    }


def get_recent_activity(limit: int = 8) -> list[dict[str, Any]]:
    """Return recent incident timeline activity for homepage & operations dashboards."""
    db = get_db()
    rows = db.execute(
        """
        SELECT iu.*,
               i.tracking_code,
               i.title AS incident_title,
               i.locality,
               i.severity,
               i.is_demo,
               u.full_name AS actor_name,
               u.role AS actor_role
        FROM incident_updates iu
        JOIN incidents i ON iu.incident_id = i.id
        LEFT JOIN users u ON iu.user_id = u.id
        ORDER BY iu.created_at DESC, iu.id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [dict(r) for r in rows]


def get_chart_analytics() -> dict[str, Any]:
    """Return structured datasets consumed by Chart.js on the Analytics Dashboard."""
    db = get_db()
    rows = [
        dict(r)
        for r in db.execute(
            "SELECT * FROM incidents ORDER BY reported_at ASC"
        ).fetchall()
    ]
    summary = get_board_summary()

    trend_buckets: dict[str, int] = {}
    dispatch_by_severity: dict[str, list[float]] = {
        "Critical": [],
        "High": [],
        "Medium": [],
        "Low": [],
    }
    resolve_by_severity: dict[str, list[float]] = {
        "Critical": [],
        "High": [],
        "Medium": [],
        "Low": [],
    }

    for r in rows:
        try:
            dt = datetime.fromisoformat(r["reported_at"])
            bucket = dt.strftime("%b %d %H:00")
        except ValueError:
            bucket = "Unknown"
        trend_buckets[bucket] = trend_buckets.get(bucket, 0) + 1

        d_min = _minutes_between(r["reported_at"], r["dispatched_at"])
        if d_min is not None and r["severity"] in dispatch_by_severity:
            dispatch_by_severity[r["severity"]].append(d_min)

        r_min = _minutes_between(r["reported_at"], r["resolved_at"])
        if r_min is not None and r["severity"] in resolve_by_severity:
            resolve_by_severity[r["severity"]].append(r_min)

    severities = ["Critical", "High", "Medium", "Low"]
    avg_dispatch_series = [
        round(sum(dispatch_by_severity[s]) / len(dispatch_by_severity[s]), 1)
        if dispatch_by_severity[s]
        else 0.0
        for s in severities
    ]
    avg_resolve_series = [
        round(sum(resolve_by_severity[s]) / len(resolve_by_severity[s]), 1)
        if resolve_by_severity[s]
        else 0.0
        for s in severities
    ]

    teams = [
        dict(r)
        for r in db.execute(
            """
            SELECT t.code, t.name, t.status,
                   COUNT(i.id) AS total_handled
            FROM teams t
            LEFT JOIN incidents i ON i.assigned_team_id = t.id
            GROUP BY t.id
            ORDER BY total_handled DESC, t.code ASC
            """
        ).fetchall()
    ]

    return {
        "summary": summary,
        "trends": {
            "labels": list(trend_buckets.keys()),
            "counts": list(trend_buckets.values()),
        },
        "by_type": {
            "labels": list(summary["by_type"].keys()),
            "counts": list(summary["by_type"].values()),
        },
        "by_borough": {
            "labels": list(summary["by_borough"].keys()),
            "counts": list(summary["by_borough"].values()),
        },
        "by_status": {
            "labels": list(summary["by_status"].keys()),
            "counts": list(summary["by_status"].values()),
        },
        "response_times": {
            "labels": severities,
            "avg_dispatch_minutes": avg_dispatch_series,
            "avg_resolve_minutes": avg_resolve_series,
        },
        "team_workload": {
            "labels": [t["code"] for t in teams],
            "counts": [t["total_handled"] for t in teams],
        },
    }
