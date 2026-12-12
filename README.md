# Automated Substitution Platform

An automated, rule-based school substitution and relief management platform built with **FastAPI**, **SQLite**, and **React (Vite)**. Designed for daily school operations across an **11-period bell schedule**, handling planned and unplanned leaves, custom period-range absences, voluntary teacher class requests, CEP (Competitive Exam Program) qualification rules, working Saturdays, real-time notifications, workload analytics, and clean printable duty rosters.

---

## Table of Contents
1. [Core Capabilities](#core-capabilities)
2. [11-Period Bell Schedule & Calendar Rules](#11-period-bell-schedule--calendar-rules)
3. [4-Tier Automated Substitution Engine](#4-tier-automated-substitution-engine)
4. [Tech Stack & Architecture](#tech-stack--architecture)
5. [Project Structure](#project-structure)
6. [Local Setup & Installation](#local-setup--installation)
7. [Seeded Demo Accounts & Dataset](#seeded-demo-accounts--dataset)
8. [API Reference Summary](#api-reference-summary)
9. [QA & Acceptance Verification (`T01`–`T08`)](#qa--acceptance-verification-t01t08)

---

## Core Capabilities

### Administrator Workflows
* **Interactive 11-Period Substitution Board:** Live faculty-by-period matrix (`P1`–`P11`) with sticky faculty column, absence filtering, draft generation, one-click **Confirm & Publish**, and CSV export.
* **Manual Override Controls:** Click any slot to inspect ranked free candidates with full scoring breakdowns. Displays all free on-campus faculty (including over-cap teachers with `[Weekly Cap Reached]` / `[Consecutive Limit]` warnings) and reverts only the overridden slot to `DRAFT` until re-published.
* **Published Slot Locking & Cascade Protection:** Re-running the engine mid-day keeps already `PUBLISHED` slots locked while generating drafts only for newly absent teachers. If an assigned substitute subsequently takes leave, their published duty unlocks back to `DRAFT` and automatically reassigns.
* **Leave Approvals & Unplanned Audit Queue:** Review `PENDING` planned leaves (Approve/Reject with remarks) and monitor instant `UNPLANNED` (`AUTO_ACTIVE`) leaves with audit acknowledgments.
* **Timetable & Calendar Administration:** Manage declared school holidays, configure Working Saturdays (`REGULAR` or `CEP_ONLY`), inspect the collapsible Master Timetable Preview, and import/replace master schedules via CSV file upload or Excel/Sheets TSV smart-paste.
* **Workload & Fairness Analytics:** Track coverage rate, uncovered slots, approved leaves, active class requests, and per-teacher substitution counts split between **Standard Substitutions** and **Class Request Substitutions**, with downloadable CSV reports.
* **Configurable Engine Settings:** Tune tier scoring weights, load penalties, weekly substitution caps (`max_weekly_subs`), and consecutive period limits (`max_consecutive_periods`) directly from the UI.
* **Official 6-Column Print Roster (`@media print`):** Dedicated landscape print layout that forces crisp black-on-white output (even when Dark Mode is active) and hides match scores, publish statuses, and inline badges to produce a clean sign-off sheet:
  `Period` | `Class / Section` | `Absent Teacher` | `Relief / Substitute Teacher` | `Subject` | `Teacher Sign`

### Teacher Workflows
* **Daily & Weekly Interactive Timetable:** View personal classes, breaks, leave overlays, and relief duties in a Monday–Saturday Weekly Grid or Single-Day List (defaulting to mobile-friendly period cards on phones).
* **One-Tap Duty Acknowledgment:** Review published substitution assignments and acknowledge duties in one click, updating the Admin board status to `Acknowledged ✓`.
* **Planned & Unplanned Leave Requests:** Submit **Full Day (`P1–P11`)** or **Custom Period Range (`P_start – P_end`)** leaves. Unplanned leaves take effect immediately (`AUTO_ACTIVE`), supersede any overlapping `PENDING` planned leave for the same date/period range, and trigger automated substitution resolution.
* **Voluntary Class Requests:** Open requests for specific `grade + section` combinations (`subject` is informational) to cover absent classes voluntarily without consuming weekly substitution caps.
* **Real-Time Notifications:** In-app notification bell with unread counter, responsive text wrapping, `Mark all read`, and non-destructive `Clear` hiding.
* **Responsive Light & Dark Mode:** Persistent Light/Dark theme toggle (`#303745` slate grey & `#731818` oxblood red) with a mobile hamburger drawer and pinned bottom navigation bar for phone screens.

---

## 11-Period Bell Schedule & Calendar Rules

| Slot | Time Window | Type / Notes |
| :--- | :--- | :--- |
| **Period 1 (`P1`)** | `08:30 – 09:10` | Standard Instructional |
| **Period 2 (`P2`)** | `09:10 – 09:50` | Standard Instructional |
| **Period 3 (`P3`)** | `09:50 – 10:30` | Standard Instructional |
| *Morning Break* | `10:30 – 10:40` | *10-minute break divider* |
| **Period 4 (`P4`)** | `10:40 – 11:20` | Standard Instructional |
| **Period 5 (`P5`)** | `11:20 – 12:00` | Standard Instructional |
| **Period 6 (`P6`)** | `12:00 – 12:40` | Standard Instructional |
| **Period 7 (`P7`)** | `12:40 – 01:20` | Standard Instructional |
| *Lunch Break* | `01:20 – 01:50` | *30-minute break divider* |
| **Period 8 (`P8`)** | `01:50 – 02:30` | Standard Instructional |
| **Period 9 (`P9`)** | `02:30 – 03:10` | Standard Instructional |
| *Afternoon Break* | `03:10 – 03:20` | *10-minute break divider* |
| **Period 10 (`P10`)** | `03:20 – 04:00` | **CEP Only** (`11-D`, `11-E`, `11-F` — CEP faculty only) |
| **Period 11 (`P11`)** | `04:00 – 04:40` | **CEP Only** (`11-D`, `11-E`, `11-F` — CEP faculty only) |

### Working Saturday Modes
* **Regular Working Saturday (`REGULAR`):** Maps periods `P1–P11` to a configured weekday timetable (`Monday`–`Friday`) for all faculty.
* **Special CEP-Only Working Saturday (`CEP_ONLY`):** Runs `P1–P9` (ending at `03:10 PM`) strictly for CEP-qualified faculty (`is_cep = True`) and CEP sections (`11-D`, `11-E`, `11-F`). Non-CEP faculty are off-campus and excluded from candidate pools.

---

## 4-Tier Automated Substitution Engine

When evaluating an uncovered instructional period `(date, period_number, grade, section)`:

1. **Eligibility Filtering:**
   * Teacher must be active, on-campus (not on approved/unplanned leave for that date & period), and free during `period_number`.
   * If `period_number` is `10` or `11`, section is `11-D/E/F`, or the date is a `CEP_ONLY` Saturday, the teacher must have `is_cep = True`.
   * For standard automated assignments (non-class-request), the teacher must be strictly below `max_weekly_subs` (default `6`) and `max_consecutive_periods` (default `3`).
2. **Tiered Scoring & Priority:**
   * **Tier 1 — Open Class Request (`+150` base):** Matches `OPEN` class requests on `(grade, section)`. Competing requests break ties by earliest `created_at ASC`. Class-request assignments set `is_class_request = True` and are excluded from weekly cap counts.
   * **Tier 2 — Exact Class & Section Match (`+100`):** Teacher already teaches the exact `grade + section` in the master timetable.
   * **Tier 3 — Same Grade Match (`+50`):** Teacher teaches another section in the same `grade`.
   * **Tier 4 — General Free Faculty (`+0`):** Any remaining eligible free teacher.
   * **Load & CEP Adjustments:** Subtracts `20` points per existing standard substitution in that Monday–Saturday week (`-20 * weekly_std_subs`) and adds CEP qualification bonus on CEP slots.
3. **Fallback:** If zero eligible candidates exist, the slot is recorded as `UNCOVERED` for Admin visibility and manual override.

---

## Tech Stack & Architecture

* **Backend:** Python 3.11+, FastAPI, SQLAlchemy ORM, SQLite (`substitutions.db`), Pydantic v2, JWT Bearer Auth (`python-jose`, `bcrypt`)
* **Frontend:** React 18, Vite, Vanilla CSS with Custom Properties (`:root` & `[data-theme="dark"]` + `@media print`)
* **State & Storage:** Server-side SQLite persistence with safe startup schema migrations (`init_db()`), JWT session storage, and user-scoped `localStorage` preferences for theme and hidden notifications.

---

## Project Structure

```text
Automated-Substitution-Platform/
├── backend/
│   ├── main.py              # FastAPI endpoints, RBAC dependencies, startup migrations
│   ├── models.py            # SQLAlchemy models (User, MasterTimetable, LeaveRequest, etc.)
│   ├── schemas.py           # Pydantic request/response validation schemas
│   ├── engine.py            # 4-tier matching, scoring, caps, CEP & Saturday resolution
│   ├── database.py          # SQLite engine & session lifecycle
│   ├── seed.py              # Seeder for 1 Admin, 12 Teachers, 330 slots, holidays & Saturdays
│   └── requirements.txt     # Backend Python dependencies
├── frontend/
│   ├── index.html           # Responsive viewport & app entry
│   ├── package.json         # Frontend scripts & dependencies
│   └── src/
│       ├── App.jsx          # Role-locked navigation, mobile drawer/bottom bar & notifications
│       ├── api.js           # Authenticated fetch client & Pydantic 422 error formatter
│       ├── styles.css       # Light/Dark tokens, responsive grids & 6-column @media print
│       ├── utils/
│       │   └── schedule.js  # Bell timings, break dividers & local Monday-anchored week helpers
│       └── components/
│           ├── LoginPage.jsx
│           ├── SubstitutionBoardPage.jsx
│           ├── DailyTimetablePage.jsx
│           ├── WeeklyTimetableGrid.jsx
│           ├── LeaveRequestPage.jsx
│           ├── LeaveApprovalsPage.jsx
│           ├── ClassRequestsPage.jsx
│           ├── HolidayManagerPage.jsx
│           ├── TimetableUploadPage.jsx
│           ├── AnalyticsPage.jsx
│           └── SettingsPage.jsx
└── README.md
```

---

## Local Setup & Installation

### 1. Clone the Repository
```bash
git clone https://github.com/Adithya-2010/Automated-Substitution-Platform.git
cd Automated-Substitution-Platform
```

### 2. Backend Setup (FastAPI + SQLite)
```bash
cd backend
python -m venv .venv

# Activate virtual environment:
# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
python seed.py
python -m uvicorn main:app --reload --port 8000
```
* Backend API base URL: `http://localhost:8000`
* Interactive Swagger / OpenAPI docs: `http://localhost:8000/docs`

### 3. Frontend Setup (React + Vite)
Open a second terminal:
```bash
cd frontend
npm install
npm run dev
```
* Frontend Web App URL: `http://localhost:5173`

### Resetting the Database
To wipe all test records and restore the clean 12-teacher / 330-slot baseline dataset (stop Uvicorn first):
```powershell
cd backend
Remove-Item -Force substitutions.db, substitutions.db-wal, substitutions.db-shm -ErrorAction SilentlyContinue
python seed.py
```

---

## Seeded Demo Accounts & Dataset

Running `python seed.py` populates **1 Admin**, **12 Teachers** (`6` CEP-qualified + `6` standard), **330 weekly master timetable slots** across Grades `9–11`, **2 declared holidays**, and **2 working Saturdays** (`REGULAR` and `CEP_ONLY`):

| Role | Name | Email | Password | Faculty Type / Subjects |
| :--- | :--- | :--- | :--- | :--- |
| **Admin** | School Administrator | `admin@school.edu` | `admin123` | Full system & board administration |
| **Teacher** | Aarav Sharma | `teacher1@school.edu` | `teacher123` | **CEP** — Mathematics (`11-D/E/F`, `P1–P11`) |
| **Teacher** | Priya Nair | `teacher2@school.edu` | `teacher123` | **CEP** — Physics (`11-D/E/F`, `P1–P11`) |
| **Teacher** | Vikram Rao | `teacher3@school.edu` | `teacher123` | **CEP** — Chemistry (`11-D/E/F`, `P1–P11`) |
| **Teacher** | Ananya Sen | `teacher4@school.edu` | `teacher123` | **CEP** — Biology (`11-D/E/F`, `P1–P11`) |
| **Teacher** | Kabir Patel | `teacher5@school.edu` | `teacher123` | **CEP** — Computer Science (`11-D/E/F`, `P1–P11`) |
| **Teacher** | Sneha Kulkarni | `teacher6@school.edu` | `teacher123` | **CEP** — Mathematics (`11-D/E/F`, `P1–P11`) |
| **Teacher** | Rohan Verma | `teacher7@school.edu` | `teacher123` | Standard — English (`Grades 9–11`, `P1–P9`) |
| **Teacher** | Meera Iyer | `teacher8@school.edu` | `teacher123` | Standard — Mathematics (`Grades 9–11`, `P1–P9`) |
| **Teacher** | Arjun Menon | `teacher9@school.edu` | `teacher123` | Standard — Physics (`Grades 9–11`, `P1–P9`) |
| **Teacher** | Divya Kapoor | `teacher10@school.edu` | `teacher123` | Standard — Chemistry (`Grades 9–11`, `P1–P9`) |
| **Teacher** | Siddharth Joshi | `teacher11@school.edu` | `teacher123` | Standard — Biology (`Grades 9–11`, `P1–P9`) |
| **Teacher** | Neha Desai | `teacher12@school.edu` | `teacher123` | Standard — Economics (`Grades 9–11`, `P1–P9`) |

---

## API Reference Summary

| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/auth/login` | Public | Authenticate user and issue JWT token |
| `GET` | `/api/auth/me` | Authenticated | Fetch current user profile and role |
| `GET` | `/api/timetable/daily` | Authenticated | Get daily schedule with leave/substitution overlays |
| `GET` | `/api/timetable/weekly` | Authenticated | Get Monday–Saturday weekly grid schedule |
| `POST` | `/api/timetable/import` | Admin | Replace master timetable from uploaded CSV |
| `POST` | `/api/timetable/import-paste` | Admin | Replace master timetable from pasted TSV/CSV rows |
| `GET/POST/DELETE` | `/api/holidays` | Admin | Manage declared school holidays |
| `GET/POST/DELETE` | `/api/working-saturdays` | Admin | Configure `REGULAR` and `CEP_ONLY` Saturdays |
| `POST` | `/api/leaves` | Teacher | Submit planned leave (`FULL_DAY` or `PERIOD_RANGE`) |
| `POST` | `/api/leaves/unplanned` | Teacher | Submit instant unplanned leave (`AUTO_ACTIVE`) |
| `POST` | `/api/leaves/{id}/review` | Admin | Approve or reject planned leave requests |
| `GET/POST` | `/api/class-requests` | Teacher / Admin | Submit or inspect voluntary class coverage requests |
| `POST` | `/api/substitutions/generate` | Admin | Run 4-tier engine for target date (preserves published) |
| `GET` | `/api/substitutions/matrix` | Admin | Fetch 11-period faculty matrix for target date |
| `GET` | `/api/substitutions/{id}/candidates` | Admin | Rank free teachers with score breakdown & cap warnings |
| `POST` | `/api/substitutions/{id}/assign` | Admin | Manually override a slot (reverts slot to `DRAFT`) |
| `POST` | `/api/substitutions/publish` | Admin | Publish draft assignments and notify teachers |
| `POST` | `/api/substitutions/{id}/acknowledge` | Teacher | Acknowledge assigned published relief duty |
| `GET/PUT` | `/api/engine-settings` | Admin | Read or update scoring weights and weekly/consecutive caps |
| `GET` | `/api/analytics/summary` | Admin | Fetch KPI metrics and Standard vs. Class Request workload split |

---

## QA & Acceptance Verification (`T01`–`T08`)

* **`T01` Authentication, RBAC & Persistence:** Verified JWT login, invalid credential handling, Admin route protection (`403` on teacher tokens), and SQLite persistence across restarts.
* **`T02` Planned Leave Workflow:** Verified Full Day and Custom Period Range (`P_start – P_end`) approvals/rejections and holiday/weekend validation.
* **`T03` Unplanned Leave Instant Resolution:** Verified immediate `AUTO_ACTIVE` status, automatic superseding of overlapping `PENDING` planned leaves, instant engine execution, and Admin audit logging.
* **`T04` Class Requests, Tie-Breaking & Cap Exclusion:** Verified `(grade, section)` matching with informational subjects, `created_at ASC` tie-breaking, and exclusion from weekly substitution caps.
* **`T05` 4-Tier Engine Scoring, Hard Caps & CEP Rules:** Verified tier weights (`+150 / +100 / +50 / +0`), load penalties (`-20`), weekly/consecutive caps, CEP restriction on `P10–P11` / `11-D/E/F` / `CEP_ONLY` Saturdays, and live weight updates.
* **`T06` Manual Overrides & Post-Publish Reversion:** Verified full free-teacher candidate listing with cap warnings and single-slot reversion to `DRAFT` upon overriding a published assignment.
* **`T07` Published Slot Locking & Substitute-Goes-Absent Cascade:** Verified mid-day re-runs preserve existing `PUBLISHED` slots while unlocking and reassigning slots if an assigned substitute takes leave.
* **`T08` Teacher Acknowledgment, Analytics Split & Print Roster:** Verified one-tap teacher duty acknowledgment (`Acknowledged ✓`), Standard vs. Class Request analytics and CSV export, mobile responsiveness, Dark Mode, and clean 6-column print output.