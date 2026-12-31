"""
Database initialization, schema triggers, and fake sample data seeder
for V.S.B. Engineering College, Karur - Student Result Management System.

Supports both SQLite (local/PythonAnywhere) and PostgreSQL (Vercel + Neon/Supabase)
via DATABASE_URL.
"""

import sqlite3
from flask import current_app, g
from werkzeug.security import generate_password_hash

try:
    import psycopg2
    import psycopg2.extras
    DBIntegrityError = (sqlite3.IntegrityError, psycopg2.IntegrityError)
except ImportError:
    psycopg2 = None
    DBIntegrityError = (sqlite3.IntegrityError,)


def _is_postgres_target(db_target):
    return bool(db_target and str(db_target).startswith(("postgresql://", "postgres://")))


def _translate_sql_to_postgres(sql):
    """Convert SQLite '?' placeholders to PostgreSQL '%s' placeholders."""
    return sql.replace("?", "%s")


class _PostgresCursorWrapper:
    """Wrap psycopg2 DictCursor so lastrowid works like sqlite3.Cursor."""

    def __init__(self, cursor, lastrowid=None):
        self._cursor = cursor
        self.lastrowid = lastrowid

    def fetchone(self):
        return self._cursor.fetchone()

    def fetchall(self):
        return self._cursor.fetchall()

    def __getattr__(self, name):
        return getattr(self._cursor, name)


class PostgresConnectionWrapper:
    """
    Lightweight wrapper around psycopg2 connection so existing SQLite-style
    db.execute(sql, params) calls and row['col'] / row[0] work unchanged.
    """

    def __init__(self, dsn):
        self._conn = psycopg2.connect(dsn)

    def execute(self, sql, params=()):
        pg_sql = _translate_sql_to_postgres(sql).strip()
        is_insert = pg_sql.upper().startswith("INSERT") and "RETURNING" not in pg_sql.upper()
        if is_insert:
            pg_sql = pg_sql.rstrip(";") + " RETURNING id"

        cur = self._conn.cursor(cursor_factory=psycopg2.extras.DictCursor)
        cur.execute(pg_sql, params)
        lastrowid = None
        if is_insert:
            row = cur.fetchone()
            lastrowid = row["id"] if row else None
        return _PostgresCursorWrapper(cur, lastrowid=lastrowid)

    def executescript(self, script):
        cur = self._conn.cursor()
        cur.execute(script)

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._conn.close()


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

-- 1. Unified authentication & security table (soft-deactivated via is_active)
CREATE TABLE IF NOT EXISTS users (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    username             TEXT UNIQUE NOT NULL,  -- register_no (student), staff_id (staff), or username
    role                 TEXT NOT NULL CHECK (role IN ('admin', 'staff', 'principal', 'student')),
    name                 TEXT NOT NULL,
    email                TEXT UNIQUE NOT NULL,
    password_hash        TEXT NOT NULL,
    must_change_password INTEGER NOT NULL DEFAULT 1,
    failed_attempts      INTEGER NOT NULL DEFAULT 0,
    is_locked            INTEGER NOT NULL DEFAULT 0,
    is_active            INTEGER NOT NULL DEFAULT 1,
    created_at           TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 2. Classes (department, year, section)
CREATE TABLE IF NOT EXISTS classes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    department TEXT NOT NULL,
    year       INTEGER NOT NULL CHECK (year BETWEEN 1 AND 4),
    section    TEXT NOT NULL DEFAULT 'A',
    is_active  INTEGER NOT NULL DEFAULT 1,
    UNIQUE (department, year, section)
);

-- 3. Student profiles (email lives only in users; username must match register_no)
CREATE TABLE IF NOT EXISTS students (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER UNIQUE NOT NULL,
    class_id        INTEGER NOT NULL,
    register_no     TEXT UNIQUE NOT NULL,
    dob             TEXT NOT NULL,              -- YYYY-MM-DD
    parent_whatsapp TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT,
    FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE RESTRICT
);

