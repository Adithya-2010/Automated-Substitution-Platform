import hashlib
import secrets

from main import get_db_connection, init_db


def hash_password(password: str) -> str:
    """Create a salted SHA-256 password hash."""
    salt = secrets.token_hex(16)
    digest = hashlib.sha256(f"{salt}:{password}".encode("utf-8")).hexdigest()
    return f"{salt}${digest}"


def seed_engine_settings(conn) -> None:
    """Insert the default single-row engine settings if not already present."""
    conn.execute(
        """
        INSERT OR IGNORE INTO engine_settings (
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


def seed_users(conn) -> dict[str, int]:
    """Insert demo admin and teacher accounts idempotently and return email -> id map."""
    users = [
        ("admin@school.edu", "admin123", "School Administrator", "ADMIN"),
        ("teacher1@school.edu", "teacher123", "Aarav Sharma", "TEACHER"),
        ("teacher2@school.edu", "teacher123", "Priya Nair", "TEACHER"),
        ("teacher3@school.edu", "teacher123", "Rohan Verma", "TEACHER"),
        ("teacher4@school.edu", "teacher123", "Meera Iyer", "TEACHER"),
        ("teacher5@school.edu", "teacher123", "Kabir Patel", "TEACHER"),
    ]

    for email, password, full_name, role in users:
        conn.execute(
            """
            INSERT OR IGNORE INTO users (email, password_hash, full_name, role)
            VALUES (?, ?, ?, ?);
            """,
            (email.strip().lower(), hash_password(password), full_name, role),
        )

    rows = conn.execute("SELECT id, email FROM users;").fetchall()
    return {row["email"]: row["id"] for row in rows}


def seed_master_timetable(conn, user_ids: dict[str, int]) -> None:
    """Populate Monday-Friday (days 1-5), periods 1-6 for Grades 9 and 10."""
    # (teacher_email, period_number, grade, section, subject, is_instructional)
    daily_template = [
        # Period 1
        ("teacher1@school.edu", 1, "Grade 10", "A", "Mathematics", 1),
        ("teacher2@school.edu", 1, "Grade 10", "B", "Science", 1),
        ("teacher3@school.edu", 1, "Grade 9", "A", "English", 1),
        ("teacher4@school.edu", 1, "Grade 9", "B", "History", 1),
        # Period 2
        ("teacher1@school.edu", 2, "Grade 10", "B", "Mathematics", 1),
        ("teacher2@school.edu", 2, "Grade 10", "A", "Science", 1),
        ("teacher3@school.edu", 2, "Grade 9", "B", "English", 1),
        ("teacher4@school.edu", 2, "Grade 9", "A", "History", 1),
        # Period 3
        ("teacher3@school.edu", 3, "Grade 9", "A", "English", 1),
        ("teacher4@school.edu", 3, "Grade 9", "B", "History", 1),
        ("teacher5@school.edu", 3, "Grade 10", "A", "Computer Science", 1),
        # Period 4
        ("teacher1@school.edu", 4, "Grade 10", "A", "Mathematics", 1),
        ("teacher2@school.edu", 4, "Grade 10", "B", "Science", 1),
        ("teacher5@school.edu", 4, "Grade 9", "A", "Computer Science", 1),
        # Period 5
        ("teacher1@school.edu", 5, "Grade 9", "A", "Mathematics", 1),
        ("teacher2@school.edu", 5, "Grade 9", "B", "Science", 1),
        ("teacher5@school.edu", 5, "Grade 10", "B", "Computer Science", 1),
        # Period 6
        ("teacher3@school.edu", 6, "Grade 10", "A", "English", 1),
        ("teacher4@school.edu", 6, "Grade 10", "B", "History", 1),
        ("teacher5@school.edu", 6, "Grade 9", "B", "Computer Science", 1),
    ]

    for day_of_week in range(1, 6):
        for email, period, grade, section, subject, is_instructional in daily_template:
            # Mark Friday Period 6 for Grade 9 B as non-instructional Study Hall
            slot_subject = subject
            slot_instructional = is_instructional
            if day_of_week == 5 and period == 6 and grade == "Grade 9" and section == "B":
                slot_subject = "Study Hall"
                slot_instructional = 0

            conn.execute(
                """
                INSERT OR IGNORE INTO master_timetable_slots (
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
                (
                    user_ids[email],
                    day_of_week,
                    period,
                    grade,
                    section,
                    slot_subject,
                    slot_instructional,
                ),
            )


def seed_database() -> None:
    """Initialize schema and populate idempotent seed data."""
    init_db()
    conn = get_db_connection()
    try:
        seed_engine_settings(conn)
        user_ids = seed_users(conn)
        seed_master_timetable(conn, user_ids)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    seed_database()
    print("Database seeded successfully.")
