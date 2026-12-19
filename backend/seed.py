from datetime import date, timedelta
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


ACCOUNTS = [
    ("admin@school.edu", "admin123", "School Administrator", "ADMIN", 0, "Administration", 1),
    ("coordinator@school.edu", "admin123", "Substitution Coordinator", "ADMIN", 0, "Administration", 0),
    # 6 CEP-Qualified Teachers (is_cep_qualified = 1)
    ("teacher1@school.edu", "teacher123", "Aarav Sharma", "TEACHER", 1, "Mathematics", 0),
    ("teacher2@school.edu", "teacher123", "Priya Nair", "TEACHER", 1, "Physics", 0),
    ("teacher3@school.edu", "teacher123", "Vikram Rao", "TEACHER", 1, "Chemistry", 0),
    ("teacher4@school.edu", "teacher123", "Ananya Sen", "TEACHER", 1, "Biology", 0),
    ("teacher5@school.edu", "teacher123", "Kabir Patel", "TEACHER", 1, "Computer Science", 0),
    ("teacher6@school.edu", "teacher123", "Sneha Kulkarni", "TEACHER", 1, "Economics", 0),
    # 6 Regular Senior Faculty (is_cep_qualified = 0)
    ("teacher7@school.edu", "teacher123", "Rohan Verma", "TEACHER", 0, "English", 0),
    ("teacher8@school.edu", "teacher123", "Meera Iyer", "TEACHER", 0, "Mathematics", 0),
    ("teacher9@school.edu", "teacher123", "Arjun Menon", "TEACHER", 0, "Physics", 0),
    ("teacher10@school.edu", "teacher123", "Divya Kapoor", "TEACHER", 0, "Chemistry", 0),
    ("teacher11@school.edu", "teacher123", "Siddharth Joshi", "TEACHER", 0, "Biology", 0),
    ("teacher12@school.edu", "teacher123", "Neha Desai", "TEACHER", 0, "Economics", 0),
]


