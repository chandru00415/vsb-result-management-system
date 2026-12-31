"""
Tests for Module 1: Flask app, SQLite schema, triggers, and fake seed data.
"""

import sqlite3
import pytest
from app import create_app
from db import get_connection


@pytest.fixture
def app(tmp_path):
    db_file = tmp_path / "test_vsb.db"
    upload_dir = tmp_path / "private_uploads"
    application = create_app({
        "TESTING": True,
        "DATABASE_PATH": str(db_file),
        "PRIVATE_UPLOAD_FOLDER": str(upload_dir),
    })
    return application


@pytest.fixture
def client(app):
    return app.test_client()


def test_home_page_and_logo(client):
    res = client.get("/")
    assert res.status_code == 200
    assert b"V.S.B. Engineering College, Karur" in res.data

    logo_res = client.get("/static/images/vsb_logo.png")
    assert logo_res.status_code == 200


def test_seed_data_counts(app):
    conn = get_connection(app.config["DATABASE_PATH"])
    try:
        assert conn.execute("SELECT COUNT(*) FROM classes").fetchone()[0] == 11
        assert conn.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM users WHERE role = 'principal'").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM users WHERE role = 'staff'").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM users WHERE role = 'student'").fetchone()[0] == 6
        assert conn.execute("SELECT COUNT(*) FROM students").fetchone()[0] == 6
        assert conn.execute("SELECT COUNT(*) FROM subjects").fetchone()[0] == 5
        assert conn.execute("SELECT COUNT(*) FROM staff_subjects").fetchone()[0] == 5
        assert conn.execute("SELECT COUNT(*) FROM exams").fetchone()[0] == 1
    finally:
        conn.close()


def test_marks_triggers_and_absent_rule(app):
    conn = get_connection(app.config["DATABASE_PATH"])
    try:
        student_id = conn.execute("SELECT id FROM students LIMIT 1").fetchone()[0]
        subject_id = conn.execute("SELECT id FROM subjects LIMIT 1").fetchone()[0]
        exam_id = conn.execute("SELECT id FROM exams LIMIT 1").fetchone()[0]
        staff_id = conn.execute("SELECT id FROM users WHERE role = 'staff' LIMIT 1").fetchone()[0]

        # 1. Block marks > max_marks (100)
        with pytest.raises(sqlite3.IntegrityError, match="max_marks"):
            conn.execute(
                """
                INSERT INTO marks (student_id, subject_id, exam_id, is_absent, marks_obtained, status, entered_by)
                VALUES (?, ?, ?, 0, 101, 'draft', ?)
                """,
                (student_id, subject_id, exam_id, staff_id),
            )

        # 2. Block submission without answer sheet photo when not absent
        with pytest.raises(sqlite3.IntegrityError, match="Answer sheet photo"):
            conn.execute(
                """
                INSERT INTO marks (student_id, subject_id, exam_id, is_absent, marks_obtained, status, entered_by)
                VALUES (?, ?, ?, 0, 78, 'submitted', ?)
                """,
                (student_id, subject_id, exam_id, staff_id),
            )

        # 3. Allow absent student with NULL marks & NULL answer sheet even on submitted
        conn.execute(
            """
            INSERT INTO marks (student_id, subject_id, exam_id, is_absent, marks_obtained, answer_sheet_file, status, entered_by)
            VALUES (?, ?, ?, 1, NULL, NULL, 'submitted', ?)
            """,
            (student_id, subject_id, exam_id, staff_id),
        )
        conn.commit()
    finally:
        conn.close()


def test_audit_log_immutability_and_restrict_delete(app):
    conn = get_connection(app.config["DATABASE_PATH"])
    try:
        student_id = conn.execute("SELECT id FROM students LIMIT 1").fetchone()[0]
        subject_id = conn.execute("SELECT id FROM subjects LIMIT 1").fetchone()[0]
        exam_id = conn.execute("SELECT id FROM exams LIMIT 1").fetchone()[0]
        staff_id = conn.execute("SELECT id FROM users WHERE role = 'staff' LIMIT 1").fetchone()[0]

        cur = conn.execute(
            """
            INSERT INTO marks (student_id, subject_id, exam_id, is_absent, marks_obtained, status, entered_by)
            VALUES (?, ?, ?, 0, 82, 'draft', ?)
            """,
            (student_id, subject_id, exam_id, staff_id),
        )
        mark_id = cur.lastrowid

        cur = conn.execute(
            """
            INSERT INTO mark_audit_logs
                (mark_id, student_id, subject_id, exam_id, old_marks, new_marks, old_status, new_status, changed_by, action)
            VALUES (?, ?, ?, ?, NULL, 82, NULL, 'draft', ?, 'create')
            """,
            (mark_id, student_id, subject_id, exam_id, staff_id),
        )
        audit_id = cur.lastrowid
        conn.commit()

        # Block UPDATE on mark_audit_logs
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            conn.execute("UPDATE mark_audit_logs SET new_marks = 99 WHERE id = ?", (audit_id,))

        # Block DELETE on mark_audit_logs
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            conn.execute("DELETE FROM mark_audit_logs WHERE id = ?", (audit_id,))

        # Block DELETE on referenced student (ON DELETE RESTRICT)
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("DELETE FROM students WHERE id = ?", (student_id,))
    finally:
        conn.close()


def test_student_username_must_match_register_no(app):
    conn = get_connection(app.config["DATABASE_PATH"])
    try:
        class_id = conn.execute("SELECT id FROM classes LIMIT 1").fetchone()[0]
        cur = conn.execute(
            """
            INSERT INTO users (username, role, name, email, password_hash)
            VALUES ('WRONGUSER', 'student', 'Test Student', 'wrong@vsbec-demo.edu.in', 'hash1234')
            """
        )
        user_id = cur.lastrowid
        with pytest.raises(sqlite3.IntegrityError, match="register_no"):
            conn.execute(
                """
                INSERT INTO students (user_id, class_id, register_no, dob, parent_whatsapp)
                VALUES (?, ?, '922524104999', '2005-01-01', '+919000000099')
                """,
                (user_id, class_id),
            )
    finally:
        conn.close()
