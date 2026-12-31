"""
Separate SMS & WhatsApp notification module for V.S.B. Engineering College, Karur.
Supports Demo Mode (logs messages to SQLite notification_logs and app logger)
and a clean extension hook for live Twilio API delivery.
"""

from flask import current_app
from results import calculate_exam_summary


def build_result_message(college_name, student_name, register_no, exam_name, academic_year, summary):
    """Format the parent SMS / WhatsApp result notification message."""
    return (
        f"{college_name} Result Alert: {student_name} (Reg: {register_no}) - "
        f"{exam_name} ({academic_year}). "
        f"Total: {summary['total_obtained']}/{summary['total_max']} ({summary['percentage']}%), "
        f"Grade: {summary['overall_grade']}, Status: {summary['overall_result']}. "
        f"Log in to the student portal to download the PDF marksheet."
    )


def send_result_notifications(db, exam_id, student_ids, demo_mode=True):
    """
    Send SMS and WhatsApp result notifications to parents of the given students.
    In demo_mode=True, messages are logged to notification_logs without external calls.
    Returns the count of notification log entries created.
    """
    if not student_ids:
        return 0

    exam = db.execute("SELECT * FROM exams WHERE id = ?", (exam_id,)).fetchone()
    if not exam:
        return 0

    college_name = current_app.config.get("COLLEGE_NAME", "V.S.B. Engineering College, Karur")
    mode_label = "demo" if demo_mode else "live"
    sent_count = 0

    for stu_id in sorted(set(student_ids)):
        student = db.execute(
            """
            SELECT s.id, s.register_no, s.parent_whatsapp, u.name
            FROM students s
            JOIN users u ON u.id = s.user_id
            WHERE s.id = ?
            """,
            (stu_id,),
        ).fetchone()
        if not student:
            continue

        published_marks = db.execute(
            """
            SELECT m.marks_obtained, m.is_absent, sub.max_marks, sub.pass_marks
            FROM marks m
            JOIN subjects sub ON sub.id = m.subject_id
            WHERE m.student_id = ? AND m.exam_id = ? AND m.status = 'published'
            """,
            (stu_id, exam_id),
        ).fetchall()

        if not published_marks:
            continue

        summary = calculate_exam_summary(published_marks)
        message = build_result_message(
            college_name,
            student["name"],
            student["register_no"],
            exam["name"],
            exam["academic_year"],
            summary,
        )

        for channel in ("sms", "whatsapp"):
            status = "logged" if demo_mode else _dispatch_live(channel, student["parent_whatsapp"], message)
            if demo_mode:
                current_app.logger.info(
                    "[DEMO %s] To %s: %s", channel.upper(), student["parent_whatsapp"], message
                )

            db.execute(
                """
                INSERT INTO notification_logs (student_id, exam_id, channel, recipient, message, mode, status)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (stu_id, exam_id, channel, student["parent_whatsapp"], message, mode_label, status),
            )
            sent_count += 1

    db.commit()
    return sent_count


def _dispatch_live(channel, recipient, message):
    """
    Placeholder for live SMS/WhatsApp provider (e.g., Twilio).
    Configure TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, and sender numbers to enable.
    """
    # Live API integration would go here; fall back safely if unconfigured.
    return "not_configured"
