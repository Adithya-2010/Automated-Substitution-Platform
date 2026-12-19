from contextlib import asynccontextmanager
import csv
from datetime import date as dt_date, datetime, timedelta, timezone
from email.message import EmailMessage
import io
import os
from pathlib import Path
import smtplib
import sqlite3
import threading
from typing import Generator, Literal

from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict

from auth import (
    create_access_token,
    hash_password,
    make_auth_dependencies,
    verify_password,
)

# Load backend/.env at module startup
ENV_PATH = Path(__file__).resolve().parent / ".env"
try:
    from dotenv import load_dotenv

    load_dotenv(ENV_PATH)
except ImportError:
    if ENV_PATH.exists():
        for _raw_line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            _line = _raw_line.strip()
            if not _line or _line.startswith("#") or "=" not in _line:
                continue
            _key, _value = _line.split("=", 1)
            _key = _key.strip()
            _value = _value.strip().strip('"').strip("'")
            if _key:
                os.environ.setdefault(_key, _value)

EMAIL_ENABLED = os.environ.get("EMAIL_ENABLED", "false").strip().lower() == "true"
EMAIL_OVERRIDE_TO = os.environ.get("EMAIL_OVERRIDE_TO", "").strip()
SMTP_HOST = os.environ.get("SMTP_HOST", "smtp.gmail.com").strip()
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587").strip() or "587")
SMTP_USER = os.environ.get("SMTP_USER", "").strip()
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "").strip()
SMTP_FROM = os.environ.get("SMTP_FROM", SMTP_USER).strip()

# Resolve SQLite database path relative to this file (backend/substitutions.db)
DB_PATH = Path(__file__).resolve().parent / "substitutions.db"

PERIOD_SCHEDULE = [
    {"period_number": 1, "label": "P1", "time": "08:30 - 09:10", "is_cep": False},
    {"period_number": 2, "label": "P2", "time": "09:10 - 09:50", "is_cep": False},
    {"period_number": 3, "label": "P3", "time": "09:50 - 10:30", "is_cep": False},
    {"period_number": 4, "label": "P4", "time": "10:40 - 11:20", "is_cep": False},
    {"period_number": 5, "label": "P5", "time": "11:20 - 12:00", "is_cep": False},
    {"period_number": 6, "label": "P6", "time": "12:00 - 12:40", "is_cep": False},
    {"period_number": 7, "label": "P7", "time": "12:40 - 01:20", "is_cep": False},
    {"period_number": 8, "label": "P8", "time": "01:50 - 02:30", "is_cep": False},
    {"period_number": 9, "label": "P9", "time": "02:30 - 03:10", "is_cep": False},
    {"period_number": 10, "label": "P10", "time": "03:20 - 04:00", "is_cep": True},
    {"period_number": 11, "label": "P11", "time": "04:00 - 04:40", "is_cep": True},
]

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('TEACHER', 'ADMIN')),
    is_cep_qualified INTEGER NOT NULL DEFAULT 0,
    is_super_admin INTEGER NOT NULL DEFAULT 0,
    department TEXT
);

CREATE TABLE IF NOT EXISTS holidays (
    holiday_date TEXT PRIMARY KEY,
    label TEXT
);

CREATE TABLE IF NOT EXISTS working_saturdays (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sat_date TEXT UNIQUE NOT NULL,
    day_of_week INTEGER NOT NULL CHECK (day_of_week BETWEEN 1 AND 5),
    mode TEXT NOT NULL DEFAULT 'REGULAR' CHECK (mode IN ('REGULAR', 'CEP_ONLY')),
    note TEXT
);

CREATE TABLE IF NOT EXISTS master_timetable_slots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    teacher_id INTEGER NOT NULL,
    day_of_week INTEGER NOT NULL CHECK (day_of_week BETWEEN 1 AND 7),
    period_number INTEGER NOT NULL CHECK (period_number >= 1),
    grade TEXT NOT NULL,
    section TEXT NOT NULL,
    subject TEXT NOT NULL,
    is_instructional INTEGER NOT NULL DEFAULT 1,
    is_cep INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (teacher_id) REFERENCES users(id),
    UNIQUE (teacher_id, day_of_week, period_number),
    UNIQUE (grade, section, day_of_week, period_number)
);

CREATE TABLE IF NOT EXISTS leave_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    teacher_id INTEGER NOT NULL,
    leave_type TEXT NOT NULL CHECK (
        leave_type IN (
            'PLANNED',
            'UNPLANNED',
            'FULL_DAY',
            'PERIOD_RANGE',
            'PARTIAL_DAY',
            'HALF_DAY_MORNING',
            'HALF_DAY_AFTERNOON'
        )
    ),
    scope TEXT NOT NULL CHECK (scope IN ('FULL_DAY', 'SPECIFIC_PERIODS')),
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL CHECK (end_date >= start_date),
    start_period INTEGER NOT NULL DEFAULT 1,
    end_period INTEGER NOT NULL DEFAULT 11,
    reason TEXT,
    status TEXT NOT NULL CHECK (
        status IN (
            'PENDING',
            'PENDING_APPROVAL',
            'APPROVED',
            'REJECTED',
            'AUTO_ACTIVE',
            'SUPERSEDED'
        )
    ),
    is_unplanned INTEGER NOT NULL DEFAULT 0,
    admin_acknowledged INTEGER NOT NULL DEFAULT 0,
    admin_acknowledged_at TEXT,
    admin_remarks TEXT,
    reviewed_by INTEGER,
    reviewed_at TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (teacher_id) REFERENCES users(id),
    FOREIGN KEY (reviewed_by) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS leave_period_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    leave_request_id INTEGER NOT NULL,
    leave_date TEXT NOT NULL,
    period_number INTEGER NOT NULL,
    master_slot_id INTEGER NOT NULL,
    recommended_teacher_id INTEGER,
    FOREIGN KEY (leave_request_id) REFERENCES leave_requests(id) ON DELETE CASCADE,
    FOREIGN KEY (master_slot_id) REFERENCES master_timetable_slots(id),
    FOREIGN KEY (recommended_teacher_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS class_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    teacher_id INTEGER NOT NULL,
    grade TEXT NOT NULL,
    section TEXT NOT NULL,
    subject TEXT NOT NULL,
    reason TEXT,
    status TEXT NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'CLOSED')),
    created_at TEXT NOT NULL,
    closed_at TEXT,
    FOREIGN KEY (teacher_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS engine_settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    w_exact_class INTEGER NOT NULL DEFAULT 100,
    w_same_grade INTEGER NOT NULL DEFAULT 50,
    w_weekly_penalty INTEGER NOT NULL DEFAULT 20,
    max_consecutive_periods INTEGER NOT NULL DEFAULT 3 CHECK (max_consecutive_periods >= 1),
    max_weekly_subs INTEGER NOT NULL DEFAULT 6 CHECK (max_weekly_subs >= 1)
);

CREATE TABLE IF NOT EXISTS substitution_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    schedule_date TEXT UNIQUE NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('DRAFT', 'CONFIRMED'))
);

