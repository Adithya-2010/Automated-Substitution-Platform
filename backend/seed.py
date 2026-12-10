import hashlib
import secrets

from main import _compute_is_cep, get_db_connection, init_db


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
    # (email, password, full_name, role, is_cep_qualified, department)
    users = [
        ("admin@school.edu", "admin123", "School Administrator", "ADMIN", 0, "Administration"),
        ("teacher1@school.edu", "teacher123", "Aarav Sharma", "TEACHER", 1, "Mathematics"),
        ("teacher2@school.edu", "teacher123", "Priya Nair", "TEACHER", 1, "Science"),
        ("teacher3@school.edu", "teacher123", "Rohan Verma", "TEACHER", 0, "English"),
        ("teacher4@school.edu", "teacher123", "Meera Iyer", "TEACHER", 0, "History"),
        ("teacher5@school.edu", "teacher123", "Kabir Patel", "TEACHER", 1, "Computer Science"),
    ]

    for email, password, full_name, role, is_cep_qualified, department in users:
        norm_email = email.strip().lower()
        conn.execute(
            """
            INSERT OR IGNORE INTO users (
                email, password_hash, full_name, role, is_cep_qualified, department
            )
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (
                norm_email,
                hash_password(password),
                full_name,
                role,
                is_cep_qualified,
                department,
            ),
        )
        conn.execute(
            """
            UPDATE users
            SET is_cep_qualified = ?,
                department = ?
            WHERE email = ?;
            """,
            (is_cep_qualified, department, norm_email),
        )

    rows = conn.execute("SELECT id, email FROM users;").fetchall()
    return {row["email"]: row["id"] for row in rows}


def seed_master_timetable(conn, user_ids: dict[str, int]) -> None:
    """Populate Monday-Friday (days 1-5), 11-period schedule with CEP sections (11-D/E/F)."""
    # (teacher_email, period_number, grade, section, subject, is_instructional)
    daily_template = [
        # Period 1 (08:30 - 09:10)
        ("teacher1@school.edu", 1, "Grade 11", "D", "Mathematics (CEP)", 1),
        ("teacher2@school.edu", 1, "Grade 11", "E", "Physics (CEP)", 1),
        ("teacher3@school.edu", 1, "Grade 9", "A", "English", 1),
        ("teacher4@school.edu", 1, "Grade 9", "B", "History", 1),
        # Period 2 (09:10 - 09:50)
        ("teacher1@school.edu", 2, "Grade 11", "E", "Mathematics (CEP)", 1),
        ("teacher2@school.edu", 2, "Grade 11", "D", "Physics (CEP)", 1),
        ("teacher3@school.edu", 2, "Grade 9", "B", "English", 1),
        ("teacher4@school.edu", 2, "Grade 9", "A", "History", 1),
        # Period 3 (09:50 - 10:30)
        ("teacher3@school.edu", 3, "Grade 10", "A", "English", 1),
        ("teacher4@school.edu", 3, "Grade 10", "B", "History", 1),
        ("teacher5@school.edu", 3, "Grade 11", "F", "Computer Science (CEP)", 1),
        # Period 4 (10:40 - 11:20)
        ("teacher1@school.edu", 4, "Grade 10", "A", "Mathematics", 1),
        ("teacher2@school.edu", 4, "Grade 10", "B", "Science", 1),
        ("teacher5@school.edu", 4, "Grade 11", "D", "Computer Science (CEP)", 1),
        # Period 5 (11:20 - 12:00)
        ("teacher1@school.edu", 5, "Grade 9", "A", "Mathematics", 1),
        ("teacher2@school.edu", 5, "Grade 9", "B", "Science", 1),
        ("teacher5@school.edu", 5, "Grade 11", "E", "Computer Science (CEP)", 1),
        # Period 6 (12:00 - 12:40)
        ("teacher3@school.edu", 6, "Grade 10", "B", "English", 1),
        ("teacher4@school.edu", 6, "Grade 10", "A", "History", 1),
        ("teacher5@school.edu", 6, "Grade 9", "B", "Computer Science", 1),
        # Period 7 (12:40 - 01:20)
        ("teacher1@school.edu", 7, "Grade 11", "F", "Mathematics (CEP)", 1),
        ("teacher3@school.edu", 7, "Grade 9", "A", "English", 1),
        ("teacher4@school.edu", 7, "Grade 9", "B", "History", 1),
        # Period 8 (01:50 - 02:30)
        ("teacher2@school.edu", 8, "Grade 11", "F", "Physics (CEP)", 1),
        ("teacher3@school.edu", 8, "Grade 10", "A", "English", 1),
        ("teacher4@school.edu", 8, "Grade 10", "B", "History", 1),
        # Period 9 (02:30 - 03:10) - Regular school ends
        ("teacher1@school.edu", 9, "Grade 10", "B", "Mathematics", 1),
        ("teacher2@school.edu", 9, "Grade 10", "A", "Science", 1),
        ("teacher4@school.edu", 9, "Grade 9", "A", "History", 1),
        ("teacher5@school.edu", 9, "Grade 9", "B", "Computer Science", 1),
        # Period 10 (03:20 - 04:00) - CEP Period
        ("teacher1@school.edu", 10, "Grade 11", "D", "CEP Math Problem Solving", 1),
        ("teacher2@school.edu", 10, "Grade 11", "E", "CEP Physics Lab", 1),
        ("teacher5@school.edu", 10, "Grade 11", "F", "CEP Coding Workshop", 1),
        # Period 11 (04:00 - 04:40) - CEP Period
        ("teacher1@school.edu", 11, "Grade 11", "E", "CEP Math Olympiad", 1),
        ("teacher2@school.edu", 11, "Grade 11", "F", "CEP Physics Clinic", 1),
        ("teacher5@school.edu", 11, "Grade 11", "D", "CEP Systems Lab", 1),
    ]

    for day_of_week in range(1, 6):
        for email, period, grade, section, subject, is_instructional in daily_template:
            # Mark Friday Period 9 for Grade 9 B as non-instructional Study Hall
            slot_subject = subject
            slot_instructional = is_instructional
            if day_of_week == 5 and period == 9 and grade == "Grade 9" and section == "B":
                slot_subject = "Study Hall"
                slot_instructional = 0

            is_cep = _compute_is_cep(period, grade, section)

            conn.execute(
                """
                INSERT OR IGNORE INTO master_timetable_slots (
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
                (
                    user_ids[email],
                    day_of_week,
                    period,
                    grade,
                    section,
                    slot_subject,
                    slot_instructional,
                    is_cep,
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
