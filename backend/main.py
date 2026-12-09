from contextlib import asynccontextmanager
import csv
from datetime import date as dt_date, datetime, timezone
import io
from pathlib import Path
import sqlite3
from typing import Generator, Literal

from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict

from auth import create_access_token, make_auth_dependencies, verify_password

# Resolve SQLite database path relative to this file (backend/substitutions.db)
DB_PATH = Path(__file__).resolve().parent / "substitutions.db"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('TEACHER', 'ADMIN'))
);

CREATE TABLE IF NOT EXISTS holidays (
    holiday_date TEXT PRIMARY KEY,
    label TEXT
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
    FOREIGN KEY (teacher_id) REFERENCES users(id),
    UNIQUE (teacher_id, day_of_week, period_number),
    UNIQUE (grade, section, day_of_week, period_number)
);

CREATE TABLE IF NOT EXISTS leave_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    teacher_id INTEGER NOT NULL,
    leave_type TEXT NOT NULL CHECK (
        leave_type IN ('PLANNED', 'UNPLANNED', 'FULL_DAY', 'HALF_DAY_MORNING', 'HALF_DAY_AFTERNOON')
    ),
    scope TEXT NOT NULL CHECK (scope IN ('FULL_DAY', 'SPECIFIC_PERIODS')),
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL CHECK (end_date >= start_date),
    reason TEXT,
    status TEXT NOT NULL CHECK (
        status IN ('PENDING', 'PENDING_APPROVAL', 'APPROVED', 'REJECTED', 'AUTO_ACTIVE')
    ),
    admin_acknowledged INTEGER NOT NULL DEFAULT 0,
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

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recipient_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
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


get_current_user, require_admin, require_teacher = make_auth_dependencies(get_db)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str
    password: str


class HolidayCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    holiday_date: str
    description: str | None = None
    label: str | None = None


class LeaveCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    leave_date: str
    leave_type: Literal[
        "FULL_DAY", "HALF_DAY_MORNING", "HALF_DAY_AFTERNOON", "PLANNED"
    ] = "FULL_DAY"
    reason: str | None = None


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

        conn.executescript(SCHEMA_SQL)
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
        "SELECT id, email, password_hash, full_name, role FROM users WHERE email = ?;",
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


@app.post("/api/timetable/import")
async def import_master_timetable(
    file: UploadFile = File(...),
    current_user: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    """Validate and atomically replace master_timetable_slots from a CSV upload."""
    raw_bytes = await file.read()
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV file must be UTF-8 encoded.",
        ) from exc

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV file is empty or missing a header row.",
        )

    normalized_headers = [h.strip() for h in reader.fieldnames if h is not None]
    reader.fieldnames = normalized_headers
    missing_cols = sorted(REQUIRED_TIMETABLE_COLUMNS - set(normalized_headers))
    if missing_cols:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Missing required CSV columns: {', '.join(missing_cols)}",
        )

    user_rows = db.execute("SELECT id, email, role FROM users;").fetchall()
    teacher_by_email = {
        row["email"].strip().lower(): row["id"]
        for row in user_rows
        if row["role"] == "TEACHER"
    }

    errors: list[str] = []
    validated_slots: list[tuple[int, int, int, str, str, str, int]] = []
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
            if not (1 <= period_number <= 6):
                row_errors.append(f"period_number '{period_raw}' must be between 1 and 6")
        except ValueError:
            row_errors.append(f"period_number '{period_raw}' must be an integer (1-6)")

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
        validated_slots.append(
            (
                teacher_id,
                day_of_week,
                period_number,
                grade,
                section,
                subject,
                is_instructional,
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
            detail="CSV file contains no timetable rows to import.",
        )

    try:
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
                is_instructional
            )
            VALUES (?, ?, ?, ?, ?, ?, ?);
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
            m.is_instructional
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
    current_user: dict = Depends(require_admin),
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
    current_user: dict = Depends(require_admin),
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