CREATE TABLE IF NOT EXISTS substitution_assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    master_slot_id INTEGER NOT NULL,
    schedule_date TEXT NOT NULL,
    period_number INTEGER NOT NULL,
    substitute_teacher_id INTEGER,
    assignment_source TEXT NOT NULL CHECK (
        assignment_source IN (
            'PRIORITY_REQUEST',
            'RECOMMENDED_SUB',
            'POINT_SCORED',
            'MANUAL_OVERRIDE',
            'NO_SUB_REQUIRED',
            'UNCOVERED_RED'
        )
    ),
    is_locked INTEGER NOT NULL DEFAULT 0,
    teacher_ack_status TEXT NOT NULL DEFAULT 'PENDING' CHECK (
        teacher_ack_status IN ('PENDING', 'ACKNOWLEDGED')
    ),
    counts_toward_weekly INTEGER NOT NULL DEFAULT 1,
    FOREIGN KEY (run_id) REFERENCES substitution_runs(id) ON DELETE CASCADE,
    FOREIGN KEY (master_slot_id) REFERENCES master_timetable_slots(id),
    FOREIGN KEY (substitute_teacher_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS substitutions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    leave_id INTEGER NOT NULL,
    master_slot_id INTEGER NOT NULL,
    sub_date TEXT NOT NULL,
    period_number INTEGER NOT NULL,
    absent_teacher_id INTEGER NOT NULL,
    substitute_teacher_id INTEGER,
    grade TEXT NOT NULL,
    section TEXT NOT NULL,
    subject TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ASSIGNED', 'ACKNOWLEDGED', 'UNCOVERED')),
    score INTEGER,
    score_breakdown TEXT,
    is_manual_override INTEGER NOT NULL DEFAULT 0,
    is_class_request INTEGER NOT NULL DEFAULT 0,
    is_published INTEGER NOT NULL DEFAULT 0,
    published_at TEXT,
    acknowledged_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (leave_id) REFERENCES leave_requests(id) ON DELETE CASCADE,
    FOREIGN KEY (master_slot_id) REFERENCES master_timetable_slots(id),
    FOREIGN KEY (absent_teacher_id) REFERENCES users(id),
    FOREIGN KEY (substitute_teacher_id) REFERENCES users(id),
    UNIQUE (sub_date, master_slot_id)
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recipient_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    notif_type TEXT NOT NULL DEFAULT 'INFO',
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (recipient_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS direct_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sender_id INTEGER NOT NULL,
    recipient_id INTEGER NOT NULL,
    body TEXT NOT NULL,
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (sender_id) REFERENCES users(id),
    FOREIGN KEY (recipient_id) REFERENCES users(id)
);
"""


def get_db_connection() -> sqlite3.Connection:
    """Open a SQLite connection with foreign keys enabled and dict-like rows."""
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def get_db() -> Generator[sqlite3.Connection, None, None]:
    """FastAPI dependency that yields a database connection and closes it safely."""
    conn = get_db_connection()
    try:
        yield conn
    finally:
        conn.close()


get_current_user, require_admin, require_super_admin, require_teacher = (
    make_auth_dependencies(get_db)
)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str
    password: str


class HolidayCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    holiday_date: str
    description: str | None = None
    label: str | None = None


class ProposedSubItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    period_number: int
    recommended_teacher_id: int | None = None


class DirectMessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recipient_id: int
    body: str

class LeaveCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    leave_date: str
    leave_type: Literal[
        "FULL_DAY",
        "PERIOD_RANGE",
        "PARTIAL_DAY",
        "HALF_DAY_MORNING",
        "HALF_DAY_AFTERNOON",
        "PLANNED",
    ] = "FULL_DAY"
    start_period: int | None = None
    end_period: int | None = None
    reason: str | None = None
    proposed_subs: list[ProposedSubItem] | None = None


class LeaveReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["APPROVED", "REJECTED"]
    admin_remarks: str | None = None


class ClassRequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    grade: str
    section: str
    subject: str
    reason: str | None = None


class EngineSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    w_exact_class: int
    w_same_grade: int
    w_weekly_penalty: int
    max_consecutive_periods: int
    max_weekly_subs: int


class GenerateSubstitutionsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: str


class SubstitutionAssignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    substitute_teacher_id: int | None = None
    reason: str | None = None


class TimetablePasteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    raw_text: str


class WorkingSaturdayCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sat_date: str
    day_of_week: int
    mode: Literal["REGULAR", "CEP_ONLY"] = "REGULAR"
    note: str | None = None


def init_db() -> None:
    """Create all database tables if they do not already exist."""
    conn = get_db_connection()
    try:
        # Ensure Sprint 2 leave_requests columns/constraints are up to date on empty DBs
        cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(leave_requests);").fetchall()
        }
        if cols and "admin_remarks" not in cols:
            row_count = conn.execute("SELECT COUNT(*) FROM leave_requests;").fetchone()[0]
            if row_count == 0:
                conn.execute("DROP TABLE leave_requests;")

        leave_table_row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='leave_requests';"
        ).fetchone()
        leave_table_sql = leave_table_row["sql"] if leave_table_row else ""
        if leave_table_sql and (
            "PERIOD_RANGE" not in leave_table_sql
            or "SUPERSEDED" not in leave_table_sql
            or "start_period" not in cols
        ):
            conn.execute("PRAGMA foreign_keys = OFF;")
            conn.execute("ALTER TABLE leave_requests RENAME TO leave_requests_old;")
            conn.executescript(SCHEMA_SQL)
            old_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(leave_requests_old);").fetchall()
            }
            sp_expr = (
                "COALESCE(start_period, CASE WHEN leave_type='HALF_DAY_AFTERNOON' THEN 6 ELSE 1 END)"
                if "start_period" in old_cols
                else "CASE WHEN leave_type='HALF_DAY_AFTERNOON' THEN 6 ELSE 1 END"
            )
            ep_expr = (
                "COALESCE(end_period, CASE WHEN leave_type='HALF_DAY_MORNING' THEN 5 ELSE 11 END)"
                if "end_period" in old_cols
                else "CASE WHEN leave_type='HALF_DAY_MORNING' THEN 5 ELSE 11 END"
            )
            is_unp_expr = "COALESCE(is_unplanned, 0)" if "is_unplanned" in old_cols else "0"
            ack_at_expr = "admin_acknowledged_at" if "admin_acknowledged_at" in old_cols else "NULL"
            conn.execute(
                f"""
                INSERT INTO leave_requests (
                    id, teacher_id, leave_type, scope, start_date, end_date,
                    start_period, end_period, reason, status, is_unplanned,
                    admin_acknowledged, admin_acknowledged_at, admin_remarks,
                    reviewed_by, reviewed_at, created_at
                )
                SELECT
                    id, teacher_id, leave_type, scope, start_date, end_date,
                    {sp_expr}, {ep_expr}, reason, status, {is_unp_expr},
                    admin_acknowledged, {ack_at_expr}, admin_remarks,
                    reviewed_by, reviewed_at, created_at
                FROM leave_requests_old;
                """
            )
            conn.execute("DROP TABLE leave_requests_old;")
            conn.execute("PRAGMA foreign_keys = ON;")

        class_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(class_requests);").fetchall()
        }
        if class_cols and (
            "request_date" in class_cols
            or "closed_at" not in class_cols
            or "subject" not in class_cols
        ):
            conn.execute("DROP TABLE class_requests;")

        sub_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(substitutions);").fetchall()
        }
        if sub_cols and "acknowledged_at" not in sub_cols:
            conn.execute("PRAGMA foreign_keys = OFF;")
            conn.execute("ALTER TABLE substitutions RENAME TO substitutions_old;")
            conn.executescript(SCHEMA_SQL)
            conn.execute(
                """
                INSERT INTO substitutions (
                    id, leave_id, master_slot_id, sub_date, period_number,
                    absent_teacher_id, substitute_teacher_id, grade, section,
                    subject, status, score, score_breakdown, is_manual_override,
                    created_at, updated_at
                )
                SELECT
                    id, leave_id, master_slot_id, sub_date, period_number,
                    absent_teacher_id, substitute_teacher_id, grade, section,
                    subject, status, score, score_breakdown, is_manual_override,
                    created_at, updated_at
                FROM substitutions_old;
                """
            )
            conn.execute("DROP TABLE substitutions_old;")
            conn.execute("PRAGMA foreign_keys = ON;")

        notif_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(notifications);").fetchall()
        }
        if notif_cols and "notif_type" not in notif_cols:
            conn.execute(
                "ALTER TABLE notifications ADD COLUMN notif_type TEXT NOT NULL DEFAULT 'INFO';"
            )

        for alter_stmt in (
            "ALTER TABLE users ADD COLUMN is_cep_qualified INTEGER NOT NULL DEFAULT 0;",
            "ALTER TABLE users ADD COLUMN is_super_admin INTEGER NOT NULL DEFAULT 0;",
            "ALTER TABLE users ADD COLUMN department TEXT;",
            "ALTER TABLE master_timetable_slots ADD COLUMN is_cep INTEGER NOT NULL DEFAULT 0;",
            "ALTER TABLE leave_requests ADD COLUMN is_unplanned INTEGER NOT NULL DEFAULT 0;",
            "ALTER TABLE leave_requests ADD COLUMN admin_acknowledged_at TEXT;",
            "ALTER TABLE substitutions ADD COLUMN is_class_request INTEGER NOT NULL DEFAULT 0;",
            "ALTER TABLE substitutions ADD COLUMN is_published INTEGER DEFAULT 0;",
            "ALTER TABLE substitutions ADD COLUMN published_at TEXT;",
        ):
            try:
                conn.execute(alter_stmt)
            except sqlite3.OperationalError:
                pass

        conn.executescript(SCHEMA_SQL)

        # Ensure at least one seeded Admin is a Super Admin
        has_super_admin = conn.execute(
            "SELECT 1 FROM users WHERE role = 'ADMIN' AND COALESCE(is_super_admin, 0) = 1 LIMIT 1;"
        ).fetchone()
        if has_super_admin is None:
            conn.execute(
                "UPDATE users SET is_super_admin = 1 WHERE email = 'admin@school.edu' AND role = 'ADMIN';"
            )

        # Ensure Coordinator Admin demo account exists (non-super admin)
        conn.execute(
            """
            INSERT OR IGNORE INTO users (
                email, password_hash, full_name, role, is_cep_qualified, is_super_admin, department
            )
            VALUES (?, ?, ?, 'ADMIN', 0, 0, 'Administration');
            """,
            (
                "coordinator@school.edu",
                hash_password("admin123"),
                "Substitution Coordinator",
            ),
        )

        conn.commit()
    finally:
        conn.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize the database schema when the FastAPI app starts."""
    init_db()
    yield


app = FastAPI(
    title="Automated Substitution Platform API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_check():
    """Verify SQLite database connectivity."""
    conn = None
    try:
        conn = get_db_connection()
        conn.execute("SELECT 1;").fetchone()
        return {"status": "ok"}
    except sqlite3.Error as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    finally:
        if conn is not None:
            conn.close()


@app.post("/api/auth/login")
def login(payload: LoginRequest, db: sqlite3.Connection = Depends(get_db)):
    """Authenticate a user by email and password and issue a signed bearer token."""
    normalized_email = payload.email.strip().lower()
    row = db.execute(
        "SELECT id, email, password_hash, full_name, role, COALESCE(is_super_admin, 0) AS is_super_admin FROM users WHERE email = ?;",
        (normalized_email,),
    ).fetchone()

    if row is None or not verify_password(payload.password, row["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    token = create_access_token(user_id=row["id"], role=row["role"])
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": row["id"],
            "name": row["full_name"],
            "email": row["email"],
            "role": row["role"],
            "is_super_admin": bool(row["is_super_admin"]),
        },
    }


@app.get("/api/auth/me")
def get_me(current_user: dict = Depends(get_current_user)):
    """Return the authenticated user's profile."""
    return current_user


REQUIRED_TIMETABLE_COLUMNS = {
    "teacher_email",
    "day_of_week",
    "period_number",
    "grade",
    "section",
    "subject",
    "is_instructional",
}


def _parse_iso_date(value: str) -> dt_date:
    try:
        return dt_date.fromisoformat(value.strip())
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid date format. Expected YYYY-MM-DD.",
        ) from exc


def _is_cep_section(grade: str, section: str) -> bool:
    g = grade.strip().lower()
    s = section.strip().upper()
    return g in ("grade 11", "11", "grade 12", "12") and s in ("D", "E", "F")


def _compute_is_cep(
    period_number: int, grade: str, section: str, is_cep_flag: int | None = None
) -> int:
    if is_cep_flag == 1 or period_number >= 10 or _is_cep_section(grade, section):
        return 1
    return 0


def _resolve_date_context(db: sqlite3.Connection, target_date: dt_date) -> dict:
    """Resolve a calendar date into working status, effective day_of_week (1..5), and Saturday mode."""
    date_str = target_date.isoformat()
    iso_dow = target_date.isoweekday()  # 1=Mon..5=Fri, 6=Sat, 7=Sun

    holiday = db.execute(
        "SELECT holiday_date, label FROM holidays WHERE holiday_date = ?;",
        (date_str,),
    ).fetchone()
    if holiday is not None:
        return {
            "date": date_str,
            "is_working_day": False,
            "is_holiday": True,
            "reason": holiday["label"] or "Declared Holiday",
            "effective_dow": None,
            "sat_mode": None,
        }

    if iso_dow == 7:
        return {
            "date": date_str,
            "is_working_day": False,
            "is_holiday": True,
            "reason": "Weekend (Sunday)",
            "effective_dow": None,
            "sat_mode": None,
        }

    if iso_dow == 6:
        ws = db.execute(
            "SELECT id, sat_date, day_of_week, mode, note FROM working_saturdays WHERE sat_date = ?;",
            (date_str,),
        ).fetchone()
        if ws is None:
            return {
                "date": date_str,
                "is_working_day": False,
                "is_holiday": True,
                "reason": "Non-working Saturday",
                "effective_dow": None,
                "sat_mode": None,
            }
        return {
            "date": date_str,
            "is_working_day": True,
            "is_holiday": False,
            "reason": ws["note"],
            "effective_dow": ws["day_of_week"],
            "sat_mode": ws["mode"],
        }

    return {
        "date": date_str,
        "is_working_day": True,
        "is_holiday": False,
        "reason": None,
        "effective_dow": iso_dow,
        "sat_mode": None,
    }


def _import_timetable_from_text(text: str, db: sqlite3.Connection) -> dict:
    """Parse CSV or TSV timetable text, validate all rows, and atomically replace master_timetable_slots."""
    stripped = text.strip()
    if not stripped:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Timetable data is empty.",
        )

    first_line = stripped.splitlines()[0]
    delimiter = "\t" if "\t" in first_line else ","
    reader = csv.DictReader(io.StringIO(stripped), delimiter=delimiter)
    if not reader.fieldnames:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Timetable data is missing a header row.",
        )

    normalized_headers = [h.strip() for h in reader.fieldnames if h is not None]
    reader.fieldnames = normalized_headers
    missing_cols = sorted(REQUIRED_TIMETABLE_COLUMNS - set(normalized_headers))
    if missing_cols:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Missing required columns: {', '.join(missing_cols)}",
        )

    user_rows = db.execute("SELECT id, email, role FROM users;").fetchall()
    teacher_by_email = {
        row["email"].strip().lower(): row["id"]
        for row in user_rows
        if row["role"] == "TEACHER"
    }

    errors: list[str] = []
    validated_slots: list[tuple[int, int, int, str, str, str, int, int]] = []
    seen_teacher_slots: set[tuple[int, int, int]] = set()
    seen_class_slots: set[tuple[str, str, int, int]] = set()

    for row_num, row in enumerate(reader, start=2):
        teacher_email = (row.get("teacher_email") or "").strip().lower()
        grade = (row.get("grade") or "").strip()
        section = (row.get("section") or "").strip()
        subject = (row.get("subject") or "").strip()
        day_raw = (row.get("day_of_week") or "").strip()
        period_raw = (row.get("period_number") or "").strip()
        instr_raw = (row.get("is_instructional") or "").strip()
        cep_raw = (row.get("is_cep") or "").strip()

        row_errors: list[str] = []

        teacher_id = teacher_by_email.get(teacher_email)
        if teacher_id is None:
            row_errors.append(
                f"teacher_email '{teacher_email or '(empty)'}' is not a valid teacher in users"
            )

        day_of_week = None
        try:
            day_of_week = int(day_raw)
            if not (1 <= day_of_week <= 5):
                row_errors.append(f"day_of_week '{day_raw}' must be between 1 and 5")
        except ValueError:
            row_errors.append(f"day_of_week '{day_raw}' must be an integer (1-5)")

        period_number = None
        try:
            period_number = int(period_raw)
            if not (1 <= period_number <= 11):
                row_errors.append(f"period_number '{period_raw}' must be between 1 and 11")
        except ValueError:
            row_errors.append(f"period_number '{period_raw}' must be an integer (1-11)")

        if not grade:
            row_errors.append("grade is required")
        if not section:
            row_errors.append("section is required")
        if not subject:
            row_errors.append("subject is required")

        is_instructional = None
        try:
            is_instructional = int(instr_raw)
            if is_instructional not in (0, 1):
                row_errors.append(f"is_instructional '{instr_raw}' must be 0 or 1")
        except ValueError:
            row_errors.append(f"is_instructional '{instr_raw}' must be 0 or 1")

        cep_flag: int | None = None
        if cep_raw != "":
            try:
                cep_flag = int(cep_raw)
                if cep_flag not in (0, 1):
                    row_errors.append(f"is_cep '{cep_raw}' must be 0 or 1")
            except ValueError:
                row_errors.append(f"is_cep '{cep_raw}' must be 0 or 1")

        if row_errors:
            errors.append(f"Row {row_num}: {'; '.join(row_errors)}")
            continue

        teacher_key = (teacher_id, day_of_week, period_number)
        if teacher_key in seen_teacher_slots:
            errors.append(
                f"Row {row_num}: Duplicate teacher conflict for {teacher_email} on day {day_of_week} period {period_number}"
            )
            continue

        class_key = (grade.lower(), section.lower(), day_of_week, period_number)
        if class_key in seen_class_slots:
            errors.append(
                f"Row {row_num}: Duplicate class conflict for {grade} {section} on day {day_of_week} period {period_number}"
            )
            continue

        seen_teacher_slots.add(teacher_key)
        seen_class_slots.add(class_key)
        is_cep = _compute_is_cep(period_number, grade, section, cep_flag)
        validated_slots.append(
            (
                teacher_id,
                day_of_week,
                period_number,
                grade,
                section,
                subject,
                is_instructional,
                is_cep,
            )
        )

    if errors:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=" | ".join(errors[:10]),
        )

    if not validated_slots:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Timetable data contains no rows to import.",
        )

    try:
        db.execute("DELETE FROM substitutions;")
        db.execute("DELETE FROM master_timetable_slots;")
        db.executemany(
            """
            INSERT INTO master_timetable_slots (
                teacher_id,
                day_of_week,
                period_number,
                grade,
                section,
                subject,
                is_instructional,
                is_cep
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            validated_slots,
        )
        db.commit()
    except sqlite3.IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Timetable conflict or constraint error: {exc}",
        ) from exc

    return {
        "imported_count": len(validated_slots),
        "message": f"Successfully imported {len(validated_slots)} timetable slots.",
    }


@app.post("/api/timetable/import")
async def import_master_timetable(
    file: UploadFile = File(...),
    current_user: dict = Depends(require_super_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    """Validate and atomically replace master_timetable_slots from a CSV/TSV upload."""
    raw_bytes = await file.read()
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV file must be UTF-8 encoded.",
        ) from exc

    return _import_timetable_from_text(text, db)


@app.post("/api/timetable/import-paste")
def import_master_timetable_paste(
    payload: TimetablePasteRequest,
    current_user: dict = Depends(require_super_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    """Validate and atomically replace master_timetable_slots from pasted CSV/TSV text."""
    return _import_timetable_from_text(payload.raw_text, db)


@app.get("/api/timetable/master")
def get_master_timetable(
    current_user: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    """Return all master timetable slots joined with teacher details."""
    rows = db.execute(
        """
        SELECT
            m.id,
            m.teacher_id,
            u.full_name AS teacher_name,
            u.email AS teacher_email,
            m.day_of_week,
            m.period_number,
            m.grade,
            m.section,
            m.subject,
            m.is_instructional,
            m.is_cep
        FROM master_timetable_slots m
        JOIN users u ON u.id = m.teacher_id
        ORDER BY m.day_of_week, m.period_number, m.grade, m.section;
        """
    ).fetchall()
    return [dict(row) for row in rows]


@app.get("/api/holidays")
def list_holidays(
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    """Return all declared holidays sorted by date."""
    rows = db.execute(
        "SELECT holiday_date, label FROM holidays ORDER BY holiday_date ASC;"
    ).fetchall()
    return [
        {
            "holiday_date": row["holiday_date"],
            "description": row["label"] or "",
            "label": row["label"] or "",
        }
        for row in rows
    ]


@app.post("/api/holidays", status_code=status.HTTP_201_CREATED)
def upsert_holiday(
    payload: HolidayCreate,
    current_user: dict = Depends(require_super_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    """Add or update a declared holiday date."""
    parsed_date = _parse_iso_date(payload.holiday_date)
    date_str = parsed_date.isoformat()
    text = (payload.description if payload.description is not None else payload.label) or ""
    cleaned_label = text.strip()

    db.execute(
        """
        INSERT INTO holidays (holiday_date, label)
        VALUES (?, ?)
        ON CONFLICT(holiday_date) DO UPDATE SET label = excluded.label;
        """,
        (date_str, cleaned_label),
    )
    db.commit()

    return {
        "holiday_date": date_str,
        "description": cleaned_label,
        "label": cleaned_label,
    }


@app.delete("/api/holidays/{holiday_date}")
def delete_holiday(
    holiday_date: str,
    current_user: dict = Depends(require_super_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    """Delete a declared holiday by date."""
    parsed_date = _parse_iso_date(holiday_date)
    date_str = parsed_date.isoformat()

    cursor = db.execute(
        "DELETE FROM holidays WHERE holiday_date = ?;",
        (date_str,),
    )
    db.commit()

    if cursor.rowcount == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Record not found",
        )

    return {"status": "deleted", "holiday_date": date_str}


@app.get("/api/working-saturdays")
def list_working_saturdays(
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    """Return all configured Working Saturdays ordered by date."""
    rows = db.execute(
        "SELECT id, sat_date, day_of_week, mode, note FROM working_saturdays ORDER BY sat_date ASC;"
    ).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/working-saturdays", status_code=status.HTTP_201_CREATED)
def upsert_working_saturday(
    payload: WorkingSaturdayCreate,
    current_user: dict = Depends(require_super_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    """Configure a Working Saturday (REGULAR or CEP_ONLY) following a weekday timetable."""
    parsed_date = _parse_iso_date(payload.sat_date)
    if parsed_date.isoweekday() != 6:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="sat_date must be a Saturday.",
        )
    if not (1 <= payload.day_of_week <= 5):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="day_of_week must be between 1 (Monday) and 5 (Friday).",
        )

    date_str = parsed_date.isoformat()
    holiday = db.execute(
        "SELECT label FROM holidays WHERE holiday_date = ?;",
        (date_str,),
    ).fetchone()
    if holiday is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Cannot mark {date_str} as a Working Saturday because it is declared a Holiday ({holiday['label'] or 'Holiday'}).",
        )

    cleaned_note = (payload.note or "").strip() or None
    db.execute(
        """
        INSERT INTO working_saturdays (sat_date, day_of_week, mode, note)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(sat_date) DO UPDATE SET
            day_of_week = excluded.day_of_week,
            mode = excluded.mode,
            note = excluded.note;
        """,
        (date_str, payload.day_of_week, payload.mode, cleaned_note),
    )
    db.commit()

    row = db.execute(
        "SELECT id, sat_date, day_of_week, mode, note FROM working_saturdays WHERE sat_date = ?;",
        (date_str,),
    ).fetchone()
    return dict(row)


@app.delete("/api/working-saturdays/{ws_id}")
def delete_working_saturday(
    ws_id: int,
    current_user: dict = Depends(require_super_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    """Remove a configured Working Saturday."""
    cursor = db.execute("DELETE FROM working_saturdays WHERE id = ?;", (ws_id,))
    db.commit()
    if cursor.rowcount == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Record not found",
        )
    return {"status": "deleted", "id": ws_id}


@app.get("/api/timetable/daily")
def get_daily_timetable(
    date: str | None = Query(default=None),
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    """Return the daily timetable for the given date (or today), resolving holidays & working Saturdays."""
    target_date = _parse_iso_date(date) if date else dt_date.today()
    ctx = _resolve_date_context(db, target_date)
    date_str = ctx["date"]

    if not ctx["is_working_day"]:
        return {
            "date": date_str,
            "is_holiday": True,
            "sat_mode": None,
            "reason": ctx["reason"],
            "slots": [],
        }

    weekday = ctx["effective_dow"]
    sat_mode = ctx["sat_mode"]

    if current_user["role"] == "TEACHER":
        user_row = db.execute(
            "SELECT is_cep_qualified FROM users WHERE id = ?;",
            (current_user["id"],),
        ).fetchone()
        is_cep_qualified = bool(user_row and user_row["is_cep_qualified"] == 1)

        if sat_mode == "CEP_ONLY" and not is_cep_qualified:
            return {
                "date": date_str,
                "day_of_week": weekday,
                "is_holiday": True,
                "sat_mode": sat_mode,
                "reason": "Non-CEP Faculty Off (CEP-Only Saturday)",
                "slots": [],
            }

        rows = db.execute(
            """
            SELECT
                m.id,
                m.teacher_id,
                u.full_name AS teacher_name,
                u.email AS teacher_email,
                m.day_of_week,
                m.period_number,
                m.grade,
                m.section,
                m.subject,
                m.is_instructional,
                m.is_cep
            FROM master_timetable_slots m
            JOIN users u ON u.id = m.teacher_id
            WHERE m.day_of_week = ? AND m.teacher_id = ?
            ORDER BY m.period_number;
            """,
            (weekday, current_user["id"]),
        ).fetchall()

        leave_periods: set[int] = set()
        for lr in db.execute(
            """
            SELECT leave_type, start_period, end_period
            FROM leave_requests
            WHERE teacher_id = ? AND start_date = ? AND status IN ('APPROVED', 'AUTO_ACTIVE');
            """,
            (current_user["id"], date_str),
        ).fetchall():
            leave_periods.update(_periods_for_leave_row(lr))

        sub_rows = db.execute(
            """
            SELECT
                s.*,
                absent_u.full_name AS absent_teacher_name,
                sub_u.full_name AS substitute_teacher_name
            FROM substitutions s
            JOIN users absent_u ON absent_u.id = s.absent_teacher_id
            LEFT JOIN users sub_u ON sub_u.id = s.substitute_teacher_id
            WHERE s.sub_date = ?;
            """,
            (date_str,),
        ).fetchall()
        sub_by_slot = {s["master_slot_id"]: s for s in sub_rows}

        slots: list[dict] = []
        for row in rows:
            if sat_mode == "CEP_ONLY":
                if row["period_number"] > 9 or _compute_is_cep(
                    row["period_number"], row["grade"], row["section"], row["is_cep"]
                ) != 1:
                    continue

            item = dict(row)
            item["is_substitution"] = False
            item["absent_teacher_name"] = None
            item["substitute_teacher_name"] = None
            item["sub_status"] = None

            if row["period_number"] in leave_periods:
                item["status"] = "ON_LEAVE"
                sub = sub_by_slot.get(row["id"])
                if sub is not None:
                    item["substitute_teacher_name"] = sub["substitute_teacher_name"]
                    item["sub_status"] = sub["status"]
            elif row["is_instructional"] == 1:
                item["status"] = "REGULAR"
            else:
                item["status"] = "NON_INSTRUCTIONAL"
            slots.append(item)

        for sub in sub_rows:
            if (
                sub["substitute_teacher_id"] == current_user["id"]
                and sub["status"] in ("ASSIGNED", "ACKNOWLEDGED")
                and sub["is_published"] == 1
            ):
                if sat_mode == "CEP_ONLY" and sub["period_number"] > 9:
                    continue
                slots.append(
                    {
                        "id": f"sub-{sub['id']}",
                        "teacher_id": current_user["id"],
                        "teacher_name": current_user["name"],
                        "day_of_week": weekday,
                        "period_number": sub["period_number"],
                        "grade": sub["grade"],
                        "section": sub["section"],
                        "subject": sub["subject"],
                        "is_instructional": 1,
                        "is_cep": _compute_is_cep(
                            sub["period_number"], sub["grade"], sub["section"]
                        ),
                        "status": "SUBSTITUTION",
                        "is_substitution": True,
                        "absent_teacher_name": sub["absent_teacher_name"],
                        "substitute_teacher_name": sub["substitute_teacher_name"],
                        "sub_status": sub["status"],
                        "score_breakdown": sub["score_breakdown"],
                    }
                )

        slots.sort(key=lambda s: (s["period_number"], 0 if s["is_substitution"] else 1))
        return {
            "date": date_str,
            "day_of_week": weekday,
            "is_holiday": False,
            "sat_mode": sat_mode,
            "reason": ctx["reason"],
            "slots": slots,
        }
    else:
        rows = db.execute(
            """
            SELECT
                m.id,
                m.teacher_id,
                u.full_name AS teacher_name,
                u.email AS teacher_email,
                m.day_of_week,
                m.period_number,
                m.grade,
                m.section,
                m.subject,
                m.is_instructional,
                m.is_cep
            FROM master_timetable_slots m
            JOIN users u ON u.id = m.teacher_id
            WHERE m.day_of_week = ?
            ORDER BY m.period_number, m.grade, m.section;
            """,
            (weekday,),
        ).fetchall()

        filtered = []
        for row in rows:
            if sat_mode == "CEP_ONLY":
                if row["period_number"] > 9 or _compute_is_cep(
                    row["period_number"], row["grade"], row["section"], row["is_cep"]
                ) != 1:
                    continue
            filtered.append(dict(row))

        return {
            "date": date_str,
            "day_of_week": weekday,
            "is_holiday": False,
            "sat_mode": sat_mode,
            "reason": ctx["reason"],
            "slots": filtered,
        }


@app.get("/api/timetable/options")
def get_timetable_options(
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    """Return distinct grades, sections, subjects, and active teachers for dropdowns."""
    grades = [
        r["grade"]
        for r in db.execute(
            "SELECT DISTINCT grade FROM master_timetable_slots ORDER BY grade ASC;"
        ).fetchall()
    ]
    sections = [
        r["section"]
        for r in db.execute(
            "SELECT DISTINCT section FROM master_timetable_slots ORDER BY section ASC;"
        ).fetchall()
    ]
    subjects = [
        r["subject"]
        for r in db.execute(
            "SELECT DISTINCT subject FROM master_timetable_slots ORDER BY subject ASC;"
        ).fetchall()
    ]
    teachers = [
        dict(r)
        for r in db.execute(
            "SELECT id, full_name, email FROM users WHERE role = 'TEACHER' ORDER BY full_name ASC, id ASC;"
        ).fetchall()
    ]
    return {
        "grades": grades,
        "sections": sections,
        "subjects": subjects,
        "teachers": teachers,
    }


@app.get("/api/timetable/weekly")
def get_weekly_timetable(
    date: str | None = Query(default=None),
    teacher_id: int | None = Query(default=None),
    grade: str | None = Query(default=None),
    section: str | None = Query(default=None),
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    """Return Monday-Friday weekly timetable grid with holiday, leave, and substitution overlays."""
    target_date = _parse_iso_date(date) if date else dt_date.today()
    monday_str, _ = _get_week_bounds(target_date)
    monday = dt_date.fromisoformat(monday_str)
    saturday_date = monday + timedelta(days=5)
    week_start_str = monday.isoformat()
    week_end_str = saturday_date.isoformat()

    holiday_map = {
        row["holiday_date"]: row["label"] or "Declared Holiday"
        for row in db.execute(
            "SELECT holiday_date, label FROM holidays WHERE holiday_date BETWEEN ? AND ?;",
            (week_start_str, week_end_str),
        ).fetchall()
    }

    if current_user["role"] == "TEACHER":
        filter_mode = "teacher"
        scoped_teacher_id = current_user["id"]
        scoped_grade = None
        scoped_section = None
    elif teacher_id is not None:
        filter_mode = "teacher"
        scoped_teacher_id = teacher_id
        scoped_grade = None
        scoped_section = None
    elif grade and section:
        filter_mode = "class"
        scoped_teacher_id = None
        scoped_grade = grade.strip()
        scoped_section = section.strip()
    else:
        filter_mode = "all"
        scoped_teacher_id = None
        scoped_grade = grade.strip() if grade else None
        scoped_section = section.strip() if section else None

    day_names = {
        1: "Monday",
        2: "Tuesday",
        3: "Wednesday",
        4: "Thursday",
        5: "Friday",
        6: "Saturday",
    }

    num_days = 6

    scoped_teacher_cep = False
    if filter_mode == "teacher" and scoped_teacher_id is not None:
        t_row = db.execute(
            "SELECT is_cep_qualified FROM users WHERE id = ?;",
            (scoped_teacher_id,),
        ).fetchone()
        scoped_teacher_cep = bool(t_row and t_row["is_cep_qualified"] == 1)

    days: list[dict] = []
    for offset in range(num_days):
        day_date = monday + timedelta(days=offset)
        day_str = day_date.isoformat()
        ctx = _resolve_date_context(db, day_date)
        is_holiday = not ctx["is_working_day"]
        holiday_name = ctx["reason"] if is_holiday else None
        dow = ctx["effective_dow"] or (offset + 1)
        sat_mode = ctx["sat_mode"]

        if is_holiday:
            days.append(
                {
                    "date": day_str,
                    "day_of_week": offset + 1,
                    "day_name": day_names[offset + 1],
                    "is_holiday": True,
                    "holiday_name": holiday_name,
                    "sat_mode": sat_mode,
                    "slots": [],
                }
            )
            continue

        if sat_mode == "CEP_ONLY" and filter_mode == "teacher" and not scoped_teacher_cep:
            days.append(
                {
                    "date": day_str,
                    "day_of_week": offset + 1,
                    "day_name": day_names[offset + 1],
                    "is_holiday": True,
                    "holiday_name": "Non-CEP Faculty Off (CEP-Only Sat)",
                    "sat_mode": sat_mode,
                    "slots": [],
                }
            )
            continue

        # Approved or auto-active leaves on this date: teacher_id -> set of covered periods
        leave_periods_by_teacher: dict[int, set[int]] = {}
        for lr in db.execute(
            """
            SELECT teacher_id, leave_type, start_period, end_period
            FROM leave_requests
            WHERE start_date = ? AND status IN ('APPROVED', 'AUTO_ACTIVE');
            """,
            (day_str,),
        ).fetchall():
            leave_periods_by_teacher.setdefault(lr["teacher_id"], set()).update(
                _periods_for_leave_row(lr)
            )

        # Substitutions on this date
        sub_rows = db.execute(
            """
            SELECT
                s.*,
                absent_u.full_name AS absent_teacher_name,
                sub_u.full_name AS substitute_teacher_name
            FROM substitutions s
            JOIN users absent_u ON absent_u.id = s.absent_teacher_id
            LEFT JOIN users sub_u ON sub_u.id = s.substitute_teacher_id
            WHERE s.sub_date = ?;
            """,
            (day_str,),
        ).fetchall()
        sub_by_slot_id = {r["master_slot_id"]: r for r in sub_rows}

        # Regular master timetable slots for this day matching filter
        slot_query = """
            SELECT
                m.id,
                m.teacher_id,
                u.full_name AS teacher_name,
                u.email AS teacher_email,
                m.day_of_week,
                m.period_number,
                m.grade,
                m.section,
                m.subject,
                m.is_instructional,
                m.is_cep
            FROM master_timetable_slots m
            JOIN users u ON u.id = m.teacher_id
            WHERE m.day_of_week = ?
        """
        slot_params: list = [dow]
        if filter_mode == "teacher":
            slot_query += " AND m.teacher_id = ?"
            slot_params.append(scoped_teacher_id)
        elif filter_mode == "class":
            slot_query += " AND LOWER(m.grade) = LOWER(?) AND LOWER(m.section) = LOWER(?)"
            slot_params.extend([scoped_grade, scoped_section])
        elif scoped_grade:
            slot_query += " AND LOWER(m.grade) = LOWER(?)"
            slot_params.append(scoped_grade)

        slot_query += " ORDER BY m.period_number ASC, m.grade ASC, m.section ASC;"
        regular_rows = db.execute(slot_query, slot_params).fetchall()

        day_slots: list[dict] = []
        for row in regular_rows:
            if sat_mode == "CEP_ONLY":
                if row["period_number"] > 9 or _compute_is_cep(
                    row["period_number"], row["grade"], row["section"], row["is_cep"]
                ) != 1:
                    continue

            on_leave = (
                row["period_number"]
                in leave_periods_by_teacher.get(row["teacher_id"], set())
            )
            sub = sub_by_slot_id.get(row["id"])
            if on_leave:
                slot_status = "ON_LEAVE"
            elif row["is_instructional"] == 1:
                slot_status = "REGULAR"
            else:
                slot_status = "NON_INSTRUCTIONAL"

            day_slots.append(
                {
                    "id": row["id"],
                    "period_number": row["period_number"],
                    "grade": row["grade"],
                    "section": row["section"],
                    "subject": row["subject"],
                    "is_instructional": row["is_instructional"],
                    "is_cep": row["is_cep"],
                    "teacher_id": row["teacher_id"],
                    "teacher_name": row["teacher_name"],
                    "status": slot_status,
                    "is_substitution": False,
                    "absent_teacher_name": row["teacher_name"] if on_leave else None,
                    "substitute_teacher_name": (
                        sub["substitute_teacher_name"] if sub else None
                    ),
                    "sub_status": sub["status"] if sub else None,
                    "score_breakdown": sub["score_breakdown"] if sub else None,
                }
            )

        # Overlay substitutions assigned TO the scoped teacher
        if filter_mode == "teacher":
            for sub in sub_rows:
                if (
                    sub["substitute_teacher_id"] == scoped_teacher_id
                    and sub["status"] in ("ASSIGNED", "ACKNOWLEDGED")
                    and (current_user["role"] == "ADMIN" or sub["is_published"] == 1)
                ):
                    if sat_mode == "CEP_ONLY" and sub["period_number"] > 9:
                        continue
                    day_slots.append(
                        {
                            "id": f"sub-{sub['id']}",
                            "period_number": sub["period_number"],
                            "grade": sub["grade"],
                            "section": sub["section"],
                            "subject": sub["subject"],
                            "is_instructional": 1,
                            "is_cep": _compute_is_cep(
                                sub["period_number"], sub["grade"], sub["section"]
                            ),
                            "teacher_id": sub["substitute_teacher_id"],
                            "teacher_name": sub["substitute_teacher_name"],
                            "status": "SUBSTITUTION",
                            "is_substitution": True,
                            "absent_teacher_name": sub["absent_teacher_name"],
                            "substitute_teacher_name": sub["substitute_teacher_name"],
                            "sub_status": sub["status"],
                            "score_breakdown": sub["score_breakdown"],
                        }
                    )

        day_slots.sort(key=lambda s: (s["period_number"], 0 if s["is_substitution"] else 1))
        days.append(
            {
                "date": day_str,
                "day_of_week": offset + 1,
                "day_name": day_names[offset + 1],
                "is_holiday": is_holiday,
                "holiday_name": holiday_name,
                "sat_mode": sat_mode,
                "slots": day_slots,
            }
        )

    return {
        "week_start": week_start_str,
        "week_end": week_end_str,
        "days": days,
    }


def _resolve_leave_period_range(
    leave_type: str,
    start_period: int | None = None,
    end_period: int | None = None,
) -> tuple[int, int]:
    if leave_type in ("FULL_DAY", "PLANNED", "UNPLANNED"):
        return 1, 11
    if leave_type == "HALF_DAY_MORNING":
        return 1, 5
    if leave_type == "HALF_DAY_AFTERNOON":
        return 6, 11
    sp = 1 if start_period is None else start_period
    ep = 11 if end_period is None else end_period
    return sp, ep


def _periods_for_leave_row(row: sqlite3.Row | dict) -> set[int]:
    keys = row.keys()
    sp = row["start_period"] if "start_period" in keys and row["start_period"] is not None else None
    ep = row["end_period"] if "end_period" in keys and row["end_period"] is not None else None
    if sp is None or ep is None:
        sp, ep = _resolve_leave_period_range(row["leave_type"])
    return set(range(int(sp), int(ep) + 1))


def _format_leave_range_label(leave_type: str, start_period: int, end_period: int) -> str:
    if leave_type in ("FULL_DAY", "PLANNED", "UNPLANNED") or (
        start_period == 1 and end_period == 11
    ):
        return "Full Day (P1–P11)"
    return f"Periods P{start_period}–P{end_period}"


def _serialize_leave_row(row: sqlite3.Row) -> dict:
    data = dict(row)
    data["leave_date"] = row["start_date"]
    sp, ep = _resolve_leave_period_range(
        data.get("leave_type", "FULL_DAY"),
        data.get("start_period"),
        data.get("end_period"),
    )
    data["start_period"] = sp
    data["end_period"] = ep
    return data

def _evaluate_proposed_teacher(
    db: sqlite3.Connection,
    sub_date: str,
    day_of_week: int,
    period_number: int,
    absent_teacher_id: int,
    proposed_teacher_id: int,
    grade: str,
    section: str,
    sat_mode: str | None,
    slot_is_cep: bool,
    settings: dict,
    exclude_sub_id: int | None = None,
) -> dict:
    """Validate a teacher-proposed substitute. Returns hard availability + soft cap/CEP warnings."""
    teacher = db.execute(
        "SELECT id, full_name, email, role, COALESCE(is_cep_qualified, 0) AS is_cep_qualified FROM users WHERE id = ?;",
        (proposed_teacher_id,),
    ).fetchone()
    if teacher is None or teacher["role"] != "TEACHER":
        return {"available": False, "warnings": ["Selected user is not a valid teacher"], "name": "Unknown"}

    if teacher["id"] == absent_teacher_id:
        return {"available": False, "warnings": ["Cannot propose yourself"], "name": teacher["full_name"]}

    # Hard conflicts (cannot double-book)
    for lr in db.execute(
        "SELECT leave_type, start_period, end_period FROM leave_requests WHERE teacher_id = ? AND start_date = ? AND status IN ('APPROVED', 'AUTO_ACTIVE');",
        (proposed_teacher_id, sub_date),
    ).fetchall():
        if period_number in _periods_for_leave_row(lr):
            return {"available": False, "warnings": ["On leave during this period"], "name": teacher["full_name"]}

    regular_periods = {
        r["period_number"]
        for r in db.execute(
            "SELECT period_number FROM master_timetable_slots WHERE teacher_id = ? AND day_of_week = ?;",
            (proposed_teacher_id, day_of_week),
        ).fetchall()
    }
    if period_number in regular_periods:
        return {"available": False, "warnings": ["Already teaching a regular class"], "name": teacher["full_name"]}

    sub_q = "SELECT period_number FROM substitutions WHERE sub_date = ? AND substitute_teacher_id = ? AND status IN ('ASSIGNED', 'ACKNOWLEDGED')"
    sub_p: list = [sub_date, proposed_teacher_id]
    if exclude_sub_id is not None:
        sub_q += " AND id != ?"
        sub_p.append(exclude_sub_id)
    subs_today = {r["period_number"] for r in db.execute(sub_q, sub_p).fetchall()}
    if period_number in subs_today:
        return {"available": False, "warnings": ["Already covering another substitution"], "name": teacher["full_name"]}

    # Soft warnings (still allowed; Admin gets warned)
    warnings: list[str] = []
    is_cep_qual = teacher["is_cep_qualified"] == 1
    if (slot_is_cep or sat_mode == "CEP_ONLY") and not is_cep_qual:
        warnings.append("Non-CEP teacher for CEP slot")

    week_start, week_end = _get_week_bounds(dt_date.fromisoformat(sub_date))
    wq = """
        SELECT COUNT(*) AS cnt FROM substitutions
        WHERE substitute_teacher_id = ? AND status IN ('ASSIGNED', 'ACKNOWLEDGED')
          AND COALESCE(is_class_request, 0) = 0 AND sub_date BETWEEN ? AND ?
    """
    wp: list = [proposed_teacher_id, week_start, week_end]
    if exclude_sub_id is not None:
        wq += " AND id != ?"
        wp.append(exclude_sub_id)
    weekly_count = db.execute(wq, wp).fetchone()["cnt"]
    if weekly_count >= settings["max_weekly_subs"]:
        warnings.append(f"Weekly cap reached ({weekly_count}/{settings['max_weekly_subs']})")

    if _would_exceed_consecutive(regular_periods | subs_today, period_number, settings["max_consecutive_periods"]):
        warnings.append(f"Consecutive limit exceeded ({settings['max_consecutive_periods']}+)")

    return {
        "available": True,
        "warnings": warnings,
        "name": teacher["full_name"],
        "is_cep_qualified": is_cep_qual,
        "weekly_sub_count": weekly_count,
    }


def _serialize_leave_with_proposed(db: sqlite3.Connection, row: sqlite3.Row) -> dict:
    """Serialize a leave_requests row with its per-period proposed substitutes and live warnings."""
    data = _serialize_leave_row(row)
    items = db.execute(
        """
        SELECT
            lpi.id,
            lpi.period_number,
            lpi.master_slot_id,
            lpi.recommended_teacher_id,
            u.full_name AS recommended_teacher_name,
            m.grade,
            m.section,
            m.subject,
            COALESCE(m.is_cep, 0) AS is_cep
        FROM leave_period_items lpi
        JOIN master_timetable_slots m ON m.id = lpi.master_slot_id
        LEFT JOIN users u ON u.id = lpi.recommended_teacher_id
        WHERE lpi.leave_request_id = ? AND lpi.recommended_teacher_id IS NOT NULL
        ORDER BY lpi.period_number ASC;
        """,
        (data["id"],),
    ).fetchall()

    proposed_subs: list[dict] = []
    if items:
        target_date = dt_date.fromisoformat(data["start_date"])
        ctx = _resolve_date_context(db, target_date)
        settings = dict(_ensure_engine_settings_row(db))
        day_of_week = ctx["effective_dow"] or target_date.isoweekday()

        for it in items:
            slot_is_cep = _compute_is_cep(it["period_number"], it["grade"], it["section"], it["is_cep"]) == 1
            check = _evaluate_proposed_teacher(
                db=db,
                sub_date=data["start_date"],
                day_of_week=day_of_week,
                period_number=it["period_number"],
                absent_teacher_id=data["teacher_id"],
                proposed_teacher_id=it["recommended_teacher_id"],
                grade=it["grade"],
                section=it["section"],
                sat_mode=ctx["sat_mode"],
                slot_is_cep=slot_is_cep,
                settings=settings,
            )
            proposed_subs.append(
                {
                    "period_number": it["period_number"],
                    "grade": it["grade"],
                    "section": it["section"],
                    "subject": it["subject"],
                    "recommended_teacher_id": it["recommended_teacher_id"],
                    "recommended_teacher_name": it["recommended_teacher_name"] or check["name"],
                    "available": check["available"],
                    "warnings": check["warnings"],
                }
            )
    data["proposed_subs"] = proposed_subs
    return data

def _validate_leave_working_day(
    db: sqlite3.Connection, target_date: dt_date, teacher_id: int
) -> str:
    ctx = _resolve_date_context(db, target_date)
    if not ctx["is_working_day"]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=ctx["reason"] or "Cannot submit leave on a non-working day.",
        )
    if ctx["sat_mode"] == "CEP_ONLY":
        u_row = db.execute(
            "SELECT is_cep_qualified FROM users WHERE id = ?;",
            (teacher_id,),
        ).fetchone()
        if not u_row or u_row["is_cep_qualified"] != 1:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Non-CEP faculty are not scheduled on CEP-Only Saturdays",
            )
    return ctx["date"]

@app.get("/api/leaves/proposed-sub-options")
def get_proposed_sub_options(
    date: str = Query(...),
    start_period: int = Query(default=1),
    end_period: int = Query(default=11),
    current_user: dict = Depends(require_teacher),
    db: sqlite3.Connection = Depends(get_db),
):
    """Return the teacher's instructional periods for a date with candidate substitutes and warnings."""
    target_date = _parse_iso_date(date)
    date_str = _validate_leave_working_day(db, target_date, current_user["id"])
    ctx = _resolve_date_context(db, target_date)
    day_of_week = ctx["effective_dow"]
    sat_mode = ctx["sat_mode"]
    settings = dict(_ensure_engine_settings_row(db))

    slots = db.execute(
        """
        SELECT id, period_number, grade, section, subject, COALESCE(is_cep, 0) AS is_cep
        FROM master_timetable_slots
        WHERE teacher_id = ? AND day_of_week = ? AND is_instructional = 1
          AND period_number BETWEEN ? AND ?
        ORDER BY period_number ASC;
        """,
        (current_user["id"], day_of_week, start_period, end_period),
    ).fetchall()

    result = []
    for slot in slots:
        slot_is_cep = _compute_is_cep(slot["period_number"], slot["grade"], slot["section"], slot["is_cep"]) == 1
        if sat_mode == "CEP_ONLY" and (slot["period_number"] > 9 or not slot_is_cep):
            continue

        candidates = _evaluate_candidates_for_slot(
            db=db,
            sub_date=date_str,
            day_of_week=day_of_week,
            period_number=slot["period_number"],
            absent_teacher_id=current_user["id"],
            grade=slot["grade"],
            section=slot["section"],
            settings=settings,
            sat_mode=sat_mode,
            is_cep_slot=slot_is_cep,
            subject=slot["subject"],
            include_over_cap=True,
        )
        # Keep only warnings relevant to choosing a proposed sub
        options = [
            {
                "teacher_id": c["teacher_id"],
                "full_name": c["full_name"],
                "is_cep_qualified": c["is_cep_qualified"],
                "weekly_sub_count": c["weekly_sub_count"],
                "is_over_cap": c["is_over_cap"],
                "warnings": [t for t in c["tags"] if "Cap Reached" in t or "Consecutive" in t or "Non-CEP" in t],
            }
            for c in candidates
        ]
        result.append(
            {
                "master_slot_id": slot["id"],
                "period_number": slot["period_number"],
                "grade": slot["grade"],
                "section": slot["section"],
                "subject": slot["subject"],
                "is_cep": slot_is_cep,
                "candidates": options,
            }
        )

    return {"date": date_str, "periods": result}

@app.post("/api/leaves", status_code=status.HTTP_201_CREATED)
def create_leave_request(
    payload: LeaveCreate,
    current_user: dict = Depends(require_teacher),
    db: sqlite3.Connection = Depends(get_db),
):
    """Submit a new planned leave request for the authenticated teacher."""
    try:
        target_date = dt_date.fromisoformat(payload.leave_date.strip())
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid leave_date format. Expected YYYY-MM-DD.",
        ) from exc

    date_str = _validate_leave_working_day(db, target_date, current_user["id"])
    sp, ep = _resolve_leave_period_range(
        payload.leave_type, payload.start_period, payload.end_period
    )
    if not (1 <= sp <= ep <= 11):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid period range: start_period and end_period must satisfy 1 <= start_period <= end_period <= 11.",
        )

    existing = db.execute(
        """
        SELECT id FROM leave_requests
        WHERE teacher_id = ?
          AND start_date = ?
          AND status IN ('PENDING', 'PENDING_APPROVAL', 'APPROVED', 'AUTO_ACTIVE')
          AND COALESCE(start_period, 1) <= ?
          AND ? <= COALESCE(end_period, 11);
        """,
        (current_user["id"], date_str, ep, sp),
    ).fetchone()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="You already have a pending or active leave request overlapping this date and period range.",
        )

    cleaned_reason = (payload.reason or "").strip() or None
    if cleaned_reason and len(cleaned_reason) > 300:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reason must be 300 characters or fewer.",
        )

    scope = (
        "FULL_DAY"
        if payload.leave_type in ("FULL_DAY", "PLANNED") or (sp == 1 and ep == 11)
        else "SPECIFIC_PERIODS"
    )
    created_at = datetime.now(timezone.utc).isoformat()
    range_label = _format_leave_range_label(payload.leave_type, sp, ep)

    cursor = db.execute(
        """
        INSERT INTO leave_requests (
            teacher_id,
            leave_type,
            scope,
            start_date,
            end_date,
            start_period,
            end_period,
            reason,
            status,
            admin_acknowledged,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', 0, ?);
        """,
        (
            current_user["id"],
            payload.leave_type,
            scope,
            date_str,
            date_str,
            sp,
            ep,
            cleaned_reason,
            created_at,
        ),
    )
    
    leave_id = cursor.lastrowid
    if payload.proposed_subs:
        ctx = _resolve_date_context(db, target_date)
        dow = ctx["effective_dow"]
        slots_by_period = {
            r["period_number"]: r["id"]
            for r in db.execute(
                "SELECT id, period_number FROM master_timetable_slots WHERE teacher_id = ? AND day_of_week = ? AND is_instructional = 1;",
                (current_user["id"], dow),
            ).fetchall()
        }
        for item in payload.proposed_subs:
            if item.recommended_teacher_id is None:
                continue
            slot_id = slots_by_period.get(item.period_number)
            if slot_id is not None and sp <= item.period_number <= ep:
                db.execute(
                    """
                    INSERT INTO leave_period_items (leave_request_id, leave_date, period_number, master_slot_id, recommended_teacher_id)
                    VALUES (?, ?, ?, ?, ?);
                    """,
                    (leave_id, date_str, item.period_number, slot_id, item.recommended_teacher_id),
                )
    
    notify_all_admins(
        db=db,
        title="New Leave Request",
        message=f"{current_user['name']} submitted a {range_label} leave request for {date_str}.",
        notif_type="LEAVE_SUBMITTED",
    )
    db.commit()

    created = db.execute(
        "SELECT * FROM leave_requests WHERE id = ?;",
        (cursor.lastrowid,),
    ).fetchone()
    return _serialize_leave_with_proposed(db, created)


