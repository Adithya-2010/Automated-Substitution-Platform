from datetime import date as dt_date, datetime, timedelta, timezone
import sqlite3
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict

from auth import create_access_token

router = APIRouter(prefix="/api/demo", tags=["demo"])

DEMO_ROLE_EMAILS = {
    "admin": "admin@school.edu",
    "cep_teacher": "teacher1@school.edu",
    "std_teacher": "teacher7@school.edu",
}


class DemoSwitchRoleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["admin", "cep_teacher", "std_teacher"]


def _get_demo_db():
    from main import get_db_connection

    conn = get_db_connection()
    try:
        yield conn
    finally:
        conn.close()


def _next_working_weekday(conn: sqlite3.Connection, min_offset: int = 0) -> dt_date:
    """Return the next Monday-Friday date that is not declared a holiday."""
    holiday_dates = {
        row["holiday_date"]
        for row in conn.execute("SELECT holiday_date FROM holidays;").fetchall()
    }
    candidate = dt_date.today() + timedelta(days=min_offset)
    for _ in range(30):
        if candidate.isoweekday() <= 5 and candidate.isoformat() not in holiday_dates:
            return candidate
        candidate += timedelta(days=1)
    return dt_date.today()


def _get_user_by_email(conn: sqlite3.Connection, email: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT id, email, full_name, role, is_cep_qualified FROM users WHERE email = ?;",
        (email.strip().lower(),),
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Demo user '{email}' not found. Run demo reset first.",
        )
    return row


@router.post("/reset")
def reset_demo_database(db: sqlite3.Connection = Depends(_get_demo_db)):
    """Clear transactional tables and restore the clean 12-teacher / 330-slot baseline."""
    from main import init_db
    from seed import (
        seed_calendar_examples,
        seed_engine_settings,
        seed_master_timetable,
        seed_users,
    )

    init_db()

    try:
        db.execute("DELETE FROM notifications;")
        db.execute("DELETE FROM substitution_assignments;")
        db.execute("DELETE FROM substitution_runs;")
        db.execute("DELETE FROM substitutions;")
        db.execute("DELETE FROM leave_period_items;")
        db.execute("DELETE FROM leave_requests;")
        db.execute("DELETE FROM class_requests;")
        db.execute("DELETE FROM holidays;")
        db.execute("DELETE FROM working_saturdays;")
        db.execute("DELETE FROM master_timetable_slots;")
        db.execute("DELETE FROM engine_settings;")

        seed_engine_settings(db)
        user_ids = seed_users(db)
        seed_master_timetable(db, user_ids)
        seed_calendar_examples(db)
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to reset demo dataset: {exc}",
        ) from exc

    return {
        "status": "reset",
        "teachers": max(0, len(user_ids) - 1),
        "message": "Demo dataset reset to clean baseline.",
    }


@router.post("/switch-role")
def switch_demo_role(
    payload: DemoSwitchRoleRequest,
    db: sqlite3.Connection = Depends(_get_demo_db),
):
    """Issue a bearer token and user payload for a demo role without password entry."""
    email = DEMO_ROLE_EMAILS[payload.role]
    row = db.execute(
        "SELECT id, email, full_name, role FROM users WHERE email = ?;",
        (email,),
    ).fetchone()

    if row is None:
        from seed import seed_users

        seed_users(db)
        db.commit()
        row = _get_user_by_email(db, email)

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