@app.get("/api/timetable/daily")
def get_daily_timetable(
    date: str | None = Query(default=None),
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    """Return the daily timetable for the given date (or today), checking weekends & holidays."""
    target_date = _parse_iso_date(date) if date else dt_date.today()
    date_str = target_date.isoformat()
    weekday = target_date.isoweekday()  # 1=Mon .. 7=Sun

    if weekday >= 6:
        return {
            "date": date_str,
            "is_holiday": True,
            "reason": f"Weekend ({target_date.strftime('%A')})",
            "slots": [],
        }

    holiday = db.execute(
        "SELECT holiday_date, label FROM holidays WHERE holiday_date = ?;",
        (date_str,),
    ).fetchone()
    if holiday is not None:
        return {
            "date": date_str,
            "is_holiday": True,
            "reason": holiday["label"] or "Declared Holiday",
            "slots": [],
        }

    if current_user["role"] == "TEACHER":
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
                m.is_instructional
            FROM master_timetable_slots m
            JOIN users u ON u.id = m.teacher_id
            WHERE m.day_of_week = ? AND m.teacher_id = ?
            ORDER BY m.period_number;
            """,
            (weekday, current_user["id"]),
        ).fetchall()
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
                m.is_instructional
            FROM master_timetable_slots m
            JOIN users u ON u.id = m.teacher_id
            WHERE m.day_of_week = ?
            ORDER BY m.period_number, m.grade, m.section;
            """,
            (weekday,),
        ).fetchall()

    return {
        "date": date_str,
        "day_of_week": weekday,
        "is_holiday": False,
        "reason": None,
        "slots": [dict(row) for row in rows],
    }


def _serialize_leave_row(row: sqlite3.Row) -> dict:
    data = dict(row)
    data["leave_date"] = row["start_date"]
    return data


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

    date_str = target_date.isoformat()
    if target_date.isoweekday() >= 6:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot request leave on a weekend ({target_date.strftime('%A')}).",
        )

    holiday = db.execute(
        "SELECT holiday_date, label FROM holidays WHERE holiday_date = ?;",
        (date_str,),
    ).fetchone()
    if holiday is not None:
        label = holiday["label"] or "Declared Holiday"
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot request leave on a declared holiday ({label}).",
        )

    existing = db.execute(
        """
        SELECT id FROM leave_requests
        WHERE teacher_id = ?
          AND start_date = ?
          AND status IN ('PENDING', 'PENDING_APPROVAL', 'APPROVED');
        """,
        (current_user["id"], date_str),
    ).fetchone()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You already have a pending or approved leave request on this date.",
        )

    cleaned_reason = (payload.reason or "").strip() or None
    if cleaned_reason and len(cleaned_reason) > 300:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reason must be 300 characters or fewer.",
        )

    scope = (
        "FULL_DAY"
        if payload.leave_type in ("FULL_DAY", "PLANNED")
        else "SPECIFIC_PERIODS"
    )
    created_at = datetime.now(timezone.utc).isoformat()

    cursor = db.execute(
        """
        INSERT INTO leave_requests (
            teacher_id,
            leave_type,
            scope,
            start_date,
            end_date,
            reason,
            status,
            admin_acknowledged,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, 'PENDING', 0, ?);
        """,
        (
            current_user["id"],
            payload.leave_type,
            scope,
            date_str,
            date_str,
            cleaned_reason,
            created_at,
        ),
    )
    db.commit()

    created = db.execute(
        "SELECT * FROM leave_requests WHERE id = ?;",
        (cursor.lastrowid,),
    ).fetchone()
    return _serialize_leave_row(created)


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
    return [_serialize_leave_row(row) for row in rows]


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
        if normalized not in ("PENDING", "APPROVED", "REJECTED", "ALL"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="status must be PENDING, APPROVED, REJECTED, or ALL.",
            )
        if normalized != "ALL":
            base_query += " WHERE lr.status = ?"
            params.append(normalized)

    base_query += " ORDER BY lr.start_date DESC, lr.id DESC;"
    rows = db.execute(base_query, params).fetchall()
    return [_serialize_leave_row(row) for row in rows]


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
    return _serialize_leave_row(updated)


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
    current_user: dict = Depends(require_admin),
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