-- 4. Subjects (soft-deactivated via is_active; max_marks=100, pass_marks=45)
CREATE TABLE IF NOT EXISTS subjects (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    code       TEXT UNIQUE NOT NULL,
    name       TEXT NOT NULL,
    max_marks  INTEGER NOT NULL DEFAULT 100 CHECK (max_marks > 0),
    pass_marks INTEGER NOT NULL DEFAULT 45 CHECK (pass_marks >= 0),
    semester   INTEGER NOT NULL DEFAULT 5,
    is_active  INTEGER NOT NULL DEFAULT 1
);

-- 5. Staff assignments unique on (staff, subject, class)
CREATE TABLE IF NOT EXISTS staff_subjects (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    staff_user_id INTEGER NOT NULL,
    subject_id    INTEGER NOT NULL,
    class_id      INTEGER NOT NULL,
    UNIQUE (staff_user_id, subject_id, class_id),
    FOREIGN KEY (staff_user_id) REFERENCES users(id) ON DELETE RESTRICT,
    FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE RESTRICT,
    FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE RESTRICT
);

-- 6. Exams table
CREATE TABLE IF NOT EXISTS exams (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    exam_type     TEXT NOT NULL DEFAULT 'Semester'
                  CHECK (exam_type IN ('Internal 1', 'Internal 2', 'Semester', 'Arrear')),
    semester      INTEGER NOT NULL,
    academic_year TEXT NOT NULL,
    is_active     INTEGER NOT NULL DEFAULT 1,
    UNIQUE (name, semester, academic_year)
);

-- 7. Marks table (ON DELETE RESTRICT, supports is_absent, status workflow & reject_reason)
CREATE TABLE IF NOT EXISTS marks (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id        INTEGER NOT NULL,
    subject_id        INTEGER NOT NULL,
    exam_id           INTEGER NOT NULL,
    is_absent         INTEGER NOT NULL DEFAULT 0 CHECK (is_absent IN (0, 1)),
    marks_obtained    INTEGER CHECK (marks_obtained >= 0),
    answer_sheet_file TEXT,                   -- Stored in private_uploads/
    answer_sheet_data BLOB,                   -- Fallback binary storage for serverless DB
    status            TEXT NOT NULL DEFAULT 'draft'
                      CHECK (status IN ('draft', 'submitted', 'approved', 'rejected', 'published')),
    reject_reason     TEXT,
    entered_by        INTEGER NOT NULL,
    entered_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (student_id, subject_id, exam_id),
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT,
    FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE RESTRICT,
    FOREIGN KEY (exam_id) REFERENCES exams(id) ON DELETE RESTRICT,
    FOREIGN KEY (entered_by) REFERENCES users(id) ON DELETE RESTRICT
);

-- 8. Immutable audit log (ON DELETE RESTRICT; logs create, update, submit, approve, reject, publish)
CREATE TABLE IF NOT EXISTS mark_audit_logs (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    mark_id    INTEGER NOT NULL,
    student_id INTEGER NOT NULL,
    subject_id INTEGER NOT NULL,
    exam_id    INTEGER NOT NULL,
    old_marks  INTEGER,
    new_marks  INTEGER,
    old_status TEXT,
    new_status TEXT NOT NULL,
    remarks    TEXT,
    changed_by INTEGER NOT NULL,
    action     TEXT NOT NULL CHECK (action IN ('create', 'update', 'submit', 'approve', 'reject', 'publish')),
    changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (mark_id) REFERENCES marks(id) ON DELETE RESTRICT,
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT,
    FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE RESTRICT,
    FOREIGN KEY (exam_id) REFERENCES exams(id) ON DELETE RESTRICT,
    FOREIGN KEY (changed_by) REFERENCES users(id) ON DELETE RESTRICT
);

-- 9. Staff login, logout, and mark-entry time logs (Principal's private page)
CREATE TABLE IF NOT EXISTS staff_activity_logs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    staff_user_id INTEGER NOT NULL,
    event_type    TEXT NOT NULL CHECK (event_type IN ('login', 'logout', 'mark_entry')),
    details       TEXT,
    timestamp     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (staff_user_id) REFERENCES users(id) ON DELETE RESTRICT
);

