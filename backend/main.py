from contextlib import asynccontextmanager
from pathlib import Path
import sqlite3
from typing import Generator

from fastapi import Depends, FastAPI, HTTPException, status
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
    leave_type TEXT NOT NULL CHECK (leave_type IN ('PLANNED', 'UNPLANNED')),
    scope TEXT NOT NULL CHECK (scope IN ('FULL_DAY', 'SPECIFIC_PERIODS')),
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL CHECK (end_date >= start_date),
    reason TEXT,
    status TEXT NOT NULL CHECK (
        status IN ('PENDING_APPROVAL', 'APPROVED', 'REJECTED', 'AUTO_ACTIVE')
    ),
    admin_acknowledged INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (teacher_id) REFERENCES users(id)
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
    notes TEXT,
    status TEXT NOT NULL CHECK (status IN ('ACTIVE', 'FULFILLED', 'CANCELLED')),
    created_at TEXT NOT NULL,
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
    conn = sqlite3.connect(DB_PATH)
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


def init_db() -> None:
    """Create all database tables if they do not already exist."""
    conn = get_db_connection()
    try:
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
