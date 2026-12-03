"""SQLite database initialization, connection handling, and clearly marked demo seed data."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from flask import Flask, current_app, g
from werkzeug.security import generate_password_hash


def utc_now_iso() -> str:
    """Return current UTC timestamp formatted consistently as ISO-8601."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _offset_iso(minutes_ago: int) -> str:
    dt = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    return dt.replace(microsecond=0).isoformat()


def create_connection(db_path: str) -> sqlite3.Connection:
    """Open a SQLite connection with row dictionary access and foreign keys."""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, detect_types=sqlite3.PARSE_DECLTYPES, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def get_db() -> sqlite3.Connection:
    """Return per-request SQLite connection stored on Flask global context."""
    if "db" not in g:
        g.db = create_connection(current_app.config["DATABASE_PATH"])
    return g.db


def close_db(_error: Any = None) -> None:
    """Close per-request database connection."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS teams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    code TEXT NOT NULL UNIQUE,
    specialty TEXT NOT NULL,
    base_borough TEXT NOT NULL,
    base_locality TEXT NOT NULL,
    base_lat REAL NOT NULL,
    base_lng REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'Free' CHECK (status IN ('Free', 'Busy')),
    leader_name TEXT NOT NULL,
    contact_channel TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    username TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL UNIQUE,
    mobile_number TEXT,
    borough TEXT NOT NULL DEFAULT 'Manhattan',
    locality TEXT NOT NULL DEFAULT 'Midtown Manhattan',
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (
        role IN ('citizen', 'reporter', 'volunteer', 'coordinator', 'responder', 'admin')
    ),
    team_id INTEGER REFERENCES teams(id) ON DELETE SET NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notification_preferences (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    in_app_enabled INTEGER NOT NULL DEFAULT 1,
    email_enabled INTEGER NOT NULL DEFAULT 1,
    sms_enabled INTEGER NOT NULL DEFAULT 1,
    sms_consent_confirmed INTEGER NOT NULL DEFAULT 1,
    sms_consent_at TEXT,
    critical_override_ack INTEGER NOT NULL DEFAULT 1,
    min_severity TEXT NOT NULL DEFAULT 'Low' CHECK (min_severity IN ('Low', 'Medium', 'High', 'Critical')),
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tracking_code TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    incident_type TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('Critical', 'High', 'Medium', 'Low')),
    people_affected INTEGER NOT NULL DEFAULT 1 CHECK (people_affected >= 0),
    borough TEXT NOT NULL,
    locality TEXT NOT NULL,
    address TEXT NOT NULL,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    description TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Reported' CHECK (status IN ('Reported', 'Dispatched', 'In Progress', 'Resolved')),
    verification_status TEXT NOT NULL DEFAULT 'Approved' CHECK (verification_status IN ('Pending', 'Approved', 'Rejected')),
    is_demo INTEGER NOT NULL DEFAULT 0,
    verified_by_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    verified_at TEXT,
    alert_dispatched_at TEXT,
    reporter_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    assigned_team_id INTEGER REFERENCES teams(id) ON DELETE SET NULL,
    assigned_by_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    incident_time TEXT NOT NULL,
    reported_at TEXT NOT NULL,
    dispatched_at TEXT,
    in_progress_at TEXT,
    resolved_at TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS incident_updates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id INTEGER NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    previous_status TEXT,
    new_status TEXT NOT NULL,
    note TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    incident_id INTEGER REFERENCES incidents(id) ON DELETE CASCADE,
    notification_type TEXT NOT NULL DEFAULT 'emergency_alert',
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    locality TEXT,
    severity TEXT,
    is_read INTEGER NOT NULL DEFAULT 0,
    read_at TEXT,
    created_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_web_incident_alert
    ON notifications(incident_id, user_id, notification_type)
    WHERE incident_id IS NOT NULL AND notification_type = 'emergency_alert';

CREATE TABLE IF NOT EXISTS notification_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id INTEGER NOT NULL UNIQUE REFERENCES incidents(id) ON DELETE CASCADE,
    locality TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'processing', 'completed', 'completed_with_errors')),
    total_recipients INTEGER NOT NULL DEFAULT 0,
    processed_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS notification_deliveries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL REFERENCES notification_jobs(id) ON DELETE CASCADE,
    incident_id INTEGER NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    channel TEXT NOT NULL CHECK (channel IN ('email', 'sms')),
    recipient_address TEXT,
    subject TEXT,
    body_preview TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'sent', 'failed', 'skipped')),
    attempt_count INTEGER NOT NULL DEFAULT 0,
    provider_name TEXT,
    provider_message_id TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    sent_at TEXT,
    updated_at TEXT NOT NULL,
    UNIQUE(incident_id, user_id, channel)
);

CREATE TABLE IF NOT EXISTS volunteer_applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_code TEXT NOT NULL UNIQUE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    incident_id INTEGER REFERENCES incidents(id) ON DELETE CASCADE,
    full_name TEXT NOT NULL,
    mobile_number TEXT NOT NULL,
    borough TEXT NOT NULL,
    locality TEXT NOT NULL,
    available_time TEXT NOT NULL,
    availability_status TEXT NOT NULL DEFAULT 'Available Now',
    skills TEXT NOT NULL,
    assistance_type TEXT NOT NULL,
    preferred_role TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Application Received' CHECK (
        status IN (
            'Application Received',
            'Pending Verification',
            'Approved',
            'Assigned',
            'Completed',
            'Rejected'
        )
    ),
    reviewed_by_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    review_notes TEXT,
    reviewed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_volunteer_user_incident
    ON volunteer_applications(user_id, incident_id)
    WHERE incident_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS volunteer_assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id INTEGER NOT NULL REFERENCES volunteer_applications(id) ON DELETE CASCADE,
    volunteer_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    incident_id INTEGER NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    assigned_by_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    task_title TEXT NOT NULL,
    task_instructions TEXT NOT NULL,
    task_location TEXT NOT NULL,
    locality TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Assigned' CHECK (status IN ('Assigned', 'In Progress', 'Completed', 'Cancelled')),
    completion_notes TEXT,
    assigned_at TEXT NOT NULL,
    completed_at TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS resq_conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_key TEXT NOT NULL UNIQUE,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    consent_saved INTEGER NOT NULL DEFAULT 0,
    language TEXT NOT NULL DEFAULT 'en' CHECK (language IN ('en', 'hi')),
    region TEXT NOT NULL DEFAULT 'NYC',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS resq_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL REFERENCES resq_conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    category TEXT,
    content TEXT NOT NULL,
    provider_used TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS resq_feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    message_id INTEGER NOT NULL REFERENCES resq_messages(id) ON DELETE CASCADE,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    rating TEXT NOT NULL CHECK (rating IN ('helpful', 'not_helpful', 'unsafe_report')),
    reason TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_users_locality ON users(LOWER(locality));
CREATE INDEX IF NOT EXISTS idx_incidents_status_severity ON incidents(status, severity);
CREATE INDEX IF NOT EXISTS idx_incidents_locality ON incidents(LOWER(locality));
CREATE INDEX IF NOT EXISTS idx_notifications_user_unread ON notifications(user_id, is_read, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_deliveries_job_status ON notification_deliveries(job_id, status);
CREATE INDEX IF NOT EXISTS idx_volunteer_apps_user ON volunteer_applications(user_id, status);
CREATE INDEX IF NOT EXISTS idx_resq_messages_conv ON resq_messages(conversation_id, id ASC);
"""