@app.post("/api/leaves/unplanned", status_code=status.HTTP_201_CREATED)
def create_unplanned_leave(
    payload: LeaveCreate,
    current_user: dict = Depends(require_teacher),
    db: sqlite3.Connection = Depends(get_db),
):
    """Submit an urgent unplanned leave notice (auto-active immediately, triggers engine & admin alert)."""
    try:
        target_date = dt_date.fromisoformat(payload.leave_date.strip())
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid leave_date format. Expected YYYY-MM-DD.",
        ) from exc

    date_str = _validate_leave_working_day(db, target_date, current_user["id"])
    sp, ep = _resolve_leave_period_range(
        payload.leave_type, payload.start_period, payload.end_period
    )
    if not (1 <= sp <= ep <= 11):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid period range: start_period and end_period must satisfy 1 <= start_period <= end_period <= 11.",
        )

    existing_active = db.execute(
        """
        SELECT id FROM leave_requests
        WHERE teacher_id = ?
          AND start_date = ?
          AND status IN ('APPROVED', 'AUTO_ACTIVE')
          AND COALESCE(start_period, 1) <= ?
          AND ? <= COALESCE(end_period, 11);
        """,
        (current_user["id"], date_str, ep, sp),
    ).fetchone()
    if existing_active is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="You already have an approved or active leave covering this date and period range.",
        )

    cleaned_reason = (payload.reason or "").strip() or None
    if cleaned_reason and len(cleaned_reason) > 300:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reason must be 300 characters or fewer.",
        )

    scope = (
        "FULL_DAY"
        if payload.leave_type in ("FULL_DAY", "PLANNED") or (sp == 1 and ep == 11)
        else "SPECIFIC_PERIODS"
    )
    created_at = datetime.now(timezone.utc).isoformat()
    range_label = _format_leave_range_label(payload.leave_type, sp, ep)

    # Supersede any overlapping PENDING planned leave so unplanned leave activates cleanly
    db.execute(
        """
        UPDATE leave_requests
        SET status = 'SUPERSEDED',
            admin_remarks = 'Superseded by teacher''s unplanned leave',
            reviewed_at = ?
        WHERE teacher_id = ?
          AND start_date = ?
          AND status IN ('PENDING', 'PENDING_APPROVAL')
          AND COALESCE(start_period, 1) <= ?
          AND ? <= COALESCE(end_period, 11);
        """,
        (created_at, current_user["id"], date_str, ep, sp),
    )

    cursor = db.execute(
        """
        INSERT INTO leave_requests (
            teacher_id,
            leave_type,
            scope,
            start_date,
            end_date,
            start_period,
            end_period,
            reason,
            status,
            is_unplanned,
            admin_acknowledged,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'AUTO_ACTIVE', 1, 0, ?);
        """,
        (
            current_user["id"],
            payload.leave_type,
            scope,
            date_str,
            date_str,
            sp,
            ep,
            cleaned_reason,
            created_at,
        ),
    )
    leave_id = cursor.lastrowid
    db.commit()

    generated = generate_substitutions_for_leave(db, leave_id)

    reason_suffix = f" Reason: {cleaned_reason}" if cleaned_reason else ""
    notify_all_admins(
        db=db,
        title="Urgent: Unplanned Leave Notice",
        message=(
            f"{current_user['name']} filed an unplanned {range_label} leave "
            f"for {date_str}.{reason_suffix}"
        ),
        notif_type="UNPLANNED_LEAVE",
    )
    db.commit()

    created = db.execute(
        "SELECT * FROM leave_requests WHERE id = ?;",
        (leave_id,),
    ).fetchone()
    result = _serialize_leave_row(created)
    result["generated_count"] = len(generated)
    return result