def seed_users(conn) -> dict[str, int]:
    """Insert demo admin (Super Admin + Coordinator) and 12 teacher accounts idempotently."""
    for (
        email,
        password,
        full_name,
        role,
        is_cep_qualified,
        department,
        is_super_admin,
    ) in ACCOUNTS:
        norm_email = email.strip().lower()
        conn.execute(
            """
            INSERT OR IGNORE INTO users (
                email, password_hash, full_name, role,
                is_cep_qualified, department, is_super_admin
            )
            VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (
                norm_email,
                hash_password(password),
                full_name,
                role,
                is_cep_qualified,
                department,
                is_super_admin,
            ),
        )
        conn.execute(
            """
            UPDATE users
            SET full_name = ?,
                is_cep_qualified = ?,
                department = ?,
                is_super_admin = ?
            WHERE email = ?;
            """,
            (full_name, is_cep_qualified, department, is_super_admin, norm_email),
        )

    rows = conn.execute("SELECT id, email FROM users;").fetchall()
    return {row["email"]: row["id"] for row in rows}


def seed_master_timetable(conn, user_ids: dict[str, int]) -> None:
    """Populate conflict-free Mon-Fri 11-period master timetable for all 12 teachers."""
    # Group A: 6 CEP-Qualified Teachers teaching 11-D, 11-E, 11-F across P1..P11
    # Each teacher has 5-6 periods/day and max 2 consecutive periods.
    cep_period_teachers = {
        1: ["teacher1@school.edu", "teacher2@school.edu", "teacher4@school.edu"],
        2: ["teacher1@school.edu", "teacher3@school.edu", "teacher5@school.edu"],
        3: ["teacher2@school.edu", "teacher3@school.edu", "teacher6@school.edu"],
        4: ["teacher1@school.edu", "teacher4@school.edu", "teacher5@school.edu"],
        5: ["teacher1@school.edu", "teacher3@school.edu", "teacher6@school.edu"],
        6: ["teacher2@school.edu", "teacher3@school.edu", "teacher5@school.edu"],
        7: ["teacher2@school.edu", "teacher4@school.edu", "teacher6@school.edu"],
        8: ["teacher1@school.edu", "teacher4@school.edu", "teacher5@school.edu"],
        9: ["teacher2@school.edu", "teacher3@school.edu", "teacher6@school.edu"],
        10: ["teacher1@school.edu", "teacher3@school.edu", "teacher5@school.edu"],
        11: ["teacher2@school.edu", "teacher4@school.edu", "teacher6@school.edu"],
    }
    cep_sections = [("Grade 11", "D"), ("Grade 11", "E"), ("Grade 11", "F")]

    # Group B: 6 Regular Senior Faculty teaching 9-A, 9-B, 10-A, 10-B, 11-A, 11-B across P1..P9
    # Each teacher has 5-6 periods/day and max 2 consecutive periods.
    regular_period_slots = {
        1: [
            ("teacher7@school.edu", "Grade 9", "A"),
            ("teacher8@school.edu", "Grade 9", "B"),
            ("teacher10@school.edu", "Grade 10", "A"),
            ("teacher11@school.edu", "Grade 10", "B"),
        ],
        2: [
            ("teacher7@school.edu", "Grade 10", "A"),
            ("teacher9@school.edu", "Grade 10", "B"),
            ("teacher10@school.edu", "Grade 11", "A"),
            ("teacher12@school.edu", "Grade 11", "B"),
        ],
        3: [
            ("teacher8@school.edu", "Grade 9", "A"),
            ("teacher9@school.edu", "Grade 9", "B"),
            ("teacher11@school.edu", "Grade 11", "A"),
        ],
        4: [
            ("teacher7@school.edu", "Grade 9", "B"),
            ("teacher8@school.edu", "Grade 10", "B"),
            ("teacher12@school.edu", "Grade 11", "B"),
        ],
        5: [
            ("teacher7@school.edu", "Grade 9", "A"),
            ("teacher9@school.edu", "Grade 10", "A"),
            ("teacher10@school.edu", "Grade 11", "A"),
            ("teacher12@school.edu", "Grade 11", "B"),
        ],
        6: [
            ("teacher8@school.edu", "Grade 9", "B"),
            ("teacher9@school.edu", "Grade 10", "A"),
            ("teacher11@school.edu", "Grade 10", "B"),
        ],
        7: [
            ("teacher7@school.edu", "Grade 9", "A"),
            ("teacher8@school.edu", "Grade 10", "B"),
            ("teacher10@school.edu", "Grade 11", "A"),
            ("teacher12@school.edu", "Grade 11", "B"),
        ],
        8: [
            ("teacher7@school.edu", "Grade 9", "B"),
            ("teacher9@school.edu", "Grade 10", "A"),
            ("teacher11@school.edu", "Grade 11", "A"),
            ("teacher12@school.edu", "Grade 11", "B"),
        ],
        9: [
            ("teacher8@school.edu", "Grade 9", "A"),
            ("teacher9@school.edu", "Grade 9", "B"),
            ("teacher10@school.edu", "Grade 10", "A"),
            ("teacher11@school.edu", "Grade 10", "B"),
        ],
    }

    dept_by_email = {acc[0].lower(): acc[5] for acc in ACCOUNTS}

    for day_of_week in range(1, 6):
        # Insert CEP slots (rotate section assignment by day_of_week for variety)
        for period, teachers in cep_period_teachers.items():
            for idx, email in enumerate(teachers):
                grade, section = cep_sections[(idx + day_of_week - 1) % len(cep_sections)]
                dept = dept_by_email[email]
                subject = f"CEP {dept}" if period >= 10 else f"{dept} (CEP)"
                is_cep = _compute_is_cep(period, grade, section, 1)
                conn.execute(
                    """
                    INSERT OR IGNORE INTO master_timetable_slots (
                        teacher_id, day_of_week, period_number,
                        grade, section, subject, is_instructional, is_cep
                    )
                    VALUES (?, ?, ?, ?, ?, ?, 1, ?);
                    """,
                    (user_ids[email], day_of_week, period, grade, section, subject, is_cep),
                )

        # Insert Regular Senior Faculty slots
        for period, entries in regular_period_slots.items():
            for email, grade, section in entries:
                subject = dept_by_email[email]
                is_instructional = 1
                if day_of_week == 5 and period == 9 and grade == "Grade 9" and section == "B":
                    subject = "Study Hall"
                    is_instructional = 0

                is_cep = _compute_is_cep(period, grade, section, 0)
                conn.execute(
                    """
                    INSERT OR IGNORE INTO master_timetable_slots (
                        teacher_id, day_of_week, period_number,
                        grade, section, subject, is_instructional, is_cep
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        user_ids[email],
                        day_of_week,
                        period,
                        grade,
                        section,
                        subject,
                        is_instructional,
                        is_cep,
                    ),
                )


