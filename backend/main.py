from contextlib import asynccontextmanager
import csv
from datetime import date as dt_date, datetime, timedelta, timezone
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


class GenerateSubstitutionsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: str


class SubstitutionAssignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    substitute_teacher_id: int | None = None
    reason: str | None = None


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
            "ALTER TABLE leave_requests ADD COLUMN is_unplanned INTEGER NOT NULL DEFAULT 0;",
            "ALTER TABLE leave_requests ADD COLUMN admin_acknowledged_at TEXT;",
            "ALTER TABLE substitutions ADD COLUMN is_published INTEGER DEFAULT 0;",
            "ALTER TABLE substitutions ADD COLUMN published_at TEXT;",
        ):
            try:
                conn.execute(alter_stmt)
            except sqlite3.OperationalError:
                pass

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

        leave_periods: set[int] = set()
        for lr in db.execute(
            """
            SELECT leave_type
            FROM leave_requests
            WHERE teacher_id = ? AND start_date = ? AND status IN ('APPROVED', 'AUTO_ACTIVE');
            """,
            (current_user["id"], date_str),
        ).fetchall():
            leave_periods.update(_allowed_periods_for_leave_type(lr["leave_type"]))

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
            "reason": None,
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
    week_start_str, week_end_str = _get_week_bounds(target_date)
    monday = dt_date.fromisoformat(week_start_str)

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
    }

    days: list[dict] = []
    for offset in range(5):
        day_date = monday + timedelta(days=offset)
        day_str = day_date.isoformat()
        dow = offset + 1
        is_holiday = day_str in holiday_map
        holiday_name = holiday_map.get(day_str)

        # Approved or auto-active leaves on this date: teacher_id -> set of covered periods
        leave_periods_by_teacher: dict[int, set[int]] = {}
        for lr in db.execute(
            """
            SELECT teacher_id, leave_type
            FROM leave_requests
            WHERE start_date = ? AND status IN ('APPROVED', 'AUTO_ACTIVE');
            """,
            (day_str,),
        ).fetchall():
            leave_periods_by_teacher.setdefault(lr["teacher_id"], set()).update(
                _allowed_periods_for_leave_type(lr["leave_type"])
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
                m.is_instructional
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
                    day_slots.append(
                        {
                            "id": f"sub-{sub['id']}",
                            "period_number": sub["period_number"],
                            "grade": sub["grade"],
                            "section": sub["section"],
                            "subject": sub["subject"],
                            "is_instructional": 1,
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
                "day_of_week": dow,
                "day_name": day_names[dow],
                "is_holiday": is_holiday,
                "holiday_name": holiday_name,
                "slots": day_slots,
            }
        )

    return {
        "week_start": week_start_str,
        "week_end": week_end_str,
        "days": days,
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
          AND status IN ('PENDING', 'PENDING_APPROVAL', 'APPROVED', 'AUTO_ACTIVE');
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
    notify_all_admins(
        db=db,
        title="New Leave Request",
        message=f"{current_user['name']} submitted a {payload.leave_type} leave request for {date_str}.",
        notif_type="LEAVE_SUBMITTED",
    )
    db.commit()

    created = db.execute(
        "SELECT * FROM leave_requests WHERE id = ?;",
        (cursor.lastrowid,),
    ).fetchone()
    return _serialize_leave_row(created)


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

    date_str = target_date.isoformat()
    if target_date.isoweekday() >= 6:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Cannot submit leave on a weekend ({target_date.strftime('%A')}).",
        )

    holiday = db.execute(
        "SELECT holiday_date, label FROM holidays WHERE holiday_date = ?;",
        (date_str,),
    ).fetchone()
    if holiday is not None:
        label = holiday["label"] or "Declared Holiday"
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Cannot submit leave on a declared holiday ({label}).",
        )

    existing = db.execute(
        """
        SELECT id FROM leave_requests
        WHERE teacher_id = ?
          AND start_date = ?
          AND status IN ('PENDING', 'PENDING_APPROVAL', 'APPROVED', 'AUTO_ACTIVE');
        """,
        (current_user["id"], date_str),
    ).fetchone()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You already have a pending or active leave on this date.",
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
            is_unplanned,
            admin_acknowledged,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, 'AUTO_ACTIVE', 1, 0, ?);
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
    leave_id = cursor.lastrowid
    db.commit()

    generated = generate_substitutions_for_leave(db, leave_id)

    reason_suffix = f" Reason: {cleaned_reason}" if cleaned_reason else ""
    notify_all_admins(
        db=db,
        title="Urgent: Unplanned Leave Notice",
        message=(
            f"{current_user['name']} filed an unplanned {payload.leave_type} leave "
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
    return _serialize_leave_row(updated)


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
        return {1, 2, 3}
    if leave_type == "HALF_DAY_AFTERNOON":
        return {4, 5, 6}
    return {1, 2, 3, 4, 5, 6}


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
) -> list[dict]:
    """Return ranked eligible substitute candidates for a single slot."""
    target_date = dt_date.fromisoformat(sub_date)
    week_start, week_end = _get_week_bounds(target_date)

    teachers = db.execute(
        "SELECT id, full_name, email FROM users WHERE role = 'TEACHER' ORDER BY id ASC;"
    ).fetchall()

    approved_leave_teachers = {
        row["teacher_id"]
        for row in db.execute(
            """
            SELECT DISTINCT teacher_id
            FROM leave_requests
            WHERE start_date = ? AND status IN ('APPROVED', 'AUTO_ACTIVE');
            """,
            (sub_date,),
        ).fetchall()
    }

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

    teacher_open_requests: dict[int, set[tuple[str, str]]] = {}
    for row in db.execute(
        "SELECT teacher_id, grade, section FROM class_requests WHERE status = 'OPEN';"
    ).fetchall():
        t_id = row["teacher_id"]
        teacher_open_requests.setdefault(t_id, set()).add(
            (row["grade"].strip().lower(), row["section"].strip().lower())
        )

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

    target_class = (grade.strip().lower(), section.strip().lower())
    target_grade = grade.strip().lower()

    candidates: list[dict] = []
    for t in teachers:
        t_id = t["id"]
        if t_id == absent_teacher_id:
            continue
        if t_id in approved_leave_teachers:
            continue

        regular_today = teacher_regular_periods.get(t_id, set())
        subs_today = teacher_sub_periods_today.get(t_id, set())
        if period_number in regular_today or period_number in subs_today:
            continue

        weekly_count = weekly_counts.get(t_id, 0)
        if weekly_count >= settings["max_weekly_subs"]:
            continue

        busy_today = regular_today | subs_today
        if _would_exceed_consecutive(
            busy_today, period_number, settings["max_consecutive_periods"]
        ):
            continue

        score = 0
        tags: list[str] = []

        if target_class in teacher_classes.get(t_id, set()):
            score += settings["w_exact_class"]
            tags.append(f"Exact Class (+{settings['w_exact_class']})")
        elif target_grade in teacher_grades.get(t_id, set()):
            score += settings["w_same_grade"]
            tags.append(f"Same Grade (+{settings['w_same_grade']})")

        if target_class in teacher_open_requests.get(t_id, set()):
            score += 150
            tags.append("Open Class Request (+150)")

        penalty = weekly_count * settings["w_weekly_penalty"]
        score -= penalty
        if penalty > 0:
            tags.append(f"Weekly Load (-{penalty})")

        if not tags:
            tags.append("Available Teacher (0)")

        candidates.append(
            {
                "teacher_id": t_id,
                "full_name": t["full_name"],
                "email": t["email"],
                "score": score,
                "weekly_sub_count": weekly_count,
                "tags": tags,
                "score_breakdown": f"{', '.join(tags)} = {score} pts",
            }
        )

    candidates.sort(key=lambda c: (-c["score"], c["weekly_sub_count"], c["teacher_id"]))
    return candidates


def generate_substitutions_for_leave(
    db: sqlite3.Connection, leave_id: int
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
    day_of_week = target_date.isoweekday()
    if day_of_week >= 6:
        return []

    settings = dict(_ensure_engine_settings_row(db))
    allowed_periods = _allowed_periods_for_leave_type(leave["leave_type"])

    affected_slots = db.execute(
        """
        SELECT id, period_number, grade, section, subject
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

        existing = db.execute(
            """
            SELECT id, is_manual_override
            FROM substitutions
            WHERE sub_date = ? AND master_slot_id = ?;
            """,
            (sub_date, slot["id"]),
        ).fetchone()

        if existing is not None and existing["is_manual_override"] == 1:
            continue

        existing_id = existing["id"] if existing is not None else None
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
        )

        if candidates:
            best = candidates[0]
            sub_teacher_id = best["teacher_id"]
            sub_status = "ASSIGNED"
            sub_score = best["score"]
            sub_breakdown = best["score_breakdown"]
        else:
            sub_teacher_id = None
            sub_status = "UNCOVERED"
            sub_score = None
            sub_breakdown = "No eligible teachers available within workload limits"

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
                is_published,
                published_at,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, NULL, ?, ?)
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
    date_str = target_date.isoformat()

    if target_date.isoweekday() >= 6:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot generate substitutions on a weekend ({target_date.strftime('%A')}).",
        )

    holiday = db.execute(
        "SELECT holiday_date, label FROM holidays WHERE holiday_date = ?;",
        (date_str,),
    ).fetchone()
    if holiday is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot generate substitutions on a declared holiday ({holiday['label'] or 'Holiday'}).",
        )

    db.execute(
        "DELETE FROM substitutions WHERE sub_date = ? AND is_manual_override = 0;",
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
    """Return full faculty x 6-period interactive substitution matrix and daily roster."""
    target_date = _parse_iso_date(date) if date else dt_date.today()
    date_str = target_date.isoformat()
    weekday = target_date.isoweekday()

    holiday = db.execute(
        "SELECT holiday_date, label FROM holidays WHERE holiday_date = ?;",
        (date_str,),
    ).fetchone()
    is_holiday = weekday >= 6 or holiday is not None
    holiday_reason = None
    if weekday >= 6:
        holiday_reason = f"Weekend ({target_date.strftime('%A')})"
    elif holiday is not None:
        holiday_reason = holiday["label"] or "Declared Holiday"

    teachers = db.execute(
        "SELECT id, full_name, email FROM users WHERE role = 'TEACHER' ORDER BY full_name ASC, id ASC;"
    ).fetchall()

    leave_by_teacher: dict[int, str] = {}
    leave_periods_by_teacher: dict[int, set[int]] = {}
    for lr in db.execute(
        """
        SELECT teacher_id, leave_type
        FROM leave_requests
        WHERE start_date = ? AND status IN ('APPROVED', 'AUTO_ACTIVE');
        """,
        (date_str,),
    ).fetchall():
        leave_by_teacher[lr["teacher_id"]] = lr["leave_type"]
        leave_periods_by_teacher.setdefault(lr["teacher_id"], set()).update(
            _allowed_periods_for_leave_type(lr["leave_type"])
        )

    regular_by_teacher_period: dict[tuple[int, int], sqlite3.Row] = {}
    if not is_holiday and 1 <= weekday <= 5:
        for row in db.execute(
            """
            SELECT id, teacher_id, period_number, grade, section, subject, is_instructional
            FROM master_timetable_slots
            WHERE day_of_week = ?;
            """,
            (weekday,),
        ).fetchall():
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

        for p in range(1, 7):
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
                "is_absent": is_absent,
                "leave_type": leave_type,
                "periods": periods,
            }
        )

    return {
        "date": date_str,
        "is_holiday": is_holiday,
        "holiday_reason": holiday_reason,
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
    day_of_week = target_date.isoweekday()
    settings = dict(_ensure_engine_settings_row(db))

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


def create_notification(
    db: sqlite3.Connection,
    user_id: int,
    title: str,
    message: str,
    notif_type: str = "INFO",
) -> None:
    """Insert an in-app notification for a recipient user."""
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
            COALESCE(SUM(CASE WHEN status = 'UNCOVERED' THEN 1 ELSE 0 END), 0) AS uncovered_count
        FROM substitutions
        {sub_where};
        """,
        sub_params,
    ).fetchone()

    total_slots = kpi_row["total_slots"]
    assigned_count = kpi_row["assigned_count"]
    acknowledged_count = kpi_row["acknowledged_count"]
    uncovered_count = kpi_row["uncovered_count"]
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

    range_map: dict[int, tuple[int, int]] = {}
    for r in db.execute(
        f"""
        SELECT
            substitute_teacher_id,
            COUNT(*) AS total_cnt,
            COALESCE(SUM(CASE WHEN status = 'ACKNOWLEDGED' THEN 1 ELSE 0 END), 0) AS ack_cnt
        FROM substitutions
        {range_sub_where}
        GROUP BY substitute_teacher_id;
        """,
        range_sub_params,
    ).fetchall():
        range_map[r["substitute_teacher_id"]] = (r["total_cnt"], r["ack_cnt"])

    teachers = db.execute(
        "SELECT id, full_name, email FROM users WHERE role = 'TEACHER' ORDER BY full_name ASC;"
    ).fetchall()

    teacher_workload = []
    for t in teachers:
        t_id = t["id"]
        total_subs, ack_subs = range_map.get(t_id, (0, 0))
        teacher_workload.append(
            {
                "teacher_id": t_id,
                "full_name": t["full_name"],
                "email": t["email"],
                "weekly_subs": weekly_map.get(t_id, 0),
                "total_subs": total_subs,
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
            "coverage_rate": coverage_rate,
            "approved_leaves_count": approved_leaves_count,
            "open_class_requests_count": open_class_requests_count,
        },
        "teacher_workload": teacher_workload,
        "leaves_by_type": leaves_by_type,
        "subs_by_subject": subs_by_subject,
    }
