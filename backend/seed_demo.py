from datetime import date as dt_date, datetime, timedelta, timezone
import sqlite3

import main
from main import (
    _evaluate_candidates_for_slot,
    _ensure_engine_settings_row,
    create_notification,
    generate_substitutions_for_leave,
    get_db_connection,
    init_db,
    notify_all_admins,
)
from seed import (
    ACCOUNTS,
    seed_calendar_examples,
    seed_engine_settings,
    seed_master_timetable,
    seed_users,
)


def _find_demo_date(conn: sqlite3.Connection) -> dt_date:
    """Return today if it is a non-holiday Mon-Fri weekday, else the next working weekday."""
    holidays = {
        row["holiday_date"]
        for row in conn.execute("SELECT holiday_date FROM holidays;").fetchall()
    }
    candidate = dt_date.today()
    for _ in range(30):
        if candidate.isoweekday() <= 5 and candidate.isoformat() not in holidays:
            return candidate
        candidate += timedelta(days=1)
    return dt_date.today()


def _past_working_weekdays(
    conn: sqlite3.Connection, before_date: dt_date, count: int = 5
) -> list[dt_date]:
    """Return the most recent `count` Mon-Fri weekdays strictly before `before_date`."""
    holidays = {
        row["holiday_date"]
        for row in conn.execute("SELECT holiday_date FROM holidays;").fetchall()
    }
    results: list[dt_date] = []
    cursor = before_date - timedelta(days=1)
    while len(results) < count:
        if cursor.isoweekday() <= 5 and cursor.isoformat() not in holidays:
            results.append(cursor)
        cursor -= timedelta(days=1)
    results.reverse()
    return results


def _clear_database(conn: sqlite3.Connection) -> None:
    """Clear transactional and baseline tables before re-seeding."""
    conn.execute("DELETE FROM direct_messages;")
    conn.execute("DELETE FROM notifications;")
    conn.execute("DELETE FROM substitution_assignments;")
    conn.execute("DELETE FROM substitution_runs;")
    conn.execute("DELETE FROM substitutions;")
    conn.execute("DELETE FROM leave_period_items;")
    conn.execute("DELETE FROM leave_requests;")
    conn.execute("DELETE FROM class_requests;")
    conn.execute("DELETE FROM holidays;")
    conn.execute("DELETE FROM working_saturdays;")
    conn.execute("DELETE FROM master_timetable_slots;")
    conn.execute("DELETE FROM engine_settings;")