def seed_calendar_examples(conn) -> tuple[str, str, str]:
    """Seed 1 upcoming Holiday, 1 Regular Working Saturday, and 1 CEP-Only Working Saturday."""
    today = date.today()
    days_until_sat = (5 - today.weekday()) % 7
    if days_until_sat == 0:
        days_until_sat = 7

    regular_sat = today + timedelta(days=days_until_sat)
    cep_sat = regular_sat + timedelta(days=7)

    # Upcoming weekday holiday (next Wednesday)
    days_until_wed = (2 - today.weekday()) % 7
    if days_until_wed == 0:
        days_until_wed = 7
    upcoming_holiday = today + timedelta(days=days_until_wed)

    conn.execute(
        """
        INSERT OR IGNORE INTO holidays (holiday_date, label)
        VALUES (?, ?);
        """,
        (upcoming_holiday.isoformat(), "Founder's Day"),
    )

    conn.execute(
        """
        INSERT OR IGNORE INTO working_saturdays (sat_date, day_of_week, mode, note)
        VALUES (?, ?, 'REGULAR', ?);
        """,
        (
            regular_sat.isoformat(),
            1,
            "Regular Working Saturday (Follows Monday Timetable)",
        ),
    )

    conn.execute(
        """
        INSERT OR IGNORE INTO working_saturdays (sat_date, day_of_week, mode, note)
        VALUES (?, ?, 'CEP_ONLY', ?);
        """,
        (
            cep_sat.isoformat(),
            3,
            "Special CEP-Only Saturday (CEP Faculty & Sections Only, Ends 03:10 PM)",
        ),
    )

    return upcoming_holiday.isoformat(), regular_sat.isoformat(), cep_sat.isoformat()


def seed_database() -> None:
    """Initialize schema and populate idempotent seed data."""
    init_db()
    conn = get_db_connection()
    try:
        seed_engine_settings(conn)
        user_ids = seed_users(conn)
        seed_master_timetable(conn, user_ids)
        holiday_dt, reg_sat_dt, cep_sat_dt = seed_calendar_examples(conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    print("\n=== Seeded Accounts ===")
    print(f"{'Email':<24} {'Password':<12} {'Tier':<12} {'Department':<18} {'CEP'}")
    print("-" * 76)
    for email, password, _name, role, is_cep, dept, is_super in ACCOUNTS:
        cep_label = "YES" if is_cep else "NO"
        tier_label = (
            "SUPER ADMIN"
            if role == "ADMIN" and is_super == 1
            else "COORDINATOR"
            if role == "ADMIN"
            else "TEACHER"
        )
        print(f"{email:<24} {password:<12} {tier_label:<12} {dept:<18} {cep_label}")
    print("-" * 76)
    print(f"Upcoming Holiday:        {holiday_dt} (Founder's Day)")
    print(f"Regular Working Sat:     {reg_sat_dt} (Follows Monday)")
    print(f"CEP-Only Working Sat:    {cep_sat_dt} (Follows Wednesday)")
    print("Database seeded successfully.")


if __name__ == "__main__":
    seed_database()