-- 10. Parent SMS & WhatsApp notification logs
CREATE TABLE IF NOT EXISTS notification_logs (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    exam_id    INTEGER NOT NULL,
    channel    TEXT NOT NULL CHECK (channel IN ('sms', 'whatsapp')),
    recipient  TEXT NOT NULL,
    message    TEXT NOT NULL,
    mode       TEXT NOT NULL DEFAULT 'demo' CHECK (mode IN ('demo', 'live')),
    status     TEXT NOT NULL DEFAULT 'logged',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT,
    FOREIGN KEY (exam_id) REFERENCES exams(id) ON DELETE RESTRICT
);

-- Trigger: Enforce marks <= max_marks and answer sheet requirement when not absent (INSERT)
CREATE TRIGGER IF NOT EXISTS validate_marks_insert
BEFORE INSERT ON marks
FOR EACH ROW
BEGIN
    SELECT RAISE(ABORT, 'Marks are required when student is not absent')
    WHERE NEW.is_absent = 0 AND NEW.marks_obtained IS NULL;

    SELECT RAISE(ABORT, 'Marks cannot exceed subject max_marks')
    WHERE NEW.is_absent = 0
      AND NEW.marks_obtained > (SELECT max_marks FROM subjects WHERE id = NEW.subject_id);

    SELECT RAISE(ABORT, 'Answer sheet photo is required before submission')
    WHERE NEW.is_absent = 0
      AND NEW.status IN ('submitted', 'approved', 'published')
      AND (NEW.answer_sheet_file IS NULL OR TRIM(NEW.answer_sheet_file) = '');
END;

-- Trigger: Enforce marks <= max_marks and answer sheet requirement when not absent (UPDATE)
CREATE TRIGGER IF NOT EXISTS validate_marks_update
BEFORE UPDATE ON marks
FOR EACH ROW
BEGIN
    SELECT RAISE(ABORT, 'Marks are required when student is not absent')
    WHERE NEW.is_absent = 0 AND NEW.marks_obtained IS NULL;

    SELECT RAISE(ABORT, 'Marks cannot exceed subject max_marks')
    WHERE NEW.is_absent = 0
      AND NEW.marks_obtained > (SELECT max_marks FROM subjects WHERE id = NEW.subject_id);

    SELECT RAISE(ABORT, 'Answer sheet photo is required before submission')
    WHERE NEW.is_absent = 0
      AND NEW.status IN ('submitted', 'approved', 'published')
      AND (NEW.answer_sheet_file IS NULL OR TRIM(NEW.answer_sheet_file) = '');
END;

-- Trigger: Ensure student's users.username always matches students.register_no
CREATE TRIGGER IF NOT EXISTS validate_student_username_insert
BEFORE INSERT ON students
FOR EACH ROW
BEGIN
    SELECT RAISE(ABORT, 'Student username must match register_no and have role student')
    WHERE NOT EXISTS (
        SELECT 1 FROM users
        WHERE id = NEW.user_id
          AND username = NEW.register_no
          AND role = 'student'
    );
END;

CREATE TRIGGER IF NOT EXISTS validate_student_username_update
BEFORE UPDATE OF user_id, register_no ON students
FOR EACH ROW
BEGIN
    SELECT RAISE(ABORT, 'Student username must match register_no and have role student')
    WHERE NOT EXISTS (
        SELECT 1 FROM users
        WHERE id = NEW.user_id
          AND username = NEW.register_no
          AND role = 'student'
    );
END;

-- Triggers: Make mark_audit_logs strictly immutable (block UPDATE and DELETE)
CREATE TRIGGER IF NOT EXISTS block_audit_update
BEFORE UPDATE ON mark_audit_logs
BEGIN
    SELECT RAISE(ABORT, 'Audit logs are immutable and cannot be updated');
END;

CREATE TRIGGER IF NOT EXISTS block_audit_delete
BEFORE DELETE ON mark_audit_logs
BEGIN
    SELECT RAISE(ABORT, 'Audit logs are immutable and cannot be deleted');