@app.get("/api/leaves/my")
def get_my_leaves(
    current_user: dict = Depends(require_teacher),
    db: sqlite3.Connection = Depends(get_db),
):
    """Return all leave requests submitted by the authenticated teacher."""
    rows = db.execute(
        """
        SELECT *
        FROM leave_requests
        WHERE teacher_id = ?
        ORDER BY start_date DESC, id DESC;
        """,
        (current_user["id"],),
    ).fetchall()
    return [_serialize_leave_with_proposed(db, row) for row in rows]


@app.get("/api/leaves")
def list_all_leaves(
    leave_status: str | None = Query(default=None, alias="status"),
    current_user: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    """Return leave requests joined with teacher details, optionally filtered by status."""
    base_query = """
        SELECT
            lr.*,
            u.full_name AS teacher_name,
            u.email AS teacher_email
        FROM leave_requests lr
        JOIN users u ON u.id = lr.teacher_id
    """
    params: list = []

    if leave_status is not None:
        normalized = leave_status.strip().upper()
        if normalized not in ("PENDING", "APPROVED", "REJECTED", "AUTO_ACTIVE", "ALL"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="status must be PENDING, APPROVED, REJECTED, AUTO_ACTIVE, or ALL.",
            )
        if normalized != "ALL":
            base_query += " WHERE lr.status = ?"
            params.append(normalized)

    base_query += " ORDER BY lr.start_date DESC, lr.id DESC;"
    rows = db.execute(base_query, params).fetchall()
    return [_serialize_leave_with_proposed(db, row) for row in rows]


@app.patch("/api/leaves/{leave_id}/review")
def review_leave_request(
    leave_id: int,
    payload: LeaveReviewRequest,
    current_user: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    """Approve or reject a pending leave request with optional admin remarks."""
    existing = db.execute(
        "SELECT * FROM leave_requests WHERE id = ?;",
        (leave_id,),
    ).fetchone()
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Record not found",
        )

    if existing["status"] not in ("PENDING", "PENDING_APPROVAL"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Leave request is already {existing['status']} and cannot be reviewed.",
        )

    cleaned_remarks = (payload.admin_remarks or "").strip() or None
    reviewed_at = datetime.now(timezone.utc).isoformat()

    db.execute(
        """
        UPDATE leave_requests
        SET status = ?,
            admin_remarks = ?,
            reviewed_by = ?,
            reviewed_at = ?,
            admin_acknowledged = 1
        WHERE id = ?;
        """,
        (
            payload.status,
            cleaned_remarks,
            current_user["id"],
            reviewed_at,
            leave_id,
        ),
    )
    db.commit()

    if payload.status == "APPROVED":
        generate_substitutions_for_leave(db, leave_id)

    decision_label = "Approved" if payload.status == "APPROVED" else "Rejected"
    remark_suffix = f" Remarks: {cleaned_remarks}" if cleaned_remarks else ""
    create_notification(
        db=db,
        user_id=existing["teacher_id"],
        title=f"Leave Request {decision_label}",
        message=f"Your leave request for {existing['start_date']} was {decision_label.lower()}.{remark_suffix}",
        notif_type="LEAVE_DECISION",
    )
    db.commit()

    updated = db.execute(
        """
        SELECT
            lr.*,
            u.full_name AS teacher_name,
            u.email AS teacher_email
        FROM leave_requests lr
        JOIN users u ON u.id = lr.teacher_id
        WHERE lr.id = ?;
        """,
        (leave_id,),
    ).fetchone()
    return _serialize_leave_with_proposed(db, updated)


@app.patch("/api/leaves/{leave_id}/ack")
def toggle_leave_audit_ack(
    leave_id: int,
    current_user: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    """Toggle post-facto Admin audit acknowledgement on a leave request."""
    existing = db.execute(
        "SELECT * FROM leave_requests WHERE id = ?;",
        (leave_id,),
    ).fetchone()
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Record not found",
        )

    new_ack = 0 if existing["admin_acknowledged"] == 1 else 1
    if new_ack == 1:
        db.execute(
            """
            UPDATE leave_requests
            SET admin_acknowledged = 1,
                admin_acknowledged_at = CURRENT_TIMESTAMP
            WHERE id = ?;
            """,
            (leave_id,),
        )
    else:
        db.execute(
            """
            UPDATE leave_requests
            SET admin_acknowledged = 0,
                admin_acknowledged_at = NULL
            WHERE id = ?;
            """,
            (leave_id,),
        )
    db.commit()

    updated = db.execute(
        """
        SELECT
            lr.*,
            u.full_name AS teacher_name,
            u.email AS teacher_email
        FROM leave_requests lr
        JOIN users u ON u.id = lr.teacher_id
        WHERE lr.id = ?;
        """,
        (leave_id,),
    ).fetchone()
    return _serialize_leave_with_proposed(db, updated)


@app.post("/api/class-requests", status_code=status.HTTP_201_CREATED)
def create_class_request(
    payload: ClassRequestCreate,
    current_user: dict = Depends(require_teacher),
    db: sqlite3.Connection = Depends(get_db),
):
    """Submit a standing/open extra-class request for the authenticated teacher."""
    grade = payload.grade.strip()
    section = payload.section.strip()
    subject = payload.subject.strip()
    if not grade or not section or not subject:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="grade, section, and subject are required.",
        )

    cleaned_reason = (payload.reason or "").strip() or None
    if cleaned_reason and len(cleaned_reason) > 300:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reason must be 300 characters or fewer.",
        )

    dup_req = db.execute(
        """
        SELECT id FROM class_requests
        WHERE teacher_id = ?
          AND LOWER(grade) = LOWER(?)
          AND LOWER(section) = LOWER(?)
          AND LOWER(subject) = LOWER(?)
          AND status = 'OPEN';
        """,
        (current_user["id"], grade, section, subject),
    ).fetchone()
    if dup_req is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You already have an OPEN class request for this grade, section, and subject.",
        )

    created_at = datetime.now(timezone.utc).isoformat()
    cursor = db.execute(
        """
        INSERT INTO class_requests (
            teacher_id,
            grade,
            section,
            subject,
            reason,
            status,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, 'OPEN', ?);
        """,
        (
            current_user["id"],
            grade,
            section,
            subject,
            cleaned_reason,
            created_at,
        ),
    )
    notify_all_admins(
        db=db,
        title="New Class Request",
        message=f"{current_user['name']} opened a class request for {grade} {section} ({subject}).",
        notif_type="CLASS_REQUEST_OPENED",
    )
    db.commit()

    created = db.execute(
        "SELECT * FROM class_requests WHERE id = ?;",
        (cursor.lastrowid,),
    ).fetchone()
    return dict(created)