def seed_demo_dataset() -> None:
    """Reset the database and populate a realistic live-presentation dataset."""
    init_db()
    conn = get_db_connection()
    orig_email_enabled = main.EMAIL_ENABLED
    main.EMAIL_ENABLED = False

    try:
        _clear_database(conn)

        # 1. Base dataset: 2 Admins (Super Admin + Coordinator), 12 Teachers (6 CEP + 6 Std), 330 slots
        seed_engine_settings(conn)
        user_ids = seed_users(conn)
        seed_master_timetable(conn, user_ids)
        holiday_dt, reg_sat_dt, cep_sat_dt = seed_calendar_examples(conn)
        conn.commit()

        admin_id = user_ids["admin@school.edu"]
        coord_id = user_ids["coordinator@school.edu"]
        t1_id = user_ids["teacher1@school.edu"]
        t2_id = user_ids["teacher2@school.edu"]
        t7_id = user_ids["teacher7@school.edu"]
        t8_id = user_ids["teacher8@school.edu"]
        t9_id = user_ids["teacher9@school.edu"]
        t10_id = user_ids["teacher10@school.edu"]
        t11_id = user_ids["teacher11@school.edu"]

        demo_date = _find_demo_date(conn)
        demo_date_str = demo_date.isoformat()
        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.isoformat()

        # 2. Competing Voluntary Class Requests (Grade 10 - A, staggered 2 hours apart)
        earlier_iso = (now_dt - timedelta(hours=3)).isoformat()
        later_iso = (now_dt - timedelta(hours=1)).isoformat()
        conn.execute(
            """
            INSERT INTO class_requests (
                teacher_id, grade, section, subject, reason, status, created_at
            )
            VALUES (?, 'Grade 10', 'A', 'English',
                    'Extra grammar & essay workshop (earliest request)', 'OPEN', ?);
            """,
            (t7_id, earlier_iso),
        )
        conn.execute(
            """
            INSERT INTO class_requests (
                teacher_id, grade, section, subject, reason, status, created_at
            )
            VALUES (?, 'Grade 10', 'A', 'Mathematics',
                    'Algebra revision session (submitted 2h later)', 'OPEN', ?);
            """,
            (t8_id, later_iso),
        )
        conn.commit()

        # 3. Historical Analytics Depth across past 5 working days (PUBLISHED + ACKNOWLEDGED)
        past_dates = _past_working_weekdays(conn, demo_date, count=5)
        historical_teachers = [t8_id, t10_id, t11_id, t2_id, t8_id]
        for past_dt, absent_tid in zip(past_dates, historical_teachers):
            past_str = past_dt.isoformat()
            past_iso = datetime(
                past_dt.year, past_dt.month, past_dt.day, 9, 0, tzinfo=timezone.utc
            ).isoformat()
            cur = conn.execute(
                """
                INSERT INTO leave_requests (
                    teacher_id, leave_type, scope, start_date, end_date,
                    start_period, end_period, reason, status, is_unplanned,
                    admin_acknowledged, reviewed_by, reviewed_at, created_at
                )
                VALUES (?, 'FULL_DAY', 'FULL_DAY', ?, ?, 1, 11,
                        'Approved academic workshop', 'APPROVED', 0, 0, ?, ?, ?);
                """,
                (absent_tid, past_str, past_str, admin_id, past_iso, past_iso),
            )
            past_leave_id = cur.lastrowid
            conn.commit()
            generate_substitutions_for_leave(conn, past_leave_id)

            conn.execute(
                """
                UPDATE substitutions
                SET status = CASE
                        WHEN substitute_teacher_id IS NOT NULL THEN 'ACKNOWLEDGED'
                        ELSE status
                    END,
                    is_published = 1,
                    published_at = ?,
                    acknowledged_at = CASE
                        WHEN substitute_teacher_id IS NOT NULL THEN ?
                        ELSE NULL
                    END,
                    updated_at = ?
                WHERE leave_id = ?;
                """,
                (past_iso, past_iso, past_iso, past_leave_id),
            )
            conn.commit()

        # 4. Live-Demo Day Leaves on demo_date
        # 4a. Approved FULL_DAY planned leave for CEP teacher (teacher2) -> PUBLISHED mix
        cur = conn.execute(
            """
            INSERT INTO leave_requests (
                teacher_id, leave_type, scope, start_date, end_date,
                start_period, end_period, reason, status, is_unplanned,
                admin_acknowledged, reviewed_by, reviewed_at, created_at
            )
            VALUES (?, 'FULL_DAY', 'FULL_DAY', ?, ?, 1, 11,
                    'Inter-school Physics symposium', 'APPROVED', 0, 0, ?, ?, ?);
            """,
            (t2_id, demo_date_str, demo_date_str, admin_id, now_iso, now_iso),
        )
        approved_cep_leave_id = cur.lastrowid
        conn.commit()
        generate_substitutions_for_leave(conn, approved_cep_leave_id)

        # Publish all assigned slots from teacher2's approved leave
        published_rows = conn.execute(
            """
            SELECT id, substitute_teacher_id
            FROM substitutions
            WHERE leave_id = ? AND status = 'ASSIGNED'
            ORDER BY period_number ASC;
            """,
            (approved_cep_leave_id,),
        ).fetchall()

        conn.execute(
            """
            UPDATE substitutions
            SET is_published = 1,
                published_at = ?,
                updated_at = ?
            WHERE leave_id = ? AND status = 'ASSIGNED';
            """,
            (now_iso, now_iso, approved_cep_leave_id),
        )
        # Mark the first published slot as ACKNOWLEDGED by the teacher, leaving others ASSIGNED
        if published_rows:
            conn.execute(
                """
                UPDATE substitutions
                SET status = 'ACKNOWLEDGED',
                    acknowledged_at = ?,
                    updated_at = ?
                WHERE id = ?;
                """,
                (now_iso, now_iso, published_rows[0]["id"]),
            )
        conn.commit()

        # 4b. PENDING custom period-range leave (P2-P4) with a Teacher-Proposed Substitute
        cur = conn.execute(
            """
            INSERT INTO leave_requests (
                teacher_id, leave_type, scope, start_date, end_date,
                start_period, end_period, reason, status, is_unplanned,
                admin_acknowledged, created_at
            )
            VALUES (?, 'PERIOD_RANGE', 'SPECIFIC_PERIODS', ?, ?, 2, 4,
                    'Dental appointment (Periods 2-4)', 'PENDING', 0, 0, ?);
            """,
            (t10_id, demo_date_str, demo_date_str, now_iso),
        )
        pending_leave_id = cur.lastrowid

        settings = dict(_ensure_engine_settings_row(conn))
        t10_slots = conn.execute(
            """
            SELECT id, period_number, grade, section, subject, COALESCE(is_cep, 0) AS is_cep
            FROM master_timetable_slots
            WHERE teacher_id = ? AND day_of_week = ? AND is_instructional = 1
              AND period_number BETWEEN 2 AND 4
            ORDER BY period_number ASC;
            """,
            (t10_id, demo_date.isoweekday()),
        ).fetchall()
        proposed_sub_name = None
        for slot in t10_slots:
            cands = _evaluate_candidates_for_slot(
                db=conn,
                sub_date=demo_date_str,
                day_of_week=demo_date.isoweekday(),
                period_number=slot["period_number"],
                absent_teacher_id=t10_id,
                grade=slot["grade"],
                section=slot["section"],
                settings=settings,
                sat_mode=None,
                is_cep_slot=slot["is_cep"] == 1,
                subject=slot["subject"],
                include_over_cap=True,
            )
            if cands:
                picked = cands[0]
                conn.execute(
                    """
                    INSERT INTO leave_period_items (
                        leave_request_id, leave_date, period_number,
                        master_slot_id, recommended_teacher_id
                    )
                    VALUES (?, ?, ?, ?, ?);
                    """,
                    (
                        pending_leave_id,
                        demo_date_str,
                        slot["period_number"],
                        slot["id"],
                        picked["teacher_id"],
                    ),
                )
                if proposed_sub_name is None:
                    proposed_sub_name = picked["full_name"]
                break

        # 4c. AUTO_ACTIVE unplanned leave (P1-P6) for Standard teacher (teacher9) -> DRAFT slots
        cur = conn.execute(
            """
            INSERT INTO leave_requests (
                teacher_id, leave_type, scope, start_date, end_date,
                start_period, end_period, reason, status, is_unplanned,
                admin_acknowledged, created_at
            )
            VALUES (?, 'PERIOD_RANGE', 'SPECIFIC_PERIODS', ?, ?, 1, 6,
                    'Urgent morning family emergency (Unplanned)', 'AUTO_ACTIVE', 1, 0, ?);
            """,
            (t9_id, demo_date_str, demo_date_str, now_iso),
        )
        unplanned_std_leave_id = cur.lastrowid
        conn.commit()
        generate_substitutions_for_leave(conn, unplanned_std_leave_id)

        # Guarantee at least 1 UNCOVERED draft slot on demo_date for manual override demo
        uncovered_count = conn.execute(
            "SELECT COUNT(*) FROM substitutions WHERE sub_date = ? AND status = 'UNCOVERED';",
            (demo_date_str,),
        ).fetchone()[0]
        if uncovered_count == 0:
            last_draft = conn.execute(
                """
                SELECT id FROM substitutions
                WHERE sub_date = ? AND COALESCE(is_published, 0) = 0
                ORDER BY period_number DESC
                LIMIT 1;
                """,
                (demo_date_str,),
            ).fetchone()
            if last_draft is not None:
                conn.execute(
                    """
                    UPDATE substitutions
                    SET substitute_teacher_id = NULL,
                        status = 'UNCOVERED',
                        score = NULL,
                        score_breakdown = 'No eligible teachers available within workload limits',
                        is_class_request = 0,
                        updated_at = ?
                    WHERE id = ?;
                    """,
                    (now_iso, last_draft["id"]),
                )
                conn.commit()

        # 5. Direct Messages (with unread items for immediate badge demo)
        sub_note = (
            f"I proposed {proposed_sub_name} to cover my class."
            if proposed_sub_name
            else "Please let me know if a substitute is available."
        )
        dm_rows = [
            (
                t10_id,
                coord_id,
                f"Hi Coordinator, I submitted a P2–P4 leave request for {demo_date_str}. {sub_note}",
                1,
                (now_dt - timedelta(minutes=55)).isoformat(),
            ),
            (
                coord_id,
                t10_id,
                "Thanks Divya, I see your request in Leave Approvals and will review it shortly.",
                1,
                (now_dt - timedelta(minutes=40)).isoformat(),
            ),
            (
                t10_id,
                coord_id,
                "Appreciate it! Let me know if you need the lesson plan notes.",
                0,
                (now_dt - timedelta(minutes=18)).isoformat(),
            ),
            (
                t7_id,
                t8_id,
                "Hi Meera, I saw we both have Grade 10-A Class Requests open. Happy to coordinate topics!",
                1,
                (now_dt - timedelta(minutes=30)).isoformat(),
            ),
            (
                t8_id,
                t7_id,
                "Sounds good Rohan! Go ahead and take the grammar slot first, I can cover revision next time.",
                0,
                (now_dt - timedelta(minutes=12)).isoformat(),
            ),
        ]
        for sender_id, recipient_id, body, is_read, ts in dm_rows:
            conn.execute(
                """
                INSERT INTO direct_messages (sender_id, recipient_id, body, is_read, created_at)
                VALUES (?, ?, ?, ?, ?);
                """,
                (sender_id, recipient_id, body, is_read, ts),
            )

        # 6. Unread Notifications for Admin, Coordinator, and Teacher accounts
        notify_all_admins(
            db=conn,
            title="Urgent: Unplanned Leave Notice",
            message=(
                f"Arjun Menon filed an unplanned Periods P1–P6 leave for {demo_date_str}. "
                "Draft substitutions are queued on the Substitution Board."
            ),
            notif_type="UNPLANNED_LEAVE",
        )
        notify_all_admins(
            db=conn,
            title="New Leave Request",
            message=(
                f"Divya Kapoor submitted a Periods P2–P4 planned leave request for {demo_date_str}."
            ),
            notif_type="LEAVE_SUBMITTED",
        )
        create_notification(
            db=conn,
            user_id=coord_id,
            title="New Message from Divya Kapoor",
            message="Appreciate it! Let me know if you need the lesson plan notes.",
            notif_type="DIRECT_MESSAGE",
        )
        create_notification(
            db=conn,
            user_id=t7_id,
            title="New Message from Meera Iyer",
            message="Sounds good Rohan! Go ahead and take the grammar slot first, I can cover revision next time.",
            notif_type="DIRECT_MESSAGE",
        )
        create_notification(
            db=conn,
            user_id=t1_id,
            title="New Substitution Duty",
            message=(
                f"You have a published relief assignment on {demo_date_str}. "
                "Please review and acknowledge on My Timetable."
            ),
            notif_type="SUB_ASSIGNED",
        )
        create_notification(
            db=conn,
            user_id=t7_id,
            title="Class Request Active",
            message=(
                "Your Grade 10 - A voluntary Class Request is OPEN and prioritized "
                "for upcoming substitution matching."
            ),
            notif_type="CLASS_REQUEST_OPEN",
        )
        conn.commit()

        # Gather summary counts
        slot_count = conn.execute(
            "SELECT COUNT(*) FROM master_timetable_slots;"
        ).fetchone()[0]
        leave_count = conn.execute("SELECT COUNT(*) FROM leave_requests;").fetchone()[0]
        proposed_count = conn.execute(
            "SELECT COUNT(*) FROM leave_period_items WHERE recommended_teacher_id IS NOT NULL;"
        ).fetchone()[0]
        cr_count = conn.execute("SELECT COUNT(*) FROM class_requests;").fetchone()[0]
        dm_count = conn.execute("SELECT COUNT(*) FROM direct_messages;").fetchone()[0]
        demo_sub_rows = conn.execute(
            """
            SELECT status, COALESCE(is_published, 0) AS is_published
            FROM substitutions
            WHERE sub_date = ?;
            """,
            (demo_date_str,),
        ).fetchall()
        total_subs_all = conn.execute("SELECT COUNT(*) FROM substitutions;").fetchone()[0]
        notif_count = conn.execute("SELECT COUNT(*) FROM notifications;").fetchone()[0]

        published_cnt = sum(1 for r in demo_sub_rows if r["is_published"] == 1)
        acked_cnt = sum(1 for r in demo_sub_rows if r["status"] == "ACKNOWLEDGED")
        draft_cnt = sum(
            1
            for r in demo_sub_rows
            if r["is_published"] == 0 and r["status"] == "ASSIGNED"
        )
        uncov_cnt = sum(1 for r in demo_sub_rows if r["status"] == "UNCOVERED")

        print("\n=== Demo Presentation Dataset Seeded ===")
        print(f"Target Demo Date:        {demo_date_str}")
        print(f"Accounts Seeded:         {len(ACCOUNTS)} (2 Admins: 1 Super Admin + 1 Coordinator, 12 Teachers: 6 CEP + 6 Std)")
        print(f"Master Timetable Slots:  {slot_count}")
        print(f"Upcoming Holiday:        {holiday_dt} (Founder's Day)")
        print(f"Working Saturdays:       {reg_sat_dt} (REGULAR), {cep_sat_dt} (CEP_ONLY)")
        print(f"Leave Requests Total:    {leave_count} (includes APPROVED, PENDING P2-P4, AUTO_ACTIVE P1-P6)")
        print(f"Proposed Sub Items:      {proposed_count}")
        print(f"Open Class Requests:     {cr_count} (2 competing Grade 10-A requests)")
        print(f"Direct Messages Seeded:  {dm_count} (2 unread)")
        print(
            f"Demo-Day Substitutions:  {len(demo_sub_rows)} "
            f"(Published={published_cnt}, Acked={acked_cnt}, Draft={draft_cnt}, Uncovered={uncov_cnt})"
        )
        print(f"All-Time Substitutions:  {total_subs_all} (includes 5 past working days)")
        print(f"Unread Notifications:    {notif_count}")
        print("\n=== Quick Login Credentials ===")
        print("Super Admin:      admin@school.edu       / admin123")
        print("Coordinator:      coordinator@school.edu / admin123")
        print("CEP Teacher:      teacher1@school.edu    / teacher123")
        print("Standard Teacher: teacher7@school.edu    / teacher123")
    except Exception:
        conn.rollback()
        raise
    finally:
        main.EMAIL_ENABLED = orig_email_enabled
        conn.close()


if __name__ == "__main__":
    seed_demo_dataset()
