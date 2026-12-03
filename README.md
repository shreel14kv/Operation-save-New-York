# Operation: Save New York (OSNY)

**Emergency Response, Locality Alerting & Community Volunteer Coordination Platform**

Developed by **Team CyberNova** — Shreel Narayan Kashyap (20264087), Madiha Irshad (20264054), Somya Singh (20264093), Ritik Pandey (20264076).

> **Transparency & Safety Notice:** Operation: Save New York is an independent emergency coordination software platform and is not affiliated with municipal 911/311 agencies. Seeded demonstration scenarios are explicitly tagged **DEMO DATA** in the UI and database (`is_demo = 1`) to distinguish them from live user-submitted reports (`is_demo = 0`).

---

## Core Capabilities

1. **Multi-Role Authentication & Dashboards (RBAC)**
   - **Citizen Portal (`/citizen/dashboard`):** Saved NYC locality monitoring, local incident advisories, alert channel status, and preparedness reference.
   - **Emergency Reporter Portal (`/reporter/dashboard`, `/reporter/report`):** Structured emergency reporting with interactive Leaflet coordinate picker, validation, and lifecycle tracking.
   - **Volunteer Hub (`/volunteer/dashboard`):** Optional reporter-to-volunteer onboarding directly inside the emergency report form (or standalone application), task instructions, live availability toggles, and service history.
   - **Coordinator Operations Center (`/coordinator/board`):** High-density emergency control dashboard featuring KPI matrix, embedded affected-localities map, recent activity audit stream, notification dispatch status, search/multi-filters, Smart Priority Score ranking, Free/Busy squad dispatch, incident verification, and volunteer management.
   - **Field Responder Console (`/responder/dashboard`):** Strictly scoped to emergencies assigned to the responder's own squad (`Dispatched` → `In Progress` → `Resolved`), automatically releasing squads back to `Free` upon resolution.
   - **Administrator Governance Console (`/admin/dashboard`):** User account activation/deactivation, role & squad governance, and real-time SMTP/SMS gateway status visibility.

2. **Smart Priority Scoring Engine**
   - Ranks unresolved incidents dynamically using:
     - **Severity weight** (`Critical`: 100, `High`: 70, `Medium`: 40, `Low`: 15)
     - **People affected** (`min(people_affected * 2, 60)`)
     - **Elapsed waiting time** (`min(wait_minutes * 0.5, 50)`)

3. **Location-Based Multi-Channel Emergency Alert System**
   - Automatically matches all active registered users whose saved NYC locality matches an approved incident's affected locality.
   - **Website Notifications:** Instant navbar notification bell with live unread badge, severity priority borders, full alert detail view, and history.
   - **Email & SMS Notifications:** Dispatched asynchronously via an SQLite-backed background queue (`NotificationQueueManager`) in configurable batches (`NOTIFICATION_BATCH_SIZE`) so bulk alerting never blocks HTTP requests.
   - **Honest Gateway Behavior:** Uses real `smtplib` (Email) and Twilio REST API / HTTP SMS Webhook (SMS) when configured via environment variables. When no external provider is configured, deliveries are **never simulated** — they accurately log `failed` status with clear diagnostics and can be retried once configured.
   - **Consent, Preferences & Deduplication:** Enforces DB-level duplicate prevention (`UNIQUE(incident_id, user_id, channel)` and partial web-alert index), explicit SMS consent confirmation, severity thresholds, and critical life-safety alert rules.

4. **Optional Reporter-to-Volunteer Workflow & Privacy Protection**
   - Reporting an emergency never requires volunteering; selecting *"Yes, I am available to volunteer"* reveals the volunteer intake fields and links a `VOL-2026-XXX` application to the report.
   - Supports statuses `Application Received` → `Pending Verification` → `Approved` → `Assigned` → `Completed` (or `Rejected`).
   - Volunteer mobile numbers and personal details are protected and restricted strictly to authorized coordinators/administrators.

5. **Interactive NYC Map (Leaflet + OpenStreetMap) & Analytics (Chart.js)**
   - Category-distinct markers color-coded by severity on public (`/`) and authenticated (`/map`, `/coordinator/board`) maps with skeleton loading states and offline tile fallback.
   - Real SQLite-backed Chart.js visualizations (`/analytics`) for incident trends, category breakdowns, borough counts, lifecycle counts, and average dispatch/resolution times.