END;
"""


PG_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id                   SERIAL PRIMARY KEY,
    username             TEXT UNIQUE NOT NULL,
    role                 TEXT NOT NULL CHECK (role IN ('admin', 'staff', 'principal', 'student')),
    name                 TEXT NOT NULL,
    email                TEXT UNIQUE NOT NULL,
    password_hash        TEXT NOT NULL,
    must_change_password INTEGER NOT NULL DEFAULT 1,
    failed_attempts      INTEGER NOT NULL DEFAULT 0,
    is_locked            INTEGER NOT NULL DEFAULT 0,
    is_active            INTEGER NOT NULL DEFAULT 1,
    created_at           TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS classes (
    id         SERIAL PRIMARY KEY,
    department TEXT NOT NULL,
    year       INTEGER NOT NULL CHECK (year BETWEEN 1 AND 4),
    section    TEXT NOT NULL DEFAULT 'A',
    is_active  INTEGER NOT NULL DEFAULT 1,
    UNIQUE (department, year, section)
);

CREATE TABLE IF NOT EXISTS students (
    id              SERIAL PRIMARY KEY,
    user_id         INTEGER UNIQUE NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    class_id        INTEGER NOT NULL REFERENCES classes(id) ON DELETE RESTRICT,
    register_no     TEXT UNIQUE NOT NULL,
    dob             TEXT NOT NULL,
    parent_whatsapp TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS subjects (
    id         SERIAL PRIMARY KEY,
    code       TEXT UNIQUE NOT NULL,
    name       TEXT NOT NULL,
    max_marks  INTEGER NOT NULL DEFAULT 100 CHECK (max_marks > 0),
    pass_marks INTEGER NOT NULL DEFAULT 45 CHECK (pass_marks >= 0),
    semester   INTEGER NOT NULL DEFAULT 5,
    is_active  INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS staff_subjects (
    id            SERIAL PRIMARY KEY,
    staff_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    subject_id    INTEGER NOT NULL REFERENCES subjects(id) ON DELETE RESTRICT,
    class_id      INTEGER NOT NULL REFERENCES classes(id) ON DELETE RESTRICT,
    UNIQUE (staff_user_id, subject_id, class_id)
);

CREATE TABLE IF NOT EXISTS exams (
    id            SERIAL PRIMARY KEY,
    name          TEXT NOT NULL,
    exam_type     TEXT NOT NULL DEFAULT 'Semester'
                  CHECK (exam_type IN ('Internal 1', 'Internal 2', 'Semester', 'Arrear')),
    semester      INTEGER NOT NULL,
    academic_year TEXT NOT NULL,
    is_active     INTEGER NOT NULL DEFAULT 1,
    UNIQUE (name, semester, academic_year)
);

CREATE TABLE IF NOT EXISTS marks (
    id                SERIAL PRIMARY KEY,
    student_id        INTEGER NOT NULL REFERENCES students(id) ON DELETE RESTRICT,
    subject_id        INTEGER NOT NULL REFERENCES subjects(id) ON DELETE RESTRICT,
    exam_id           INTEGER NOT NULL REFERENCES exams(id) ON DELETE RESTRICT,
    is_absent         INTEGER NOT NULL DEFAULT 0 CHECK (is_absent IN (0, 1)),
    marks_obtained    INTEGER CHECK (marks_obtained >= 0),
    answer_sheet_file TEXT,
    answer_sheet_data BYTEA,
    status            TEXT NOT NULL DEFAULT 'draft'
                      CHECK (status IN ('draft', 'submitted', 'approved', 'rejected', 'published')),
    reject_reason     TEXT,
    entered_by        INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    entered_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (student_id, subject_id, exam_id)
);

CREATE TABLE IF NOT EXISTS mark_audit_logs (
    id         SERIAL PRIMARY KEY,
    mark_id    INTEGER NOT NULL REFERENCES marks(id) ON DELETE RESTRICT,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE RESTRICT,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE RESTRICT,
    exam_id    INTEGER NOT NULL REFERENCES exams(id) ON DELETE RESTRICT,
    old_marks  INTEGER,
    new_marks  INTEGER,
    old_status TEXT,
    new_status TEXT NOT NULL,
    remarks    TEXT,
    changed_by INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    action     TEXT NOT NULL CHECK (action IN ('create', 'update', 'submit', 'approve', 'reject', 'publish')),
    changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS staff_activity_logs (
    id            SERIAL PRIMARY KEY,
    staff_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    event_type    TEXT NOT NULL CHECK (event_type IN ('login', 'logout', 'mark_entry')),
    details       TEXT,
    timestamp     TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS notification_logs (
    id         SERIAL PRIMARY KEY,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE RESTRICT,
    exam_id    INTEGER NOT NULL REFERENCES exams(id) ON DELETE RESTRICT,
    channel    TEXT NOT NULL CHECK (channel IN ('sms', 'whatsapp')),
    recipient  TEXT NOT NULL,
    message    TEXT NOT NULL,
    mode       TEXT NOT NULL DEFAULT 'demo' CHECK (mode IN ('demo', 'live')),
    status     TEXT NOT NULL DEFAULT 'logged',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE OR REPLACE FUNCTION fn_validate_marks() RETURNS TRIGGER AS $$
DECLARE
    sub_max INTEGER;
BEGIN
    IF NEW.is_absent = 0 THEN
        IF NEW.marks_obtained IS NULL THEN
            RAISE EXCEPTION 'Marks are required when student is not absent';
        END IF;
        SELECT max_marks INTO sub_max FROM subjects WHERE id = NEW.subject_id;
        IF NEW.marks_obtained > sub_max THEN
            RAISE EXCEPTION 'Marks cannot exceed subject max_marks';
        END IF;
        IF NEW.status IN ('submitted', 'approved', 'published')
           AND (NEW.answer_sheet_file IS NULL OR TRIM(NEW.answer_sheet_file) = '') THEN
            RAISE EXCEPTION 'Answer sheet photo is required before submission';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS validate_marks_insert ON marks;
CREATE TRIGGER validate_marks_insert BEFORE INSERT ON marks FOR EACH ROW EXECUTE FUNCTION fn_validate_marks();

DROP TRIGGER IF EXISTS validate_marks_update ON marks;
CREATE TRIGGER validate_marks_update BEFORE UPDATE ON marks FOR EACH ROW EXECUTE FUNCTION fn_validate_marks();

CREATE OR REPLACE FUNCTION fn_validate_student_username() RETURNS TRIGGER AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM users WHERE id = NEW.user_id AND username = NEW.register_no AND role = 'student'
    ) THEN
        RAISE EXCEPTION 'Student username must match register_no and have role student';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS validate_student_username_insert ON students;
CREATE TRIGGER validate_student_username_insert BEFORE INSERT ON students FOR EACH ROW EXECUTE FUNCTION fn_validate_student_username();

DROP TRIGGER IF EXISTS validate_student_username_update ON students;
CREATE TRIGGER validate_student_username_update BEFORE UPDATE OF user_id, register_no ON students FOR EACH ROW EXECUTE FUNCTION fn_validate_student_username();

CREATE OR REPLACE FUNCTION fn_block_audit_mutation() RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'Audit logs are immutable and cannot be updated or deleted';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS block_audit_update ON mark_audit_logs;
CREATE TRIGGER block_audit_update BEFORE UPDATE ON mark_audit_logs FOR EACH ROW EXECUTE FUNCTION fn_block_audit_mutation();

DROP TRIGGER IF EXISTS block_audit_delete ON mark_audit_logs;
CREATE TRIGGER block_audit_delete BEFORE DELETE ON mark_audit_logs FOR EACH ROW EXECUTE FUNCTION fn_block_audit_mutation();
"""