@app.get("/api/class-requests/my")
def get_my_class_requests(
    current_user: dict = Depends(require_teacher),
    db: sqlite3.Connection = Depends(get_db),
):
    """Return all class requests for the authenticated teacher (OPEN first, then newest)."""
    rows = db.execute(
        """
        SELECT *
        FROM class_requests
        WHERE teacher_id = ?
        ORDER BY CASE WHEN status = 'OPEN' THEN 0 ELSE 1 END ASC,
                 created_at DESC,
                 id DESC;
        """,
        (current_user["id"],),
    ).fetchall()
    return [dict(row) for row in rows]


@app.get("/api/class-requests")
def list_all_class_requests(
    request_status: str = Query(default="OPEN", alias="status"),
    current_user: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    """Return class requests joined with teacher details, defaulting to OPEN."""
    normalized = request_status.strip().upper()
    if normalized not in ("OPEN", "CLOSED", "ALL"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="status must be OPEN, CLOSED, or ALL.",
        )

    base_query = """
        SELECT
            cr.*,
            u.full_name AS teacher_name,
            u.email AS teacher_email
        FROM class_requests cr
        JOIN users u ON u.id = cr.teacher_id
    """
    params: list = []

    if normalized != "ALL":
        base_query += " WHERE cr.status = ?"
        params.append(normalized)

    base_query += (
        " ORDER BY CASE WHEN cr.status = 'OPEN' THEN 0 ELSE 1 END ASC,"
        " cr.created_at DESC, cr.id DESC;"
    )
    rows = db.execute(base_query, params).fetchall()
    return [dict(row) for row in rows]


@app.patch("/api/class-requests/{request_id}/close")
def close_class_request(
    request_id: int,
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    """Close an OPEN class request (allowed for the owning teacher or an admin)."""
    existing = db.execute(
        "SELECT * FROM class_requests WHERE id = ?;",
        (request_id,),
    ).fetchone()
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Record not found",
        )

    is_owner = existing["teacher_id"] == current_user["id"]
    is_admin = current_user["role"] == "ADMIN"
    if not is_owner and not is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to close this class request.",
        )

    if existing["status"] != "OPEN":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Class request is already closed.",
        )

    closed_at = datetime.now(timezone.utc).isoformat()
    db.execute(
        """
        UPDATE class_requests
        SET status = 'CLOSED',
            closed_at = ?
        WHERE id = ?;
        """,
        (closed_at, request_id),
    )
    if is_admin:
        create_notification(
            db=db,
            user_id=existing["teacher_id"],
            title="Class Request Closed",
            message=(
                f"Your class request for {existing['grade']} {existing['section']} "
                f"({existing['subject']}) was closed by an administrator."
            ),
            notif_type="CLASS_REQUEST_CLOSED",
        )
    db.commit()

    updated = db.execute(
        """
        SELECT
            cr.*,
            u.full_name AS teacher_name,
            u.email AS teacher_email
        FROM class_requests cr
        JOIN users u ON u.id = cr.teacher_id
        WHERE cr.id = ?;
        """,
        (request_id,),
    ).fetchone()
    return dict(updated)


def _ensure_engine_settings_row(db: sqlite3.Connection) -> sqlite3.Row:
    """Fetch row id=1 from engine_settings, inserting defaults if missing."""
    row = db.execute("SELECT * FROM engine_settings WHERE id = 1;").fetchone()
    if row is None:
        db.execute(
            """
            INSERT INTO engine_settings (
                id,
                w_exact_class,
                w_same_grade,
                w_weekly_penalty,
                max_consecutive_periods,
                max_weekly_subs
            )
            VALUES (1, 100, 50, 20, 3, 6);
            """
        )
        db.commit()
        row = db.execute("SELECT * FROM engine_settings WHERE id = 1;").fetchone()
    return row


@app.get("/api/engine-settings")
def get_engine_settings(
    current_user: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    """Return the global substitution engine scoring weights and workload caps."""
    row = _ensure_engine_settings_row(db)
    return dict(row)


@app.put("/api/engine-settings")
def update_engine_settings(
    payload: EngineSettingsUpdate,
    current_user: dict = Depends(require_super_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    """Validate and update the global substitution engine settings (id=1)."""
    if payload.w_exact_class < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="w_exact_class must be 0 or greater.",
        )
    if payload.w_same_grade < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="w_same_grade must be 0 or greater.",
        )
    if payload.w_weekly_penalty < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="w_weekly_penalty must be 0 or greater.",
        )
    if payload.max_consecutive_periods < 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="max_consecutive_periods must be at least 1.",
        )
    if payload.max_weekly_subs < 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="max_weekly_subs must be at least 1.",
        )

    db.execute(
        """
        INSERT INTO engine_settings (
            id,
            w_exact_class,
            w_same_grade,
            w_weekly_penalty,
            max_consecutive_periods,
            max_weekly_subs
        )
        VALUES (1, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            w_exact_class = excluded.w_exact_class,
            w_same_grade = excluded.w_same_grade,
            w_weekly_penalty = excluded.w_weekly_penalty,
            max_consecutive_periods = excluded.max_consecutive_periods,
            max_weekly_subs = excluded.max_weekly_subs;
        """,
        (
            payload.w_exact_class,
            payload.w_same_grade,
            payload.w_weekly_penalty,
            payload.max_consecutive_periods,
            payload.max_weekly_subs,
        ),
    )
    db.commit()

    updated = db.execute("SELECT * FROM engine_settings WHERE id = 1;").fetchone()
    return dict(updated)


def _get_week_bounds(target_date: dt_date) -> tuple[str, str]:
    """Return (monday_iso, friday_iso) for the calendar week of target_date."""
    monday = target_date - timedelta(days=target_date.weekday())
    friday = monday + timedelta(days=4)
    return monday.isoformat(), friday.isoformat()


def _would_exceed_consecutive(
    busy_periods: set[int], candidate_period: int, max_consecutive: int
) -> bool:
    """Return True if adding candidate_period creates a streak > max_consecutive."""
    combined = busy_periods | {candidate_period}
    streak = 1
    p = candidate_period - 1
    while p in combined:
        streak += 1
        p -= 1
    p = candidate_period + 1
    while p in combined:
        streak += 1
        p += 1
    return streak > max_consecutive


def _allowed_periods_for_leave_type(leave_type: str) -> set[int]:
    if leave_type == "HALF_DAY_MORNING":
        return {1, 2, 3, 4, 5}
    if leave_type == "HALF_DAY_AFTERNOON":
        return {6, 7, 8, 9, 10, 11}
    return set(range(1, 12))