@router.post("/scenario/{scenario_id}")
def apply_demo_scenario(
    scenario_id: str,
    db: sqlite3.Connection = Depends(_get_demo_db),
):
    """Idempotently populate curated states for guided demo walkthrough steps."""
    from main import generate_substitutions_for_leave, notify_all_admins

    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()

    if scenario_id == "pending-and-unplanned":
        target_date = _next_working_weekday(db, min_offset=0)
        date_str = target_date.isoformat()
        std_teacher = _get_user_by_email(db, "teacher7@school.edu")
        cep_teacher = _get_user_by_email(db, "teacher2@school.edu")

        # 1. Pending custom period-range planned leave (P2-P4) for Standard Teacher
        existing_pending = db.execute(
            """
            SELECT id FROM leave_requests
            WHERE teacher_id = ? AND start_date = ? AND status = 'PENDING';
            """,
            (std_teacher["id"], date_str),
        ).fetchone()
        if existing_pending is None:
            db.execute(
                """
                INSERT INTO leave_requests (
                    teacher_id, leave_type, scope, start_date, end_date,
                    start_period, end_period, reason, status, is_unplanned,
                    admin_acknowledged, created_at
                )
                VALUES (?, 'PERIOD_RANGE', 'SPECIFIC_PERIODS', ?, ?, 2, 4,
                        'Medical appointment (Periods 2-4)', 'PENDING', 0, 0, ?);
                """,
                (std_teacher["id"], date_str, date_str, now_iso),
            )

        # 2. Auto-active unplanned leave for CEP Teacher
        existing_unplanned = db.execute(
            """
            SELECT id FROM leave_requests
            WHERE teacher_id = ? AND start_date = ? AND status = 'AUTO_ACTIVE';
            """,
            (cep_teacher["id"], date_str),
        ).fetchone()
        if existing_unplanned is None:
            cur = db.execute(
                """
                INSERT INTO leave_requests (
                    teacher_id, leave_type, scope, start_date, end_date,
                    start_period, end_period, reason, status, is_unplanned,
                    admin_acknowledged, created_at
                )
                VALUES (?, 'FULL_DAY', 'FULL_DAY', ?, ?, 1, 11,
                        'Sudden family emergency (Unplanned)', 'AUTO_ACTIVE', 1, 0, ?);
                """,
                (cep_teacher["id"], date_str, date_str, now_iso),
            )
            unplanned_id = cur.lastrowid
            db.commit()
            generate_substitutions_for_leave(db, unplanned_id)
            notify_all_admins(
                db=db,
                title="Urgent: Unplanned Leave Notice",
                message=f"{cep_teacher['full_name']} filed an unplanned Full Day (P1–P11) leave for {date_str}.",
                notif_type="UNPLANNED_LEAVE",
            )

        db.commit()
        return {
            "status": "ok",
            "scenario": scenario_id,
            "date": date_str,
        }

    if scenario_id == "class-request-tiebreak":
        t7 = _get_user_by_email(db, "teacher7@school.edu")
        t8 = _get_user_by_email(db, "teacher8@school.edu")

        earlier_iso = (now_dt - timedelta(hours=2)).isoformat()
        later_iso = (now_dt - timedelta(hours=1)).isoformat()

        for teacher_row, subject, reason, ts in (
            (
                t7,
                "English",
                "Extra grammar & comprehension practice (earliest request)",
                earlier_iso,
            ),
            (
                t8,
                "Mathematics",
                "Algebra revision session (submitted later)",
                later_iso,
            ),
        ):
            existing_cr = db.execute(
                """
                SELECT id FROM class_requests
                WHERE teacher_id = ?
                  AND LOWER(grade) = 'grade 10'
                  AND LOWER(section) = 'a'
                  AND status = 'OPEN';
                """,
                (teacher_row["id"],),
            ).fetchone()
            if existing_cr is None:
                db.execute(
                    """
                    INSERT INTO class_requests (
                        teacher_id, grade, section, subject, reason, status, created_at
                    )
                    VALUES (?, 'Grade 10', 'A', ?, ?, 'OPEN', ?);
                    """,
                    (teacher_row["id"], subject, reason, ts),
                )

        db.commit()
        return {"status": "ok", "scenario": scenario_id}

    if scenario_id == "published-cascade":
        target_date = _next_working_weekday(db, min_offset=0)
        date_str = target_date.isoformat()
        t8 = _get_user_by_email(db, "teacher8@school.edu")
        t2 = _get_user_by_email(db, "teacher2@school.edu")
        t9 = _get_user_by_email(db, "teacher9@school.edu")
        admin = _get_user_by_email(db, "admin@school.edu")

        # 1. Approved morning leaves for teacher8 & teacher2 -> generate & publish
        for absent_teacher in (t8, t2):
            existing_app = db.execute(
                """
                SELECT id FROM leave_requests
                WHERE teacher_id = ? AND start_date = ? AND status IN ('APPROVED', 'AUTO_ACTIVE');
                """,
                (absent_teacher["id"], date_str),
            ).fetchone()
            if existing_app is None:
                cur = db.execute(
                    """
                    INSERT INTO leave_requests (
                        teacher_id, leave_type, scope, start_date, end_date,
                        start_period, end_period, reason, status, is_unplanned,
                        admin_acknowledged, reviewed_by, reviewed_at, created_at
                    )
                    VALUES (?, 'FULL_DAY', 'FULL_DAY', ?, ?, 1, 11,
                            'Approved conference attendance', 'APPROVED', 0, 0, ?, ?, ?);
                    """,
                    (absent_teacher["id"], date_str, date_str, admin["id"], now_iso, now_iso),
                )
                leave_id = cur.lastrowid
                db.commit()
                generate_substitutions_for_leave(db, leave_id)

        # Publish all currently generated slots for these approved leaves
        unpublished_assigned = db.execute(
            """
            SELECT s.*, absent_u.full_name AS absent_teacher_name
            FROM substitutions s
            JOIN users absent_u ON absent_u.id = s.absent_teacher_id
            WHERE s.sub_date = ?
              AND s.status = 'ASSIGNED'
              AND COALESCE(s.is_published, 0) = 0
              AND s.absent_teacher_id IN (?, ?);
            """,
            (date_str, t8["id"], t2["id"]),
        ).fetchall()

        if unpublished_assigned:
            from main import create_notification

            db.execute(
                """
                UPDATE substitutions
                SET is_published = 1,
                    published_at = ?,
                    updated_at = ?
                WHERE sub_date = ?
                  AND status = 'ASSIGNED'
                  AND COALESCE(is_published, 0) = 0
                  AND absent_teacher_id IN (?, ?);
                """,
                (now_iso, now_iso, date_str, t8["id"], t2["id"]),
            )
            for sub in unpublished_assigned:
                if sub["substitute_teacher_id"] is not None:
                    create_notification(
                        db=db,
                        user_id=sub["substitute_teacher_id"],
                        title="New Substitution Duty",
                        message=(
                            f"You have been assigned to cover Period {sub['period_number']} "
                            f"({sub['grade']} - {sub['section']}, {sub['subject']}) on {date_str} "
                            f"for {sub['absent_teacher_name']}."
                        ),
                        notif_type="SUB_ASSIGNED",
                    )
            db.commit()

        # 2. Mid-day unplanned leave for teacher9 (P4-P8) -> generates new DRAFT slots alongside PUBLISHED slots
        existing_midday = db.execute(
            """
            SELECT id FROM leave_requests
            WHERE teacher_id = ? AND start_date = ? AND status = 'AUTO_ACTIVE';
            """,
            (t9["id"], date_str),
        ).fetchone()
        if existing_midday is None:
            cur = db.execute(
                """
                INSERT INTO leave_requests (
                    teacher_id, leave_type, scope, start_date, end_date,
                    start_period, end_period, reason, status, is_unplanned,
                    admin_acknowledged, created_at
                )
                VALUES (?, 'PERIOD_RANGE', 'SPECIFIC_PERIODS', ?, ?, 4, 8,
                        'Mid-day urgent departure (P4–P8)', 'AUTO_ACTIVE', 1, 0, ?);
                """,
                (t9["id"], date_str, date_str, now_iso),
            )
            midday_leave_id = cur.lastrowid
            db.commit()
            generate_substitutions_for_leave(db, midday_leave_id)

        db.commit()
        return {
            "status": "ok",
            "scenario": scenario_id,
            "date": date_str,
        }

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Unknown demo scenario '{scenario_id}'.",
    )