def get_connection(db_target):
    """Open a SQLite or PostgreSQL connection depending on db_target."""
    if _is_postgres_target(db_target):
        if psycopg2 is None:
            raise RuntimeError("psycopg2-binary is required for PostgreSQL connections.")
        return PostgresConnectionWrapper(db_target)

    conn = sqlite3.connect(db_target)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def get_db():
    """Get or create a per-request database connection stored on Flask's g."""
    if "db" not in g:
        db_target = current_app.config.get("DATABASE_URL") or current_app.config["DATABASE_PATH"]
        g.db = get_connection(db_target)
    return g.db


def close_db(e=None):
    """Close the per-request database connection at the end of a request."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(db_target):
    """Create all tables and triggers if they do not exist."""
    conn = get_connection(db_target)
    try:
        if _is_postgres_target(db_target):
            conn.executescript(PG_SCHEMA_SQL)
        else:
            conn.executescript(SCHEMA_SQL)
        conn.commit()
    finally:
        conn.close()


def seed_sample_data(db_target):
    """
    Populate fake sample data for V.S.B. Engineering College, Karur.
    Safe to call multiple times: skips seeding if users already exist.
    """
    conn = get_connection(db_target)
    try:
        existing_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if existing_users > 0:
            return

        # 1. Seed Classes (3rd Year across VSB departments)
        departments = [
            "CSE", "IT", "ECE", "AI&ML", "AI&DS", "CCE",
            "Civil", "Chemical", "Mechanical", "Biotech", "Biomedical",
        ]
        for dept in departments:
            conn.execute(
                "INSERT INTO classes (department, year, section) VALUES (?, ?, ?)",
                (dept, 3, "A"),
            )

        cse_class_id = conn.execute(
            "SELECT id FROM classes WHERE department = 'CSE' AND year = 3 AND section = 'A'"
        ).fetchone()["id"]

        # 2. Seed Admin & Principal
        conn.execute(
            """
            INSERT INTO users (username, role, name, email, password_hash, must_change_password)
            VALUES (?, 'admin', ?, ?, ?, 0)
            """,
            ("admin01", "Exam Cell Admin", "admin@vsbec-demo.edu.in", generate_password_hash("Admin1234")),
        )
        conn.execute(
            """
            INSERT INTO users (username, role, name, email, password_hash, must_change_password)
            VALUES (?, 'principal', ?, ?, ?, 0)
            """,
            ("principal01", "Dr. R. Subramanian (Principal)", "principal@vsbec-demo.edu.in", generate_password_hash("Principal1234")),
        )

        # 3. Seed 2 Fake Staff Members
        staff_data = [
            ("STF101", "Prof. K. Kavitha", "kavitha.cse@vsbec-demo.edu.in", "Staff1011"),
            ("STF102", "Prof. M. Senthil", "senthil.cse@vsbec-demo.edu.in", "Staff1022"),
        ]
        staff_ids = {}
        for staff_id, name, email, pwd in staff_data:
            cur = conn.execute(
                """
                INSERT INTO users (username, role, name, email, password_hash, must_change_password)
                VALUES (?, 'staff', ?, ?, ?, 1)
                """,
                (staff_id, name, email, generate_password_hash(pwd)),
            )
            staff_ids[staff_id] = cur.lastrowid

        # 4. Seed 5 Third-Year CSE Subjects (Max 100, Pass 45)
        subjects_data = [
            ("CS3501", "Database Management Systems", 100, 45, 5),
            ("CS3502", "Operating Systems", 100, 45, 5),
            ("CS3503", "Computer Networks", 100, 45, 5),
            ("CS3504", "Software Engineering", 100, 45, 5),
            ("CS3505", "Web Technologies", 100, 45, 5),
        ]
        subject_ids = {}
        for code, name, max_m, pass_m, sem in subjects_data:
            cur = conn.execute(
                """
                INSERT INTO subjects (code, name, max_marks, pass_marks, semester)
                VALUES (?, ?, ?, ?, ?)
                """,
                (code, name, max_m, pass_m, sem),
            )
            subject_ids[code] = cur.lastrowid

        # 5. Assign Staff to Subjects for CSE 3rd Year A
        assignments = [
            ("STF101", "CS3501"),
            ("STF101", "CS3502"),
            ("STF101", "CS3503"),
            ("STF102", "CS3504"),
            ("STF102", "CS3505"),
        ]
        for staff_code, sub_code in assignments:
            conn.execute(
                """
                INSERT INTO staff_subjects (staff_user_id, subject_id, class_id)
                VALUES (?, ?, ?)
                """,
                (staff_ids[staff_code], subject_ids[sub_code], cse_class_id),
            )

        # 6. Seed 1 Active Semester Exam
        conn.execute(
            """
            INSERT INTO exams (name, exam_type, semester, academic_year)
            VALUES (?, 'Semester', 5, '2026-2027')
            """,
            ("Nov/Dec Semester Examination",),
        )

        # 7. Seed 6 Fake Students in CSE 3rd Year A
        students_data = [
            ("922524104001", "Aarav Kumar", "aarav.922524104001@vsbec-demo.edu.in", "2005-04-12", "+919000000001"),
            ("922524104002", "Divya Dharshini", "divya.922524104002@vsbec-demo.edu.in", "2005-07-19", "+919000000002"),
            ("922524104003", "Karthik Raja", "karthik.922524104003@vsbec-demo.edu.in", "2005-02-25", "+919000000003"),
            ("922524104004", "Meenakshi S", "meenakshi.922524104004@vsbec-demo.edu.in", "2005-09-08", "+919000000004"),
            ("922524104005", "Pranav N", "pranav.922524104005@vsbec-demo.edu.in", "2005-11-30", "+919000000005"),
            ("922524104006", "Sneha Priya", "sneha.922524104006@vsbec-demo.edu.in", "2005-06-14", "+919000000006"),
        ]
        for reg_no, name, email, dob, whatsapp in students_data:
            cur = conn.execute(
                """
                INSERT INTO users (username, role, name, email, password_hash, must_change_password)
                VALUES (?, 'student', ?, ?, ?, 1)
                """,
                (reg_no, name, email, generate_password_hash("Temp2026")),
            )
            user_id = cur.lastrowid
            conn.execute(
                """
                INSERT INTO students (user_id, class_id, register_no, dob, parent_whatsapp)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, cse_class_id, reg_no, dob, whatsapp),
            )

        # 8. Seed sample published marks for 922524104006 (All PASS) and 922524104003 (with U & AB)
        exam_id = conn.execute("SELECT id FROM exams LIMIT 1").fetchone()["id"]
        stu6_id = conn.execute("SELECT id FROM students WHERE register_no = '922524104006'").fetchone()["id"]
        stu3_id = conn.execute("SELECT id FROM students WHERE register_no = '922524104003'").fetchone()["id"]

        sample_marks = [
            (stu6_id, "CS3501", 0, 92, "STF101"),
            (stu6_id, "CS3502", 0, 86, "STF101"),
            (stu6_id, "CS3503", 0, 79, "STF101"),
            (stu6_id, "CS3504", 0, 84, "STF102"),
            (stu6_id, "CS3505", 0, 95, "STF102"),
            (stu3_id, "CS3501", 0, 74, "STF101"),
            (stu3_id, "CS3502", 0, 39, "STF101"),
            (stu3_id, "CS3503", 1, None, "STF101"),
            (stu3_id, "CS3504", 0, 62, "STF102"),
            (stu3_id, "CS3505", 0, 58, "STF102"),
        ]
        for s_id, sub_code, is_abs, score, stf_code in sample_marks:
            sub_id = subject_ids[sub_code]
            stf_uid = staff_ids[stf_code]
            sheet_name = None if is_abs else "sample_sheet_demo.png"
            cur_m = conn.execute(
                """
                INSERT INTO marks
                    (student_id, subject_id, exam_id, is_absent, marks_obtained, answer_sheet_file, status, entered_by)
                VALUES (?, ?, ?, ?, ?, ?, 'published', ?)
                """,
                (s_id, sub_id, exam_id, is_abs, score, sheet_name, stf_uid),
            )
            conn.execute(
                """
                INSERT INTO mark_audit_logs
                    (mark_id, student_id, subject_id, exam_id, old_marks, new_marks, old_status, new_status, remarks, changed_by, action)
                VALUES (?, ?, ?, ?, NULL, ?, NULL, 'published', 'Seeded sample published result', ?, 'publish')
                """,
                (cur_m.lastrowid, s_id, sub_id, exam_id, score, stf_uid),
            )

        conn.commit()
    finally:
        conn.close()