def _evaluate_candidates_for_slot(
    db: sqlite3.Connection,
    sub_date: str,
    day_of_week: int,
    period_number: int,
    absent_teacher_id: int,
    grade: str,
    section: str,
    settings: dict,
    exclude_sub_id: int | None = None,
    sat_mode: str | None = None,
    is_cep_slot: bool = False,
    subject: str = "",
    include_over_cap: bool = False,
) -> list[dict]:
    """Return ranked eligible substitute candidates for a single slot."""
    target_date = dt_date.fromisoformat(sub_date)
    week_start, week_end = _get_week_bounds(target_date)

    teachers = db.execute(
        """
        SELECT id, full_name, email, COALESCE(is_cep_qualified, 0) AS is_cep_qualified
        FROM users
        WHERE role = 'TEACHER'
        ORDER BY id ASC;
        """
    ).fetchall()

    leave_periods_by_teacher: dict[int, set[int]] = {}
    for row in db.execute(
        """
        SELECT teacher_id, leave_type, start_period, end_period
        FROM leave_requests
        WHERE start_date = ? AND status IN ('APPROVED', 'AUTO_ACTIVE');
        """,
        (sub_date,),
    ).fetchall():
        leave_periods_by_teacher.setdefault(row["teacher_id"], set()).update(
            _periods_for_leave_row(row)
        )

    teacher_regular_periods: dict[int, set[int]] = {}
    teacher_classes: dict[int, set[tuple[str, str]]] = {}
    teacher_grades: dict[int, set[str]] = {}

    for row in db.execute(
        """
        SELECT teacher_id, day_of_week, period_number, grade, section
        FROM master_timetable_slots;
        """
    ).fetchall():
        t_id = row["teacher_id"]
        if row["day_of_week"] == day_of_week:
            teacher_regular_periods.setdefault(t_id, set()).add(row["period_number"])
        g_norm = row["grade"].strip().lower()
        s_norm = row["section"].strip().lower()
        teacher_classes.setdefault(t_id, set()).add((g_norm, s_norm))
        teacher_grades.setdefault(t_id, set()).add(g_norm)

    target_class = (grade.strip().lower(), section.strip().lower())
    target_grade = grade.strip().lower()

    # Map teacher_id -> earliest created_at for matching OPEN class request (grade + section only)
    teacher_open_req_at: dict[int, str] = {}
    for row in db.execute(
        """
        SELECT teacher_id, grade, section, created_at
        FROM class_requests
        WHERE status = 'OPEN'
        ORDER BY created_at ASC, id ASC;
        """
    ).fetchall():
        r_grade = row["grade"].strip().lower()
        r_section = row["section"].strip().lower()
        if (r_grade, r_section) != target_class:
            continue
        t_id = row["teacher_id"]
        if t_id not in teacher_open_req_at:
            teacher_open_req_at[t_id] = row["created_at"]

    teacher_sub_periods_today: dict[int, set[int]] = {}
    today_subs_query = """
        SELECT id, substitute_teacher_id, period_number
        FROM substitutions
        WHERE sub_date = ?
          AND status IN ('ASSIGNED', 'ACKNOWLEDGED')
          AND substitute_teacher_id IS NOT NULL
    """
    today_params: list = [sub_date]
    if exclude_sub_id is not None:
        today_subs_query += " AND id != ?"
        today_params.append(exclude_sub_id)

    for row in db.execute(today_subs_query, today_params).fetchall():
        teacher_sub_periods_today.setdefault(
            row["substitute_teacher_id"], set()
        ).add(row["period_number"])

    weekly_counts: dict[int, int] = {}
    weekly_query = """
        SELECT substitute_teacher_id, COUNT(*) AS cnt
        FROM substitutions
        WHERE status IN ('ASSIGNED', 'ACKNOWLEDGED')
          AND COALESCE(is_class_request, 0) = 0
          AND substitute_teacher_id IS NOT NULL
          AND sub_date BETWEEN ? AND ?
    """
    weekly_params: list = [week_start, week_end]
    if exclude_sub_id is not None:
        weekly_query += " AND id != ?"
        weekly_params.append(exclude_sub_id)
    weekly_query += " GROUP BY substitute_teacher_id;"

    for row in db.execute(weekly_query, weekly_params).fetchall():
        weekly_counts[row["substitute_teacher_id"]] = row["cnt"]

    candidates: list[dict] = []
    for t in teachers:
        t_id = t["id"]
        is_cep_qual = t["is_cep_qualified"] == 1

        if sat_mode == "CEP_ONLY" and not is_cep_qual:
            continue
        if t_id == absent_teacher_id:
            continue
        if period_number in leave_periods_by_teacher.get(t_id, set()):
            continue

        regular_today = teacher_regular_periods.get(t_id, set())
        subs_today = teacher_sub_periods_today.get(t_id, set())
        if period_number in regular_today or period_number in subs_today:
            continue

        weekly_count = weekly_counts.get(t_id, 0)
        over_weekly = weekly_count >= settings["max_weekly_subs"]

        busy_today = regular_today | subs_today
        over_consecutive = _would_exceed_consecutive(
            busy_today, period_number, settings["max_consecutive_periods"]
        )
        is_over_cap = over_weekly or over_consecutive

        if not include_over_cap and is_over_cap:
            continue

        score = 0
        tags: list[str] = []

        if target_class in teacher_classes.get(t_id, set()):
            score += settings["w_exact_class"]
            tags.append(f"Exact Class (+{settings['w_exact_class']})")
        elif target_grade in teacher_grades.get(t_id, set()):
            score += settings["w_same_grade"]
            tags.append(f"Same Grade (+{settings['w_same_grade']})")

        open_req_at = teacher_open_req_at.get(t_id)
        has_class_request = open_req_at is not None
        if has_class_request:
            score += 150
            tags.append("Open Class Request (+150)")

        penalty = weekly_count * settings["w_weekly_penalty"]
        score -= penalty
        if penalty > 0:
            tags.append(f"Weekly Load (-{penalty})")

        if is_cep_slot or sat_mode == "CEP_ONLY":
            if is_cep_qual:
                tags.append("[CEP Qualified]")
            else:
                tags.append("[Emergency Non-CEP Fallback]")

        if over_weekly:
            tags.append(
                f"[Weekly Cap Reached: {weekly_count}/{settings['max_weekly_subs']}]"
            )
        if over_consecutive:
            tags.append(
                f"[Consecutive Limit: {settings['max_consecutive_periods']}+]"
            )

        if not tags:
            tags.append("Available Teacher (0)")

        candidates.append(
            {
                "teacher_id": t_id,
                "full_name": t["full_name"],
                "email": t["email"],
                "is_cep_qualified": is_cep_qual,
                "is_over_cap": is_over_cap,
                "has_class_request": has_class_request,
                "class_request_created_at": open_req_at,
                "score": score,
                "weekly_sub_count": weekly_count,
                "tags": tags,
                "score_breakdown": f"{', '.join(tags)} = {score} pts",
            }
        )

    if is_cep_slot and sat_mode != "CEP_ONLY":
        candidates.sort(
            key=lambda c: (
                c["is_over_cap"],
                not c["is_cep_qualified"],
                not c["has_class_request"],
                c["class_request_created_at"] or "9999-12-31T23:59:59Z",
                -c["score"],
                c["weekly_sub_count"],
                c["teacher_id"],
            )
        )
    else:
        candidates.sort(
            key=lambda c: (
                c["is_over_cap"],
                not c["has_class_request"],
                c["class_request_created_at"] or "9999-12-31T23:59:59Z",
                -c["score"],
                c["weekly_sub_count"],
                c["teacher_id"],
            )
        )
    return candidates


def _unlock_absent_published_substitutions(
    db: sqlite3.Connection, sub_date: str
) -> list[int]:
    """Unlock any published/manual substitution whose assigned substitute is now absent for that period."""
    leave_periods_by_teacher: dict[int, set[int]] = {}
    for lr in db.execute(
        """
        SELECT teacher_id, leave_type, start_period, end_period
        FROM leave_requests
        WHERE start_date = ? AND status IN ('APPROVED', 'AUTO_ACTIVE');
        """,
        (sub_date,),
    ).fetchall():
        leave_periods_by_teacher.setdefault(lr["teacher_id"], set()).update(
            _periods_for_leave_row(lr)
        )

    locked_subs = db.execute(
        """
        SELECT id, leave_id, substitute_teacher_id, period_number
        FROM substitutions
        WHERE sub_date = ?
          AND substitute_teacher_id IS NOT NULL
          AND status IN ('ASSIGNED', 'ACKNOWLEDGED')
          AND (COALESCE(is_published, 0) = 1 OR is_manual_override = 1);
        """,
        (sub_date,),
    ).fetchall()

    affected_leave_ids: list[int] = []
    for s in locked_subs:
        if s["period_number"] in leave_periods_by_teacher.get(
            s["substitute_teacher_id"], set()
        ):
            db.execute(
                """
                UPDATE substitutions
                SET is_published = 0,
                    published_at = NULL,
                    is_manual_override = 0,
                    acknowledged_at = NULL
                WHERE id = ?;
                """,
                (s["id"],),
            )
            if s["leave_id"] not in affected_leave_ids:
                affected_leave_ids.append(s["leave_id"])

    if affected_leave_ids:
        db.commit()
    return affected_leave_ids