def init_db(app: Flask, seed: bool = True) -> None:
    """Create tables and optionally populate demo data on an empty database."""
    conn = create_connection(app.config["DATABASE_PATH"])
    try:
        conn.executescript(SCHEMA_SQL)
        conn.commit()
        if seed:
            seed_initial_data(conn)
    finally:
        conn.close()


def seed_initial_data(conn: sqlite3.Connection) -> None:
    """Insert initial independent + Fantastic Four response units, demo users, and clearly marked demo scenarios."""
    existing_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if existing_users > 0:
        return

    now = utc_now_iso()

    teams_seed = [
        (
            "Baxter Command Tactical",
            "FF-ALPHA",
            "Command, Containment & Tech Rescue",
            "Manhattan",
            "Midtown Manhattan",
            40.7549,
            -73.9840,
            "Free",
            "Reed Richards",
            "OSNY-TAC-4A",
            now,
        ),
        (
            "Torch Aerial Rapid Response",
            "FF-TORCH",
            "High-Rise Fire & Aerial Evacuation",
            "Manhattan",
            "Lower Manhattan",
            40.7075,
            -74.0113,
            "Busy",
            "Johnny Storm",
            "OSNY-TAC-4F",
            now,
        ),
        (
            "Thing Heavy Rescue & Collapse",
            "FF-THING",
            "Structural Collapse & Debris Extraction",
            "Brooklyn",
            "Downtown Brooklyn",
            40.6960,
            -73.9845,
            "Busy",
            "Ben Grimm",
            "OSNY-TAC-4G",
            now,
        ),
        (
            "Invisible Shield Hazmat & Medical",
            "FF-SHIELD",
            "Containment & Hazmat Stabilization",
            "Manhattan",
            "Upper East Side",
            40.7736,
            -73.9566,
            "Free",
            "Sue Storm",
            "OSNY-TAC-4S",
            now,
        ),
        (
            "Bronx Community Fire & Rescue Unit",
            "OSNY-BX1",
            "Urban Fire Suppression & Ladder Support",
            "Bronx",
            "South Bronx",
            40.8164,
            -73.9175,
            "Free",
            "Capt. Elena Morales",
            "OSNY-BX-02",
            now,
        ),
        (
            "Queens Corridor & Transit Response",
            "OSNY-QN1",
            "Perimeter Safety & Utility Support",
            "Queens",
            "Astoria",
            40.7644,
            -73.9235,
            "Free",
            "Marcus Vance",
            "OSNY-QN-07",
            now,
        ),
    ]
    conn.executemany(
        """
        INSERT INTO teams (
            name, code, specialty, base_borough, base_locality,
            base_lat, base_lng, status, leader_name, contact_channel, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        teams_seed,
    )

    team_ids = {
        row["code"]: row["id"]
        for row in conn.execute("SELECT id, code FROM teams").fetchall()
    }

    demo_pw = generate_password_hash("SaveNY2026!")

    users_seed = [
        (
            "Dr. Victor Alvarez",
            "admin",
            "admin@osny.nyc",
            "+12125550190",
            "Manhattan",
            "Midtown Manhattan",
            demo_pw,
            "admin",
            None,
            now,
        ),
        (
            "Reed Richards",
            "coordinator",
            "coordinator@osny.nyc",
            "+12125550100",
            "Manhattan",
            "Midtown Manhattan",
            demo_pw,
            "coordinator",
            team_ids["FF-ALPHA"],
            now,
        ),
        (
            "Sarah Jenkins",
            "citizen",
            "citizen@osny.nyc",
            "+12125550111",
            "Manhattan",
            "Midtown Manhattan",
            demo_pw,
            "citizen",
            None,
            now,
        ),
        (
            "Peter Parker",
            "reporter",
            "reporter@osny.nyc",
            "+12125550114",
            "Manhattan",
            "Midtown Manhattan",
            demo_pw,
            "reporter",
            None,
            now,
        ),
        (
            "David Chen",
            "volunteer",
            "volunteer@osny.nyc",
            "+12125550135",
            "Manhattan",
            "Midtown Manhattan",
            demo_pw,
            "volunteer",
            None,
            now,
        ),
        (
            "Maya Lin",
            "maya_reporter",
            "maya@osny.nyc",
            "+17185550128",
            "Brooklyn",
            "Downtown Brooklyn",
            demo_pw,
            "reporter",
            None,
            now,
        ),
        (
            "Carlos Rivera",
            "carlos_reporter",
            "carlos@osny.nyc",
            "+17185550142",
            "Bronx",
            "South Bronx",
            demo_pw,
            "reporter",
            None,
            now,
        ),
        (
            "Johnny Storm",
            "responder",
            "torch@osny.nyc",
            "+12125550104",
            "Manhattan",
            "Lower Manhattan",
            demo_pw,
            "responder",
            team_ids["FF-TORCH"],
            now,
        ),
        (
            "Ben Grimm",
            "ben_responder",
            "thing@osny.nyc",
            "+17185550105",
            "Brooklyn",
            "Downtown Brooklyn",
            demo_pw,
            "responder",
            team_ids["FF-THING"],
            now,
        ),
        (
            "Sue Storm",
            "sue_responder",
            "shield@osny.nyc",
            "+12125550106",
            "Manhattan",
            "Upper East Side",
            demo_pw,
            "responder",
            team_ids["FF-SHIELD"],
            now,
        ),
    ]
    conn.executemany(
        """
        INSERT INTO users (
            full_name, username, email, mobile_number, borough, locality,
            password_hash, role, team_id, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        users_seed,
    )

    user_ids = {
        row["username"]: row["id"]
        for row in conn.execute("SELECT id, username FROM users").fetchall()
    }

    for uid in user_ids.values():
        conn.execute(
            """
            INSERT INTO notification_preferences (
                user_id, in_app_enabled, email_enabled, sms_enabled,
                sms_consent_confirmed, sms_consent_at, critical_override_ack,
                min_severity, updated_at
            ) VALUES (?, 1, 1, 1, 1, ?, 1, 'Low', ?)
            """,
            (uid, now, now),
        )

    incidents_seed = [
        (
            "OSNY-2026-001",
            "Substation Transformer Fire at 42nd St",
            "Fire",
            "Critical",
            45,
            "Manhattan",
            "Midtown Manhattan",
            "350 W 42nd St, Midtown Manhattan, NY",
            40.7577,
            -73.9922,
            "Electrical substation transformer failure causing heavy smoke across two commercial levels near transit access.",
            "Reported",
            "Approved",
            1,
            user_ids["coordinator"],
            _offset_iso(35),
            _offset_iso(35),
            user_ids["reporter"],
            None,
            None,
            _offset_iso(38),
            _offset_iso(35),
            None,
            None,
            None,
            _offset_iso(35),
        ),
        (
            "OSNY-2026-002",
            "Partial Scaffolding & Facade Collapse",
            "Structural Collapse",
            "Critical",
            28,
            "Brooklyn",
            "Downtown Brooklyn",
            "210 Willoughby St, Downtown Brooklyn, NY",
            40.6924,
            -73.9822,
            "Exterior steel scaffolding collapsed across pedestrian sidewalk during facade repair.",
            "Dispatched",
            "Approved",
            1,
            user_ids["coordinator"],
            _offset_iso(50),
            _offset_iso(50),
            user_ids["maya_reporter"],
            team_ids["FF-THING"],
            user_ids["coordinator"],
            _offset_iso(55),
            _offset_iso(50),
            _offset_iso(44),
            None,
            None,
            _offset_iso(44),
        ),
        (
            "OSNY-2026-003",
            "Battery Pier Warehouse Thermal Fire",
            "Fire",
            "High",
            18,
            "Manhattan",
            "Lower Manhattan",
            "48 South St, Lower Manhattan, NY",
            40.7034,
            -74.0078,
            "Lithium storage unit fire at pier annex; containment perimeter established.",
            "In Progress",
            "Approved",
            1,
            user_ids["coordinator"],
            _offset_iso(90),
            _offset_iso(90),
            user_ids["reporter"],
            team_ids["FF-TORCH"],
            user_ids["coordinator"],
            _offset_iso(95),
            _offset_iso(90),
            _offset_iso(84),
            _offset_iso(76),
            None,
            _offset_iso(76),
        ),
        (
            "OSNY-2026-004",
            "Main Gas Line Rupture Near Astoria Blvd",
            "Gas Leak / Hazmat",
            "High",
            32,
            "Queens",
            "Astoria",
            "31-10 Astoria Blvd, Astoria, NY",
            40.7703,
            -73.9178,
            "Excavation crew struck an underground distribution line; odor detected across four blocks.",
            "Reported",
            "Approved",
            1,
            user_ids["coordinator"],
            _offset_iso(22),
            _offset_iso(22),
            user_ids["maya_reporter"],
            None,
            None,
            _offset_iso(25),
            _offset_iso(22),
            None,
            None,
            None,
            _offset_iso(22),
        ),
        (
            "OSNY-2026-005",
            "Water Main Break & Basement Power Loss",
            "Flood / Power Outage",
            "Medium",
            15,
            "Bronx",
            "South Bronx",
            "425 E 149th St, South Bronx, NY",
            40.8158,
            -73.9163,
            "Water main rupture causing street-level flooding and electrical room shutdown.",
            "Reported",
            "Approved",
            1,
            user_ids["coordinator"],
            _offset_iso(42),
            _offset_iso(42),
            user_ids["carlos_reporter"],
            None,
            None,
            _offset_iso(45),
            _offset_iso(42),
            None,
            None,
            None,
            _offset_iso(42),
        ),
        (
            "OSNY-2026-006",
            "Chemical Vapor Spill Contained",
            "Gas Leak / Hazmat",
            "High",
            12,
            "Manhattan",
            "Upper East Side",
            "1240 Lexington Ave, Upper East Side, NY",
            40.7781,
            -73.9562,
            "Commercial solvent container leak secured and air quality verified clear.",
            "Resolved",
            "Approved",
            1,
            user_ids["coordinator"],
            _offset_iso(240),
            _offset_iso(240),
            user_ids["reporter"],
            team_ids["FF-SHIELD"],
            user_ids["coordinator"],
            _offset_iso(250),
            _offset_iso(240),
            _offset_iso(233),
            _offset_iso(225),
            _offset_iso(185),
            _offset_iso(185),
        ),
        (
            "OSNY-2026-007",
            "Terminal Commuter Medical Assistance",
            "Medical / Mass Casualty",
            "Low",
            6,
            "Staten Island",
            "St. George",
            "1 Bay St, St. George, Staten Island, NY",
            40.6433,
            -74.0732,
            "Commuter heat exhaustion and minor injuries treated during rush hour triage.",
            "Resolved",
            "Approved",
            1,
            user_ids["coordinator"],
            _offset_iso(360),
            _offset_iso(360),
            user_ids["maya_reporter"],
            team_ids["FF-ALPHA"],
            user_ids["coordinator"],
            _offset_iso(370),
            _offset_iso(360),
            _offset_iso(352),
            _offset_iso(344),
            _offset_iso(310),
            _offset_iso(310),
        ),
        (
            "OSNY-2026-008",
            "Unverified Smoke Plume Report Near Chelsea Pier",
            "Fire",
            "Medium",
            9,
            "Manhattan",
            "Chelsea",
            "Pier 61, Chelsea, NY",
            40.7478,
            -74.0085,
            "Citizen witness reported dark smoke rising near loading bay; awaiting coordinator verification before public locality broadcast.",
            "Reported",
            "Pending",
            1,
            None,
            None,
            None,
            user_ids["reporter"],
            None,
            None,
            _offset_iso(12),
            _offset_iso(10),
            None,
            None,
            None,
            _offset_iso(10),
        ),
    ]

    conn.executemany(
        """
        INSERT INTO incidents (
            tracking_code, title, incident_type, severity, people_affected,
            borough, locality, address, latitude, longitude, description,
            status, verification_status, is_demo, verified_by_id, verified_at, alert_dispatched_at,
            reporter_id, assigned_team_id, assigned_by_id,
            incident_time, reported_at, dispatched_at, in_progress_at, resolved_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        incidents_seed,
    )

    incident_ids = {
        row["tracking_code"]: row["id"]
        for row in conn.execute("SELECT id, tracking_code FROM incidents").fetchall()
    }

    updates_seed = [
        (
            incident_ids["OSNY-2026-001"],
            user_ids["reporter"],
            None,
            "Reported",
            "Demonstration incident logged and verified. Midtown Manhattan locality alerts issued.",
            _offset_iso(35),
        ),
        (
            incident_ids["OSNY-2026-002"],
            user_ids["maya_reporter"],
            None,
            "Reported",
            "Structural collapse reported in Downtown Brooklyn.",
            _offset_iso(50),
        ),
        (
            incident_ids["OSNY-2026-002"],
            user_ids["coordinator"],
            "Reported",
            "Dispatched",
            "Assigned Thing Heavy Rescue & Collapse (FF-THING) for structural extraction.",
            _offset_iso(44),
        ),
        (
            incident_ids["OSNY-2026-003"],
            user_ids["reporter"],
            None,
            "Reported",
            "High-intensity pier warehouse fire reported.",
            _offset_iso(90),
        ),
        (
            incident_ids["OSNY-2026-003"],
            user_ids["coordinator"],
            "Reported",
            "Dispatched",
            "Dispatched Torch Aerial Rapid Response (FF-TORCH).",
            _offset_iso(84),
        ),
        (
            incident_ids["OSNY-2026-003"],
            user_ids["responder"],
            "Dispatched",
            "In Progress",
            "Torch unit on scene; establishing thermal containment perimeter.",
            _offset_iso(76),
        ),
        (
            incident_ids["OSNY-2026-006"],
            user_ids["sue_responder"],
            "In Progress",
            "Resolved",
            "Chemical spill neutralized and air quality cleared.",
            _offset_iso(185),
        ),
        (
            incident_ids["OSNY-2026-008"],
            user_ids["reporter"],
            None,
            "Reported",
            "Queued for coordinator verification prior to locality alert broadcast.",
            _offset_iso(10),
        ),
    ]
    conn.executemany(
        """
        INSERT INTO incident_updates (
            incident_id, user_id, previous_status, new_status, note, created_at
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        updates_seed,
    )

    for target_user in ("reporter", "citizen", "volunteer", "coordinator"):
        conn.execute(
            """
            INSERT INTO notifications (
                user_id, incident_id, notification_type, title, message,
                locality, severity, is_read, created_at
            ) VALUES (?, ?, 'emergency_alert', ?, ?, ?, ?, 0, ?)
            """,
            (
                user_ids[target_user],
                incident_ids["OSNY-2026-001"],
                "CRITICAL Fire Alert: Midtown Manhattan",
                "[DEMO] Substation Transformer Fire at 42nd St (350 W 42nd St). Stay clear of smoke plume and monitor verified updates.",
                "Midtown Manhattan",
                "Critical",
                _offset_iso(35),
            ),
        )

    # Seed volunteer applications: 1 pending verification (Maya), 1 approved (David)
    conn.execute(
        """
        INSERT INTO volunteer_applications (
            application_code, user_id, incident_id, full_name, mobile_number,
            borough, locality, available_time, availability_status, skills,
            assistance_type, preferred_role, status, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "VOL-2026-001",
            user_ids["maya_reporter"],
            incident_ids["OSNY-2026-002"],
            "Maya Lin",
            "+17185550128",
            "Brooklyn",
            "Downtown Brooklyn",
            "Immediate / Next 4 Hours",
            "Available Now",
            "First Aid / CPR, Evacuation & Crowd Support",
            "Pedestrian rerouting and basic first aid support outside safety perimeter",
            "Evacuation Guide",
            "Pending Verification",
            _offset_iso(48),
            _offset_iso(48),
        ),
    )
    conn.execute(
        """
        INSERT INTO volunteer_applications (
            application_code, user_id, incident_id, full_name, mobile_number,
            borough, locality, available_time, availability_status, skills,
            assistance_type, preferred_role, status, reviewed_by_id, review_notes, reviewed_at,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "VOL-2026-002",
            user_ids["volunteer"],
            incident_ids["OSNY-2026-001"],
            "David Chen",
            "+12125550135",
            "Manhattan",
            "Midtown Manhattan",
            "Available All Day",
            "Available Now",
            "Supply & Shelter Logistics, Multilingual Translation",
            "Water/medical kit distribution and shelter check-in coordination",
            "Supply & Shelter Coordinator",
            "Approved",
            user_ids["coordinator"],
            "Verified background and available for Midtown staging.",
            _offset_iso(30),
            _offset_iso(32),
            _offset_iso(30),
        ),
    )

    conn.commit()