6. **ResQ AI — Intelligent Emergency Assistance Assistant**
   - Floating emergency-assistance chatbot accessible across the platform with suggested questions, emergency category selector, **English & Hindi** support, configurable regional emergency numbers (`911` NYC / `112` India), copy/clear controls, and feedback / unsafe-response reporting.
   - Provider-agnostic server-side integration (`GEMINI_API_KEY`, `OPENAI_API_KEY`, or `RESQ_AI_CUSTOM_URL`) with strict safety system instructions, sliding-window rate limiting, consent-based history saving, and honest unavailability messages when no AI API key is configured.

7. **Documentary Emergency Imagery**
   - Verified Public Domain & Creative Commons emergency photography stored locally under `osny/static/img/photos/` (see `ATTRIBUTION.md`) with lazy loading, descriptive alt text, and SVG fallbacks.

---

## Tech Stack & Project Structure

- **Backend:** Python 3, Flask, Werkzeug password hashing, session-based auth + CSRF protection
- **Database:** SQLite (`instance/osny.db`, WAL mode, foreign keys enforced)
- **Frontend:** Jinja2 templates, HTML5, CSS3 (`IBM Plex Sans` / `IBM Plex Mono` emergency operations design system), Bootstrap 5, Leaflet.js + OpenStreetMap, Chart.js
- **Tests:** Python `unittest` integration & unit suite (`tests/`)

```text
Operation-Save-New-York/
├── app.py
├── config.py
├── requirements.txt
├── .env.example
├── .gitignore
├── README.md
├── osny/
│   ├── __init__.py
│   ├── db.py
│   ├── routes/         # main, auth, citizen, reporter, coordinator, responder, volunteer, admin, notifications, analytics, api, resq_ai
│   ├── services/       # priority, analytics, volunteer_service, notification_service, notification_queue, resq_ai, notifiers/
│   ├── utils/          # auth_guards, constants
│   ├── static/         # css/style.css, js/(main|map|charts|notifications|resq_ai).js, img/(emblem.svg|photos/|fallbacks/)
│   └── templates/      # Role dashboards, operational forms, notifications, map, analytics, emails
└── tests/              # test_auth_rbac.py, test_workflow.py, test_priority_analytics.py, test_notifications.py, test_volunteers.py, test_pages_csrf.py, test_resq_ai_and_media.py
```

---

## Installation & Running Locally

### 1. Clone the repository & create a virtual environment

**Windows (PowerShell):**
```powershell
git clone <your-repo-url>
cd Operation-Save-New-York
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**macOS / Linux:**
```bash
git clone <your-repo-url>
cd Operation-Save-New-York
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Optional: Configure Email (SMTP), SMS (Twilio / Webhook) & ResQ AI
Copy `.env.example` or export environment variables in your shell if you want live outbound email/SMS delivery or live AI chat responses:
- **Email / SMS:** Without SMTP or Twilio/Webhook keys, website alerts still deliver immediately and external deliveries honestly log `failed` in `/coordinator/notifications`.
- **ResQ AI:** Set `GEMINI_API_KEY` or `OPENAI_API_KEY` (and optional `RESQ_AI_MODEL` / `RESQ_AI_REGION=NYC` or `IN`) in your environment. API keys remain strictly server-side; if unset, ResQ AI notifies users safely without faking AI responses.

### 3. Run the Application
```powershell
python app.py
```
Open `http://127.0.0.1:5000` in your browser. The SQLite database (`instance/osny.db`) initializes and seeds automatically on first launch.

---

## Demonstration Accounts

All seeded demo accounts use the password **`SaveNY2026!`** (and can be one-click filled on `/auth/login`):

| Role | Username | Name | Locality |
| :--- | :--- | :--- | :--- |
| **Coordinator** | `coordinator` | Reed Richards | Midtown Manhattan |
| **Administrator** | `admin` | Dr. Victor Alvarez | Midtown Manhattan |
| **Citizen** | `citizen` | Sarah Jenkins | Midtown Manhattan |
| **Reporter** | `reporter` | Peter Parker | Midtown Manhattan |
| **Volunteer** | `volunteer` | David Chen | Midtown Manhattan |
| **Responder** | `responder` | Johnny Storm (`FF-TORCH`) | Lower Manhattan |

---

## Running Automated Tests

```powershell
python -m unittest discover -s tests -v
```