def generate_substitutions_for_leave(
    db: sqlite3.Connection, leave_id: int, _skip_unlock: bool = False
) -> list[dict]:
    """Generate or re-evaluate substitutions for all affected instructional slots of an approved leave."""
    leave = db.execute(
        "SELECT * FROM leave_requests WHERE id = ?;",
        (leave_id,),
    ).fetchone()
    if leave is None or leave["status"] not in ("APPROVED", "AUTO_ACTIVE"):
        return []

    sub_date = leave["start_date"]
    target_date = dt_date.fromisoformat(sub_date)
    ctx = _resolve_date_context(db, target_date)
    if not ctx["is_working_day"]:
        return []

    if not _skip_unlock:
        unlocked_leaves = _unlock_absent_published_substitutions(db, sub_date)
        for other_leave_id in unlocked_leaves:
            if other_leave_id != leave_id:
                generate_substitutions_for_leave(db, other_leave_id, _skip_unlock=True)

    day_of_week = ctx["effective_dow"]
    sat_mode = ctx["sat_mode"]
    settings = dict(_ensure_engine_settings_row(db))
    allowed_periods = _periods_for_leave_row(leave)

    affected_slots = db.execute(
        """
        SELECT id, period_number, grade, section, subject, COALESCE(is_cep, 0) AS is_cep
        FROM master_timetable_slots
        WHERE teacher_id = ?
          AND day_of_week = ?
          AND is_instructional = 1
        ORDER BY period_number ASC;
        """,
        (leave["teacher_id"], day_of_week),
    ).fetchall()

    now_iso = datetime.now(timezone.utc).isoformat()

    for slot in affected_slots:
        if slot["period_number"] not in allowed_periods:
            continue

        slot_is_cep = (
            _compute_is_cep(
                slot["period_number"], slot["grade"], slot["section"], slot["is_cep"]
            )
            == 1
        )
        if sat_mode == "CEP_ONLY":
            if slot["period_number"] > 9 or not slot_is_cep:
                continue

        existing = db.execute(
            """
            SELECT id, is_manual_override, COALESCE(is_published, 0) AS is_published
            FROM substitutions
            WHERE sub_date = ? AND master_slot_id = ?;
            """,
            (sub_date, slot["id"]),
        ).fetchone()

        if existing is not None and (
            existing["is_manual_override"] == 1 or existing["is_published"] == 1
        ):
            continue

        existing_id = existing["id"] if existing is not None else None

        proposed_row = db.execute(
            """
            SELECT recommended_teacher_id
            FROM leave_period_items
            WHERE leave_request_id = ? AND master_slot_id = ? AND recommended_teacher_id IS NOT NULL
            LIMIT 1;
            """,
            (leave_id, slot["id"]),
        ).fetchone()

        proposed_fallback_note = ""
        assigned_via_proposed = False
        if proposed_row is not None:
            proposed_tid = proposed_row["recommended_teacher_id"]
            check = _evaluate_proposed_teacher(
                db=db,
                sub_date=sub_date,
                day_of_week=day_of_week,
                period_number=slot["period_number"],
                absent_teacher_id=leave["teacher_id"],
                proposed_teacher_id=proposed_tid,
                grade=slot["grade"],
                section=slot["section"],
                sat_mode=sat_mode,
                slot_is_cep=slot_is_cep,
                settings=settings,
                exclude_sub_id=existing_id,
            )
            if check["available"]:
                sub_teacher_id = proposed_tid
                sub_status = "ASSIGNED"
                sub_score = None
                warn_str = (
                    f" [⚠ {'; '.join(check['warnings'])}]"
                    if check["warnings"]
                    else ""
                )
                sub_breakdown = f"Teacher-Proposed Sub (Overrides Auto-Engine){warn_str}"
                sub_is_class_request = 0
                assigned_via_proposed = True
            else:
                proposed_fallback_note = (
                    f" [Proposed sub {check['name']} unavailable: "
                    f"{'; '.join(check['warnings'])}]"
                )

        if not assigned_via_proposed:
            candidates = _evaluate_candidates_for_slot(
                db=db,
                sub_date=sub_date,
                day_of_week=day_of_week,
                period_number=slot["period_number"],
                absent_teacher_id=leave["teacher_id"],
                grade=slot["grade"],
                section=slot["section"],
                settings=settings,
                exclude_sub_id=existing_id,
                sat_mode=sat_mode,
                is_cep_slot=slot_is_cep,
                subject=slot["subject"],
            )

            if candidates:
                best = candidates[0]
                sub_teacher_id = best["teacher_id"]
                sub_status = "ASSIGNED"
                sub_score = best["score"]
                sub_breakdown = best["score_breakdown"] + proposed_fallback_note
                sub_is_class_request = 1 if best["has_class_request"] else 0
            else:
                sub_teacher_id = None
                sub_status = "UNCOVERED"
                sub_score = None
                sub_breakdown = (
                    "No free CEP-qualified faculty on campus"
                    if sat_mode == "CEP_ONLY"
                    else "No eligible teachers available within workload limits"
                ) + proposed_fallback_note
                sub_is_class_request = 0

        db.execute(
            """
            INSERT INTO substitutions (
                leave_id,
                master_slot_id,
                sub_date,
                period_number,
                absent_teacher_id,
                substitute_teacher_id,
                grade,
                section,
                subject,
                status,
                score,
                score_breakdown,
                is_manual_override,
                is_class_request,
                is_published,
                published_at,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 0, NULL, ?, ?)
            ON CONFLICT(sub_date, master_slot_id) DO UPDATE SET
                leave_id = excluded.leave_id,
                absent_teacher_id = excluded.absent_teacher_id,
                substitute_teacher_id = excluded.substitute_teacher_id,
                grade = excluded.grade,
                section = excluded.section,
                subject = excluded.subject,
                status = excluded.status,
                score = excluded.score,
                score_breakdown = excluded.score_breakdown,
                is_manual_override = 0,
                is_class_request = excluded.is_class_request,
                is_published = 0,
                published_at = NULL,
                acknowledged_at = NULL,
                updated_at = excluded.updated_at;
            """,
            (
                leave_id,
                slot["id"],
                sub_date,
                slot["period_number"],
                leave["teacher_id"],
                sub_teacher_id,
                slot["grade"],
                slot["section"],
                slot["subject"],
                sub_status,
                sub_score,
                sub_breakdown,
                sub_is_class_request,
                now_iso,
                now_iso,
            ),
        )

    db.commit()

    rows = db.execute(
        """
        SELECT
            s.*,
            absent_u.full_name AS absent_teacher_name,
            sub_u.full_name AS substitute_teacher_name
        FROM substitutions s
        JOIN users absent_u ON absent_u.id = s.absent_teacher_id
        LEFT JOIN users sub_u ON sub_u.id = s.substitute_teacher_id
        WHERE s.leave_id = ?
        ORDER BY s.period_number ASC;
        """,
        (leave_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def _fetch_substitutions_for_date(db: sqlite3.Connection, date_str: str) -> list[dict]:
    rows = db.execute(
        """
        SELECT
            s.*,
            absent_u.full_name AS absent_teacher_name,
            absent_u.email AS absent_teacher_email,
            sub_u.full_name AS substitute_teacher_name,
            sub_u.email AS substitute_teacher_email
        FROM substitutions s
        JOIN users absent_u ON absent_u.id = s.absent_teacher_id
        LEFT JOIN users sub_u ON sub_u.id = s.substitute_teacher_id
        WHERE s.sub_date = ?
        ORDER BY s.period_number ASC, s.id ASC;
        """,
        (date_str,),
    ).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/substitutions/generate")
def generate_substitutions_for_date(
    payload: GenerateSubstitutionsRequest,
    current_user: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    """Generate or re-evaluate substitutions for all approved leaves on a date."""
    target_date = _parse_iso_date(payload.date)
    ctx = _resolve_date_context(db, target_date)
    date_str = ctx["date"]

    if not ctx["is_working_day"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot generate substitutions on a non-working day ({ctx['reason']}).",
        )

    _unlock_absent_published_substitutions(db, date_str)
    db.execute(
        "DELETE FROM substitutions WHERE sub_date = ? AND is_manual_override = 0 AND COALESCE(is_published, 0) = 0;",
        (date_str,),
    )
    db.commit()

    approved_leaves = db.execute(
        """
        SELECT id
        FROM leave_requests
        WHERE start_date = ? AND status IN ('APPROVED', 'AUTO_ACTIVE')
        ORDER BY id ASC;
        """,
        (date_str,),
    ).fetchall()

    for leave in approved_leaves:
        generate_substitutions_for_leave(db, leave["id"])

    items = _fetch_substitutions_for_date(db, date_str)
    return {
        "date": date_str,
        "generated_count": len(items),
        "substitutions": items,
    }


@app.get("/api/substitutions")
def list_substitutions(
    date: str | None = Query(default=None),
    current_user: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    """Return all substitution records for the given date (defaulting to today)."""
    target_date = _parse_iso_date(date) if date else dt_date.today()
    return _fetch_substitutions_for_date(db, target_date.isoformat())


@app.get("/api/substitutions/matrix")
def get_substitution_matrix(
    date: str | None = Query(default=None),
    current_user: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    """Return full faculty x 11-period (or 9-period on CEP_ONLY Sat) interactive matrix and daily roster."""
    target_date = _parse_iso_date(date) if date else dt_date.today()
    ctx = _resolve_date_context(db, target_date)
    date_str = ctx["date"]
    is_holiday = not ctx["is_working_day"]
    holiday_reason = ctx["reason"] if is_holiday else None
    effective_dow = ctx["effective_dow"]
    sat_mode = ctx["sat_mode"]
    periods_count = 9 if sat_mode == "CEP_ONLY" else 11

    if sat_mode == "CEP_ONLY":
        teachers = db.execute(
            """
            SELECT id, full_name, email, COALESCE(is_cep_qualified, 0) AS is_cep_qualified
            FROM users
            WHERE role = 'TEACHER' AND COALESCE(is_cep_qualified, 0) = 1
            ORDER BY full_name ASC, id ASC;
            """
        ).fetchall()
    else:
        teachers = db.execute(
            """
            SELECT id, full_name, email, COALESCE(is_cep_qualified, 0) AS is_cep_qualified
            FROM users
            WHERE role = 'TEACHER'
            ORDER BY full_name ASC, id ASC;
            """
        ).fetchall()

    leave_by_teacher: dict[int, str] = {}
    leave_periods_by_teacher: dict[int, set[int]] = {}
    for lr in db.execute(
        """
        SELECT teacher_id, leave_type, start_period, end_period
        FROM leave_requests
        WHERE start_date = ? AND status IN ('APPROVED', 'AUTO_ACTIVE');
        """,
        (date_str,),
    ).fetchall():
        leave_by_teacher[lr["teacher_id"]] = lr["leave_type"]
        leave_periods_by_teacher.setdefault(lr["teacher_id"], set()).update(
            _periods_for_leave_row(lr)
        )

    regular_by_teacher_period: dict[tuple[int, int], sqlite3.Row] = {}
    if not is_holiday and effective_dow is not None:
        for row in db.execute(
            """
            SELECT id, teacher_id, period_number, grade, section, subject, is_instructional, COALESCE(is_cep, 0) AS is_cep
            FROM master_timetable_slots
            WHERE day_of_week = ?;
            """,
            (effective_dow,),
        ).fetchall():
            if sat_mode == "CEP_ONLY":
                if row["period_number"] > 9 or _compute_is_cep(
                    row["period_number"], row["grade"], row["section"], row["is_cep"]
                ) != 1:
                    continue
            regular_by_teacher_period[(row["teacher_id"], row["period_number"])] = row

    roster = _fetch_substitutions_for_date(db, date_str)
    sub_by_absent_period: dict[tuple[int, int], dict] = {}
    sub_by_sub_period: dict[tuple[int, int], dict] = {}
    for sub in roster:
        sub_by_absent_period[(sub["absent_teacher_id"], sub["period_number"])] = sub
        if (
            sub["status"] in ("ASSIGNED", "ACKNOWLEDGED")
            and sub["substitute_teacher_id"] is not None
        ):
            sub_by_sub_period[(sub["substitute_teacher_id"], sub["period_number"])] = sub

    matrix_rows: list[dict] = []
    for t in teachers:
        t_id = t["id"]
        is_absent = t_id in leave_by_teacher
        leave_type = leave_by_teacher.get(t_id)
        periods: list[dict] = []

        for p in range(1, periods_count + 1):
            covering_sub = sub_by_sub_period.get((t_id, p))
            reg = regular_by_teacher_period.get((t_id, p))

            if covering_sub is not None:
                breakdown = covering_sub.get("score_breakdown") or ""
                periods.append(
                    {
                        "period_number": p,
                        "slot_type": "SUBSTITUTION",
                        "sub_id": covering_sub["id"],
                        "grade": covering_sub["grade"],
                        "section": covering_sub["section"],
                        "subject": covering_sub["subject"],
                        "absent_teacher_name": covering_sub["absent_teacher_name"],
                        "substitute_teacher_name": covering_sub["substitute_teacher_name"],
                        "score_breakdown": breakdown,
                        "sub_status": covering_sub["status"],
                        "is_manual_override": bool(covering_sub["is_manual_override"]),
                        "is_class_request": "Open Class Request" in breakdown,
                        "is_instructional": 1,
                    }
                )
            elif reg is not None:
                on_leave_period = p in leave_periods_by_teacher.get(t_id, set())
                absent_sub = sub_by_absent_period.get((t_id, p))
                if on_leave_period and (reg["is_instructional"] == 1 or absent_sub is not None):
                    if absent_sub is not None and absent_sub["status"] in (
                        "ASSIGNED",
                        "ACKNOWLEDGED",
                    ):
                        slot_type = "ABSENT_COVERED"
                    else:
                        slot_type = "ABSENT_UNCOVERED"
                    breakdown = (absent_sub.get("score_breakdown") if absent_sub else None) or ""
                    periods.append(
                        {
                            "period_number": p,
                            "slot_type": slot_type,
                            "sub_id": absent_sub["id"] if absent_sub else None,
                            "grade": reg["grade"],
                            "section": reg["section"],
                            "subject": reg["subject"],
                            "absent_teacher_name": t["full_name"],
                            "substitute_teacher_name": (
                                absent_sub["substitute_teacher_name"] if absent_sub else None
                            ),
                            "score_breakdown": breakdown,
                            "sub_status": absent_sub["status"] if absent_sub else None,
                            "is_manual_override": (
                                bool(absent_sub["is_manual_override"]) if absent_sub else False
                            ),
                            "is_class_request": "Open Class Request" in breakdown,
                            "is_instructional": reg["is_instructional"],
                        }
                    )
                else:
                    periods.append(
                        {
                            "period_number": p,
                            "slot_type": "REGULAR",
                            "sub_id": None,
                            "grade": reg["grade"],
                            "section": reg["section"],
                            "subject": reg["subject"],
                            "absent_teacher_name": None,
                            "substitute_teacher_name": None,
                            "score_breakdown": None,
                            "is_manual_override": False,
                            "is_class_request": False,
                            "is_instructional": reg["is_instructional"],
                        }
                    )
            else:
                periods.append(
                    {
                        "period_number": p,
                        "slot_type": "FREE",
                        "sub_id": None,
                        "grade": None,
                        "section": None,
                        "subject": None,
                        "absent_teacher_name": None,
                        "substitute_teacher_name": None,
                        "score_breakdown": None,
                        "is_manual_override": False,
                        "is_class_request": False,
                        "is_instructional": 0,
                    }
                )

        matrix_rows.append(
            {
                "teacher_id": t_id,
                "full_name": t["full_name"],
                "email": t["email"],
                "is_cep_qualified": t["is_cep_qualified"] == 1,
                "is_absent": is_absent,
                "leave_type": leave_type,
                "periods": periods,
            }
        )

    return {
        "date": date_str,
        "is_holiday": is_holiday,
        "holiday_reason": holiday_reason,
        "sat_mode": sat_mode,
        "periods_count": periods_count,
        "rows": matrix_rows,
        "roster": roster,
    }


@app.get("/api/substitutions/{sub_id}/candidates")
def get_substitution_candidates(
    sub_id: int,
    current_user: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    """Return ranked eligible substitute candidates for a specific substitution slot."""
    sub = db.execute(
        "SELECT * FROM substitutions WHERE id = ?;",
        (sub_id,),
    ).fetchone()
    if sub is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Record not found",
        )

    target_date = dt_date.fromisoformat(sub["sub_date"])
    ctx = _resolve_date_context(db, target_date)
    day_of_week = ctx["effective_dow"] or target_date.isoweekday()
    sat_mode = ctx["sat_mode"]
    settings = dict(_ensure_engine_settings_row(db))
    slot_is_cep = _compute_is_cep(sub["period_number"], sub["grade"], sub["section"]) == 1

    candidates = _evaluate_candidates_for_slot(
        db=db,
        sub_date=sub["sub_date"],
        day_of_week=day_of_week,
        period_number=sub["period_number"],
        absent_teacher_id=sub["absent_teacher_id"],
        grade=sub["grade"],
        section=sub["section"],
        settings=settings,
        exclude_sub_id=sub_id,
        sat_mode=sat_mode,
        is_cep_slot=slot_is_cep,
        subject=sub["subject"],
        include_over_cap=True,
    )
    return {
        "substitution_id": sub_id,
        "candidates": candidates,
    }


@app.patch("/api/substitutions/{sub_id}/assign")
def assign_substitution_manually(
    sub_id: int,
    payload: SubstitutionAssignRequest,
    current_user: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    """Manually assign/reassign a substitute teacher or mark a slot as UNCOVERED."""
    sub = db.execute(
        "SELECT * FROM substitutions WHERE id = ?;",
        (sub_id,),
    ).fetchone()
    if sub is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Record not found",
        )

    now_iso = datetime.now(timezone.utc).isoformat()
    cleaned_reason = (payload.reason or "").strip()

    if payload.substitute_teacher_id is None:
        breakdown = (
            f"Marked Uncovered: {cleaned_reason}"
            if cleaned_reason
            else "Marked Uncovered (Manual Override)"
        )
        db.execute(
            """
            UPDATE substitutions
            SET substitute_teacher_id = NULL,
                status = 'UNCOVERED',
                score = NULL,
                score_breakdown = ?,
                is_manual_override = 1,
                is_published = 0,
                published_at = NULL,
                acknowledged_at = NULL,
                updated_at = ?
            WHERE id = ?;
            """,
            (breakdown, now_iso, sub_id),
        )
    else:
        teacher = db.execute(
            "SELECT id, full_name, role FROM users WHERE id = ?;",
            (payload.substitute_teacher_id,),
        ).fetchone()
        if teacher is None or teacher["role"] != "TEACHER":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Selected user is not a valid teacher.",
            )
        if teacher["id"] == sub["absent_teacher_id"]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot assign the absent teacher as their own substitute.",
            )

        breakdown = (
            f"Manual Override: {cleaned_reason}"
            if cleaned_reason
            else "Manual Override by Admin"
        )
        db.execute(
            """
            UPDATE substitutions
            SET substitute_teacher_id = ?,
                status = 'ASSIGNED',
                score = NULL,
                score_breakdown = ?,
                is_manual_override = 1,
                is_published = 0,
                published_at = NULL,
                acknowledged_at = NULL,
                updated_at = ?
            WHERE id = ?;
            """,
            (teacher["id"], breakdown, now_iso, sub_id),
        )

    db.commit()
    updated = db.execute(
        """
        SELECT
            s.*,
            absent_u.full_name AS absent_teacher_name,
            absent_u.email AS absent_teacher_email,
            sub_u.full_name AS substitute_teacher_name,
            sub_u.email AS substitute_teacher_email
        FROM substitutions s
        JOIN users absent_u ON absent_u.id = s.absent_teacher_id
        LEFT JOIN users sub_u ON sub_u.id = s.substitute_teacher_id
        WHERE s.id = ?;
        """,
        (sub_id,),
    ).fetchone()
    return dict(updated)


def _send_email_sync(to_email: str, subject: str, body: str) -> None:
    """Send a plain-text email via SMTP, skipping silently if unconfigured or disabled."""
    if (
        not EMAIL_ENABLED
        or not to_email
        or not SMTP_HOST
        or not SMTP_USER
        or not SMTP_PASSWORD
        or SMTP_PASSWORD == "YOUR_16_CHAR_APP_PASSWORD_HERE"
    ):
        return

    try:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = SMTP_FROM or SMTP_USER
        msg["To"] = to_email
        msg.set_content(body)

        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.send_message(msg)
    except Exception as exc:
        print(f"[EMAIL ERROR] Failed to send to {to_email}: {exc}")


def send_email_async(to_email: str, subject: str, body: str) -> None:
    """Dispatch email delivery on a daemon background thread."""
    thread = threading.Thread(
        target=_send_email_sync,
        args=(to_email, subject, body),
        daemon=True,
    )
    thread.start()


def create_notification(
    db: sqlite3.Connection,
    user_id: int,
    title: str,
    message: str,
    notif_type: str = "INFO",
) -> None:
    """Insert an in-app notification for a recipient user and queue an email notification."""
    db.execute(
        """
        INSERT INTO notifications (recipient_id, title, message, notif_type, is_read, created_at)
        VALUES (?, ?, ?, ?, 0, ?);
        """,
        (
            user_id,
            title,
            message,
            notif_type,
            datetime.now(timezone.utc).isoformat(),
        ),
    )

    recipient = db.execute(
        "SELECT email FROM users WHERE id = ?;",
        (user_id,),
    ).fetchone()
    if recipient is not None and recipient["email"]:
        intended_email = recipient["email"]
        target_email = EMAIL_OVERRIDE_TO or intended_email
        send_email_async(
            to_email=target_email,
            subject=f"[Substitution Platform] {title}",
            body=f"{message}\n\n(Intended recipient: {intended_email})",
        )


def notify_all_admins(
    db: sqlite3.Connection,
    title: str,
    message: str,
    notif_type: str = "INFO",
) -> None:
    """Insert an in-app notification for every active ADMIN user."""
    admins = db.execute("SELECT id FROM users WHERE role = 'ADMIN';").fetchall()
    for admin in admins:
        create_notification(
            db=db,
            user_id=admin["id"],
            title=title,
            message=message,
            notif_type=notif_type,
        )


@app.post("/api/notifications/test-email")
def send_test_email(
    current_user: dict = Depends(require_admin),
):
    """Queue a test email notification to EMAIL_OVERRIDE_TO or the admin's email."""
    target_email = EMAIL_OVERRIDE_TO or current_user["email"]
    send_email_async(
        to_email=target_email,
        subject="[Substitution Platform] Test Email Notification",
        body=(
            "This is a test email from the Automated Substitution Platform.\n\n"
            f"(Triggered by admin: {current_user['email']})"
        ),
    )
    return {"status": "queued", "to": target_email}


@app.get("/api/notifications")
def get_my_notifications(
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    """Return notifications for the logged-in user and the unread count."""
    rows = db.execute(
        """
        SELECT id, recipient_id, title, message, notif_type, is_read, created_at
        FROM notifications
        WHERE recipient_id = ?
        ORDER BY created_at DESC, id DESC;
        """,
        (current_user["id"],),
    ).fetchall()
    notifications = [dict(r) for r in rows]
    unread_count = sum(1 for n in notifications if n["is_read"] == 0)
    return {
        "notifications": notifications,
        "unread_count": unread_count,
    }


@app.patch("/api/notifications/read-all")
def mark_all_notifications_read(
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    """Mark all notifications for the current user as read."""
    db.execute(
        "UPDATE notifications SET is_read = 1 WHERE recipient_id = ? AND is_read = 0;",
        (current_user["id"],),
    )
    db.commit()
    return {"status": "ok"}


@app.patch("/api/notifications/{notif_id}/read")
def mark_notification_read(
    notif_id: int,
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    """Mark a single notification as read for its recipient."""
    row = db.execute(
        "SELECT * FROM notifications WHERE id = ?;",
        (notif_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Record not found",
        )
    if row["recipient_id"] != current_user["id"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to update this notification.",
        )

    db.execute("UPDATE notifications SET is_read = 1 WHERE id = ?;", (notif_id,))
    db.commit()
    return {"id": notif_id, "is_read": 1}


@app.post("/api/substitutions/publish")
def publish_substitutions(
    payload: GenerateSubstitutionsRequest,
    current_user: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    """Confirm and publish all unpublished assigned substitutions for a date and notify teachers."""
    target_date = _parse_iso_date(payload.date)
    date_str = target_date.isoformat()

    to_publish = db.execute(
        """
        SELECT
            s.*,
            absent_u.full_name AS absent_teacher_name
        FROM substitutions s
        JOIN users absent_u ON absent_u.id = s.absent_teacher_id
        WHERE s.sub_date = ?
          AND s.status = 'ASSIGNED'
          AND COALESCE(s.is_published, 0) = 0;
        """,
        (date_str,),
    ).fetchall()

    if not to_publish:
        return {"published_count": 0}

    db.execute(
        """
        UPDATE substitutions
        SET is_published = 1,
            published_at = CURRENT_TIMESTAMP
        WHERE sub_date = ?
          AND status = 'ASSIGNED'
          AND COALESCE(is_published, 0) = 0;
        """,
        (date_str,),
    )

    for sub in to_publish:
        if sub["substitute_teacher_id"] is not None:
            create_notification(
                db=db,
                user_id=sub["substitute_teacher_id"],
                title="New Substitution Duty",
                message=(
                    f"You are scheduled to cover {sub['grade']} {sub['section']} ({sub['subject']}) "
                    f"for {sub['absent_teacher_name']} on {sub['sub_date']} during Period {sub['period_number']}."
                ),
                notif_type="SUBSTITUTION_PUBLISHED",
            )

    db.commit()
    return {"published_count": len(to_publish)}


@app.get("/api/substitutions/my")
def get_my_substitutions(
    current_user: dict = Depends(require_teacher),
    db: sqlite3.Connection = Depends(get_db),
):
    """Return all published substitution duties assigned to the logged-in teacher."""
    rows = db.execute(
        """
        SELECT
            s.*,
            absent_u.full_name AS absent_teacher_name,
            absent_u.email AS absent_teacher_email
        FROM substitutions s
        JOIN users absent_u ON absent_u.id = s.absent_teacher_id
        WHERE s.substitute_teacher_id = ?
          AND s.status IN ('ASSIGNED', 'ACKNOWLEDGED')
          AND COALESCE(s.is_published, 0) = 1
        ORDER BY s.sub_date DESC, s.period_number ASC, s.id DESC;
        """,
        (current_user["id"],),
    ).fetchall()
    return [dict(row) for row in rows]


@app.patch("/api/substitutions/{sub_id}/acknowledge")
def acknowledge_substitution(
    sub_id: int,
    current_user: dict = Depends(require_teacher),
    db: sqlite3.Connection = Depends(get_db),
):
    """Acknowledge an assigned substitution duty and notify admins."""
    sub = db.execute(
        "SELECT * FROM substitutions WHERE id = ?;",
        (sub_id,),
    ).fetchone()
    if sub is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Record not found",
        )
    if sub["substitute_teacher_id"] != current_user["id"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not assigned to this substitution.",
        )

    if sub["status"] != "ACKNOWLEDGED":
        now_iso = datetime.now(timezone.utc).isoformat()
        db.execute(
            """
            UPDATE substitutions
            SET status = 'ACKNOWLEDGED',
                acknowledged_at = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (now_iso, now_iso, sub_id),
        )
        notify_all_admins(
            db=db,
            title="Substitution Acknowledged",
            message=(
                f"{current_user['name']} acknowledged Period {sub['period_number']} "
                f"({sub['grade']} {sub['section']}) on {sub['sub_date']}."
            ),
            notif_type="SUBSTITUTION_ACK",
        )
        db.commit()

    updated = db.execute(
        """
        SELECT
            s.*,
            absent_u.full_name AS absent_teacher_name,
            absent_u.email AS absent_teacher_email,
            sub_u.full_name AS substitute_teacher_name,
            sub_u.email AS substitute_teacher_email
        FROM substitutions s
        JOIN users absent_u ON absent_u.id = s.absent_teacher_id
        LEFT JOIN users sub_u ON sub_u.id = s.substitute_teacher_id
        WHERE s.id = ?;
        """,
        (sub_id,),
    ).fetchone()
    return dict(updated)


@app.get("/api/analytics/summary")
def get_analytics_summary(
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    current_user: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    """Return KPI metrics, teacher workload fairness, and leave/subject breakdowns."""
    start_iso = _parse_iso_date(start_date).isoformat() if start_date else None
    end_iso = _parse_iso_date(end_date).isoformat() if end_date else None

    if start_iso and end_iso and end_iso < start_iso:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="end_date must be on or after start_date.",
        )

    sub_clauses: list[str] = []
    sub_params: list = []
    if start_iso:
        sub_clauses.append("sub_date >= ?")
        sub_params.append(start_iso)
    if end_iso:
        sub_clauses.append("sub_date <= ?")
        sub_params.append(end_iso)
    sub_where = f"WHERE {' AND '.join(sub_clauses)}" if sub_clauses else ""

    kpi_row = db.execute(
        f"""
        SELECT
            COUNT(*) AS total_slots,
            COALESCE(SUM(CASE WHEN status IN ('ASSIGNED', 'ACKNOWLEDGED') THEN 1 ELSE 0 END), 0) AS assigned_count,
            COALESCE(SUM(CASE WHEN status = 'ACKNOWLEDGED' THEN 1 ELSE 0 END), 0) AS acknowledged_count,
            COALESCE(SUM(CASE WHEN status = 'UNCOVERED' THEN 1 ELSE 0 END), 0) AS uncovered_count,
            COALESCE(SUM(CASE WHEN status IN ('ASSIGNED', 'ACKNOWLEDGED') AND COALESCE(is_class_request, 0) = 0 THEN 1 ELSE 0 END), 0) AS standard_subs_count,
            COALESCE(SUM(CASE WHEN status IN ('ASSIGNED', 'ACKNOWLEDGED') AND COALESCE(is_class_request, 0) = 1 THEN 1 ELSE 0 END), 0) AS class_request_subs_count
        FROM substitutions
        {sub_where};
        """,
        sub_params,
    ).fetchone()

    total_slots = kpi_row["total_slots"]
    assigned_count = kpi_row["assigned_count"]
    acknowledged_count = kpi_row["acknowledged_count"]
    uncovered_count = kpi_row["uncovered_count"]
    standard_subs_count = kpi_row["standard_subs_count"]
    class_request_subs_count = kpi_row["class_request_subs_count"]
    coverage_rate = (
        round((assigned_count / total_slots) * 100, 1) if total_slots > 0 else 100.0
    )

    leave_clauses = ["status IN ('APPROVED', 'AUTO_ACTIVE')"]
    leave_params: list = []
    if start_iso:
        leave_clauses.append("start_date >= ?")
        leave_params.append(start_iso)
    if end_iso:
        leave_clauses.append("start_date <= ?")
        leave_params.append(end_iso)
    leave_where = f"WHERE {' AND '.join(leave_clauses)}"

    approved_leaves_count = db.execute(
        f"SELECT COUNT(*) FROM leave_requests {leave_where};",
        leave_params,
    ).fetchone()[0]

    open_class_requests_count = db.execute(
        "SELECT COUNT(*) FROM class_requests WHERE status = 'OPEN';"
    ).fetchone()[0]

    settings = dict(_ensure_engine_settings_row(db))
    max_weekly_subs = settings["max_weekly_subs"]
    week_start, week_end = _get_week_bounds(dt_date.today())

    weekly_map = {
        r["substitute_teacher_id"]: r["cnt"]
        for r in db.execute(
            """
            SELECT substitute_teacher_id, COUNT(*) AS cnt
            FROM substitutions
            WHERE status IN ('ASSIGNED', 'ACKNOWLEDGED')
              AND COALESCE(is_class_request, 0) = 0
              AND substitute_teacher_id IS NOT NULL
              AND sub_date BETWEEN ? AND ?
            GROUP BY substitute_teacher_id;
            """,
            (week_start, week_end),
        ).fetchall()
    }

    range_sub_clauses = [
        "status IN ('ASSIGNED', 'ACKNOWLEDGED')",
        "substitute_teacher_id IS NOT NULL",
    ]
    range_sub_params: list = []
    if start_iso:
        range_sub_clauses.append("sub_date >= ?")
        range_sub_params.append(start_iso)
    if end_iso:
        range_sub_clauses.append("sub_date <= ?")
        range_sub_params.append(end_iso)
    range_sub_where = f"WHERE {' AND '.join(range_sub_clauses)}"

    range_map: dict[int, tuple[int, int, int, int]] = {}
    for r in db.execute(
        f"""
        SELECT
            substitute_teacher_id,
            COUNT(*) AS total_cnt,
            COALESCE(SUM(CASE WHEN status = 'ACKNOWLEDGED' THEN 1 ELSE 0 END), 0) AS ack_cnt,
            COALESCE(SUM(CASE WHEN COALESCE(is_class_request, 0) = 0 THEN 1 ELSE 0 END), 0) AS std_cnt,
            COALESCE(SUM(CASE WHEN COALESCE(is_class_request, 0) = 1 THEN 1 ELSE 0 END), 0) AS cr_cnt
        FROM substitutions
        {range_sub_where}
        GROUP BY substitute_teacher_id;
        """,
        range_sub_params,
    ).fetchall():
        range_map[r["substitute_teacher_id"]] = (
            r["total_cnt"],
            r["ack_cnt"],
            r["std_cnt"],
            r["cr_cnt"],
        )

    teachers = db.execute(
        "SELECT id, full_name, email FROM users WHERE role = 'TEACHER' ORDER BY full_name ASC;"
    ).fetchall()

    teacher_workload = []
    for t in teachers:
        t_id = t["id"]
        total_subs, ack_subs, std_subs, cr_subs = range_map.get(t_id, (0, 0, 0, 0))
        teacher_workload.append(
            {
                "teacher_id": t_id,
                "full_name": t["full_name"],
                "email": t["email"],
                "weekly_subs": weekly_map.get(t_id, 0),
                "total_subs": total_subs,
                "standard_subs": std_subs,
                "class_request_subs": cr_subs,
                "acknowledged_subs": ack_subs,
                "max_weekly_subs": max_weekly_subs,
            }
        )
    teacher_workload.sort(key=lambda x: (-x["total_subs"], x["full_name"].lower()))

    leaves_by_type = [
        dict(r)
        for r in db.execute(
            f"""
            SELECT leave_type, COUNT(*) AS count
            FROM leave_requests
            {leave_where}
            GROUP BY leave_type
            ORDER BY count DESC, leave_type ASC;
            """,
            leave_params,
        ).fetchall()
    ]

    subs_by_subject = [
        dict(r)
        for r in db.execute(
            f"""
            SELECT subject, COUNT(*) AS count
            FROM substitutions
            {sub_where}
            GROUP BY subject
            ORDER BY count DESC, subject ASC;
            """,
            sub_params,
        ).fetchall()
    ]

    return {
        "start_date": start_iso,
        "end_date": end_iso,
        "week_start": week_start,
        "week_end": week_end,
        "kpis": {
            "total_slots": total_slots,
            "assigned_count": assigned_count,
            "acknowledged_count": acknowledged_count,
            "uncovered_count": uncovered_count,
            "standard_subs_count": standard_subs_count,
            "class_request_subs_count": class_request_subs_count,
            "coverage_rate": coverage_rate,
            "approved_leaves_count": approved_leaves_count,
            "open_class_requests_count": open_class_requests_count,
        },
        "teacher_workload": teacher_workload,
        "leaves_by_type": leaves_by_type,
        "subs_by_subject": subs_by_subject,
    }


@app.get("/api/messages/users")
def list_message_users(
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    """Return all other users available for direct messaging."""
    rows = db.execute(
        """
        SELECT id, full_name, email, role, COALESCE(is_super_admin, 0) AS is_super_admin
        FROM users
        WHERE id != ?
        ORDER BY full_name ASC, id ASC;
        """,
        (current_user["id"],),
    ).fetchall()
    return [
        {
            "id": r["id"],
            "full_name": r["full_name"],
            "email": r["email"],
            "role": r["role"],
            "is_super_admin": bool(r["is_super_admin"]),
        }
        for r in rows
    ]


@app.get("/api/messages/conversations")
def list_message_conversations(
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    """Return conversation summaries for the current user sorted by latest activity."""
    me_id = current_user["id"]
    rows = db.execute(
        """
        SELECT
            m.id,
            m.sender_id,
            m.recipient_id,
            m.body,
            m.is_read,
            m.created_at,
            CASE WHEN m.sender_id = ? THEN m.recipient_id ELSE m.sender_id END AS other_user_id,
            u.full_name AS other_user_name,
            u.email AS other_user_email,
            u.role AS other_user_role,
            COALESCE(u.is_super_admin, 0) AS other_user_is_super_admin
        FROM direct_messages m
        JOIN users u ON u.id = (CASE WHEN m.sender_id = ? THEN m.recipient_id ELSE m.sender_id END)
        WHERE m.sender_id = ? OR m.recipient_id = ?
        ORDER BY m.created_at DESC, m.id DESC;
        """,
        (me_id, me_id, me_id, me_id),
    ).fetchall()

    conversations: dict[int, dict] = {}
    for r in rows:
        oid = r["other_user_id"]
        if oid not in conversations:
            conversations[oid] = {
                "other_user_id": oid,
                "other_user_name": r["other_user_name"],
                "other_user_email": r["other_user_email"],
                "other_user_role": r["other_user_role"],
                "other_user_is_super_admin": bool(r["other_user_is_super_admin"]),
                "last_message": r["body"],
                "last_message_at": r["created_at"],
                "unread_count": 0,
            }
        if r["recipient_id"] == me_id and r["is_read"] == 0:
            conversations[oid]["unread_count"] += 1

    return sorted(
        conversations.values(),
        key=lambda c: c["last_message_at"] or "",
        reverse=True,
    )


@app.get("/api/messages/{other_user_id}")
def get_message_thread(
    other_user_id: int,
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    """Fetch a conversation thread with another user and mark incoming messages read."""
    target = db.execute(
        "SELECT id FROM users WHERE id = ?;",
        (other_user_id,),
    ).fetchone()
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found.",
        )

    me_id = current_user["id"]
    db.execute(
        """
        UPDATE direct_messages
        SET is_read = 1
        WHERE sender_id = ? AND recipient_id = ? AND is_read = 0;
        """,
        (other_user_id, me_id),
    )
    db.commit()

    rows = db.execute(
        """
        SELECT id, sender_id, recipient_id, body, is_read, created_at
        FROM direct_messages
        WHERE (sender_id = ? AND recipient_id = ?)
           OR (sender_id = ? AND recipient_id = ?)
        ORDER BY created_at ASC, id ASC;
        """,
        (me_id, other_user_id, other_user_id, me_id),
    ).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/messages", status_code=status.HTTP_201_CREATED)
def send_direct_message(
    payload: DirectMessageCreate,
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    """Send a direct message to another user, create an in-app notification, and queue email alert."""
    body = payload.body.strip()
    if not body:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Message body cannot be empty.",
        )
    if len(body) > 1000:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Message body must be 1000 characters or fewer.",
        )

    if payload.recipient_id == current_user["id"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot send a direct message to yourself.",
        )

    recipient = db.execute(
        "SELECT id, full_name FROM users WHERE id = ?;",
        (payload.recipient_id,),
    ).fetchone()
    if recipient is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recipient not found.",
        )

    created_at = datetime.now(timezone.utc).isoformat()
    cursor = db.execute(
        """
        INSERT INTO direct_messages (sender_id, recipient_id, body, is_read, created_at)
        VALUES (?, ?, ?, 0, ?);
        """,
        (current_user["id"], payload.recipient_id, body, created_at),
    )

    preview = body if len(body) <= 120 else f"{body[:117]}..."
    create_notification(
        db=db,
        user_id=payload.recipient_id,
        title=f"New Message from {current_user['name']}",
        message=preview,
        notif_type="DIRECT_MESSAGE",
    )
    db.commit()

    created = db.execute(
        "SELECT id, sender_id, recipient_id, body, is_read, created_at FROM direct_messages WHERE id = ?;",
        (cursor.lastrowid,),
    ).fetchone()
    return dict(created)
