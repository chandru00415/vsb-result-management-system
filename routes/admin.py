"""
Admin Portal blueprint for V.S.B. Engineering College, Karur
Handles student & staff account creation, bulk CSV upload, subject/class assignments,
password resets/unlocks, and soft deactivation.
"""

import csv
import io
import sqlite3
from flask import (
    Blueprint,
    Response,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from werkzeug.security import generate_password_hash
from auth import role_required, validate_password_strength
from db import get_db

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def _default_temp_password(identifier):
    """Generate a compliant temporary password (>=8 chars, letters + numbers) if omitted."""
    suffix = "".join(ch for ch in identifier if ch.isalnum())[-4:] or "2026"
    return f"Vsb@{suffix}1"


@admin_bp.route("/dashboard")
@role_required("admin")
def dashboard():
    db = get_db()

    students = db.execute(
        """
        SELECT u.id AS user_id, u.username, u.name, u.email, u.is_locked, u.is_active,
               u.must_change_password, s.id AS student_id, s.register_no, s.dob,
               s.parent_whatsapp, c.department, c.year, c.section
        FROM students s
        JOIN users u ON u.id = s.user_id
        JOIN classes c ON c.id = s.class_id
        ORDER BY s.register_no
        """
    ).fetchall()

    staff_list = db.execute(
        """
        SELECT id, username, name, email, is_locked, is_active, must_change_password
        FROM users
        WHERE role = 'staff'
        ORDER BY username
        """
    ).fetchall()

    classes = db.execute(
        "SELECT * FROM classes WHERE is_active = 1 ORDER BY department, year, section"
    ).fetchall()

    subjects = db.execute(
        "SELECT * FROM subjects ORDER BY semester, code"
    ).fetchall()

    assignments = db.execute(
        """
        SELECT ss.id, u.username AS staff_id, u.name AS staff_name,
               sub.code AS subject_code, sub.name AS subject_name,
               c.department, c.year, c.section
        FROM staff_subjects ss
        JOIN users u ON u.id = ss.staff_user_id
        JOIN subjects sub ON sub.id = ss.subject_id
        JOIN classes c ON c.id = ss.class_id
        ORDER BY u.username, sub.code
        """
    ).fetchall()

    exams = db.execute(
        "SELECT * FROM exams ORDER BY academic_year DESC, semester DESC, id DESC"
    ).fetchall()

    stats = {
        "students": len(students),
        "staff": len(staff_list),
        "locked": sum(1 for u in students if u["is_locked"]) + sum(1 for u in staff_list if u["is_locked"]),
        "subjects": sum(1 for sub in subjects if sub["is_active"]),
    }

    return render_template(
        "admin/dashboard.html",
        students=students,
        staff_list=staff_list,
        classes=classes,
        subjects=subjects,
        assignments=assignments,
        exams=exams,
        stats=stats,
    )


@admin_bp.route("/students/create", methods=["POST"])
@role_required("admin")
def create_student():
    name = request.form.get("name", "").strip()
    register_no = request.form.get("register_no", "").strip()
    email = request.form.get("email", "").strip().lower()
    dob = request.form.get("dob", "").strip()
    parent_whatsapp = request.form.get("parent_whatsapp", "").strip()
    class_id = request.form.get("class_id", "").strip()
    temp_pwd = request.form.get("temporary_password", "").strip() or _default_temp_password(register_no)

    if not all([name, register_no, email, dob, parent_whatsapp, class_id]):
        flash("All student fields are required.", "danger")
        return redirect(url_for("admin.dashboard"))

    valid_pwd, err = validate_password_strength(temp_pwd)
    if not valid_pwd:
        flash(f"Temporary password error: {err}", "danger")
        return redirect(url_for("admin.dashboard"))

    db = get_db()
    try:
        cur = db.execute(
            """
            INSERT INTO users (username, role, name, email, password_hash, must_change_password)
            VALUES (?, 'student', ?, ?, ?, 1)
            """,
            (register_no, name, email, generate_password_hash(temp_pwd)),
        )
        db.execute(
            """
            INSERT INTO students (user_id, class_id, register_no, dob, parent_whatsapp)
            VALUES (?, ?, ?, ?, ?)
            """,
            (cur.lastrowid, int(class_id), register_no, dob, parent_whatsapp),
        )
        db.commit()
        flash(f"Student {name} ({register_no}) created with temporary password '{temp_pwd}'.", "success")
    except sqlite3.IntegrityError as exc:
        db.rollback()
        flash(f"Could not create student (duplicate Register No or Email): {exc}", "danger")

    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/students/bulk-csv", methods=["POST"])
@role_required("admin")
def bulk_upload_students():
    file = request.files.get("csv_file")
    if not file or not file.filename.lower().endswith(".csv"):
        flash("Please upload a valid .csv file.", "danger")
        return redirect(url_for("admin.dashboard"))

    try:
        stream = io.StringIO(file.stream.read().decode("utf-8-sig"))
        reader = csv.DictReader(stream)
    except Exception as exc:
        flash(f"Unable to read CSV file: {exc}", "danger")
        return redirect(url_for("admin.dashboard"))

    required_cols = {"name", "register_no", "email", "dob", "parent_whatsapp", "department", "year"}
    if not reader.fieldnames or not required_cols.issubset({c.strip() for c in reader.fieldnames}):
        flash(
            "CSV must contain columns: name, register_no, email, dob, parent_whatsapp, department, year (optional: section, temporary_password).",
            "danger",
        )
        return redirect(url_for("admin.dashboard"))

    db = get_db()
    created_count = 0
    errors = []

    for idx, raw_row in enumerate(reader, start=2):
        row = {k.strip(): (v or "").strip() for k, v in raw_row.items() if k}
        name = row.get("name", "")
        reg_no = row.get("register_no", "")
        email = row.get("email", "").lower()
        dob = row.get("dob", "")
        whatsapp = row.get("parent_whatsapp", "")
        dept = row.get("department", "")
        year_str = row.get("year", "")
        section = row.get("section", "") or "A"
        temp_pwd = row.get("temporary_password", "") or _default_temp_password(reg_no)

        if not all([name, reg_no, email, dob, whatsapp, dept, year_str]):
            errors.append(f"Row {idx}: missing required fields.")
            continue

        valid_pwd, err = validate_password_strength(temp_pwd)
        if not valid_pwd:
            errors.append(f"Row {idx} ({reg_no}): {err}")
            continue

        try:
            year = int(year_str)
            cls = db.execute(
                "SELECT id FROM classes WHERE department = ? AND year = ? AND section = ?",
                (dept, year, section),
            ).fetchone()
            if not cls:
                cur_cls = db.execute(
                    "INSERT INTO classes (department, year, section) VALUES (?, ?, ?)",
                    (dept, year, section),
                )
                class_id = cur_cls.lastrowid
            else:
                class_id = cls["id"]

            cur_u = db.execute(
                """
                INSERT INTO users (username, role, name, email, password_hash, must_change_password)
                VALUES (?, 'student', ?, ?, ?, 1)
                """,
                (reg_no, name, email, generate_password_hash(temp_pwd)),
            )
            db.execute(
                """
                INSERT INTO students (user_id, class_id, register_no, dob, parent_whatsapp)
                VALUES (?, ?, ?, ?, ?)
                """,
                (cur_u.lastrowid, class_id, reg_no, dob, whatsapp),
            )
            db.commit()
            created_count += 1
        except (ValueError, sqlite3.IntegrityError) as exc:
            db.rollback()
            errors.append(f"Row {idx} ({reg_no}): {exc}")

    if created_count:
        flash(f"Bulk upload complete: {created_count} student(s) added.", "success")
    if errors:
        flash("Some rows were skipped: " + " | ".join(errors[:5]), "warning")

    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/students/sample-csv")
@role_required("admin")
def download_sample_csv():
    sample = (
        "name,register_no,email,dob,parent_whatsapp,department,year,section,temporary_password\n"
        "Vikram S,922524104099,vikram.922524104099@vsbec-demo.edu.in,2005-05-10,+919000000099,CSE,3,A,Temp2026\n"
    )
    return Response(
        sample,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=vsb_students_sample.csv"},
    )


@admin_bp.route("/staff/create", methods=["POST"])
@role_required("admin")
def create_staff():
    staff_id = request.form.get("staff_id", "").strip()
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    temp_pwd = request.form.get("temporary_password", "").strip() or _default_temp_password(staff_id)

    if not all([staff_id, name, email]):
        flash("Staff ID, Name, and Email are required.", "danger")
        return redirect(url_for("admin.dashboard"))

    valid_pwd, err = validate_password_strength(temp_pwd)
    if not valid_pwd:
        flash(f"Temporary password error: {err}", "danger")
        return redirect(url_for("admin.dashboard"))

    db = get_db()
    try:
        db.execute(
            """
            INSERT INTO users (username, role, name, email, password_hash, must_change_password)
            VALUES (?, 'staff', ?, ?, ?, 1)
            """,
            (staff_id, name, email, generate_password_hash(temp_pwd)),
        )
        db.commit()
        flash(f"Staff {name} ({staff_id}) created with temporary password '{temp_pwd}'.", "success")
    except sqlite3.IntegrityError as exc:
        db.rollback()
        flash(f"Could not create staff (duplicate Staff ID or Email): {exc}", "danger")

    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/assignments/create", methods=["POST"])
@role_required("admin")
def assign_staff_subject():
    staff_user_id = request.form.get("staff_user_id", "").strip()
    subject_id = request.form.get("subject_id", "").strip()
    class_id = request.form.get("class_id", "").strip()

    if not all([staff_user_id, subject_id, class_id]):
        flash("Please select Staff, Subject, and Class.", "danger")
        return redirect(url_for("admin.dashboard"))

    db = get_db()
    try:
        db.execute(
            """
            INSERT INTO staff_subjects (staff_user_id, subject_id, class_id)
            VALUES (?, ?, ?)
            """,
            (int(staff_user_id), int(subject_id), int(class_id)),
        )
        db.commit()
        flash("Subject assigned to staff successfully.", "success")
    except sqlite3.IntegrityError:
        db.rollback()
        flash("This staff member is already assigned to that subject and class.", "warning")

    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/subjects/create", methods=["POST"])
@role_required("admin")
def create_subject():
    code = request.form.get("code", "").strip().upper()
    name = request.form.get("name", "").strip()
    semester = request.form.get("semester", "5").strip()
    max_marks = request.form.get("max_marks", "100").strip()
    pass_marks = request.form.get("pass_marks", "45").strip()

    if not all([code, name]):
        flash("Subject code and name are required.", "danger")
        return redirect(url_for("admin.dashboard"))

    db = get_db()
    try:
        db.execute(
            """
            INSERT INTO subjects (code, name, max_marks, pass_marks, semester)
            VALUES (?, ?, ?, ?, ?)
            """,
            (code, name, int(max_marks), int(pass_marks), int(semester)),
        )
        db.commit()
        flash(f"Subject {code} - {name} added.", "success")
    except (ValueError, sqlite3.IntegrityError) as exc:
        db.rollback()
        flash(f"Could not add subject: {exc}", "danger")

    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/exams/create", methods=["POST"])
@role_required("admin")
def create_exam():
    name = request.form.get("name", "").strip()
    exam_type = request.form.get("exam_type", "Semester").strip()
    semester = request.form.get("semester", "5").strip()
    academic_year = request.form.get("academic_year", "2026-2027").strip()

    if not all([name, academic_year]):
        flash("Exam name and academic year are required.", "danger")
        return redirect(url_for("admin.dashboard"))

    db = get_db()
    try:
        db.execute(
            """
            INSERT INTO exams (name, exam_type, semester, academic_year)
            VALUES (?, ?, ?, ?)
            """,
            (name, exam_type, int(semester), academic_year),
        )
        db.commit()
        flash(f"Exam '{name}' created.", "success")
    except (ValueError, sqlite3.IntegrityError) as exc:
        db.rollback()
        flash(f"Could not create exam: {exc}", "danger")

    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/users/<int:user_id>/reset-password", methods=["POST"])
@role_required("admin")
def reset_password(user_id):
    new_pwd = request.form.get("new_password", "").strip()
    valid_pwd, err = validate_password_strength(new_pwd)
    if not valid_pwd:
        flash(f"Password reset failed: {err}", "danger")
        return redirect(url_for("admin.dashboard"))

    db = get_db()
    user = db.execute("SELECT username, role FROM users WHERE id = ?", (user_id,)).fetchone()
    if not user or user["role"] not in ("student", "staff"):
        flash("User not found or cannot be reset here.", "danger")
        return redirect(url_for("admin.dashboard"))

    db.execute(
        """
        UPDATE users
        SET password_hash = ?, must_change_password = 1, failed_attempts = 0, is_locked = 0
        WHERE id = ?
        """,
        (generate_password_hash(new_pwd), user_id),
    )
    db.commit()
    flash(f"Password reset & account unlocked for {user['username']}. User must change password on next login.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/users/<int:user_id>/toggle-active", methods=["POST"])
@role_required("admin")
def toggle_user_active(user_id):
    db = get_db()
    user = db.execute("SELECT username, role, is_active FROM users WHERE id = ?", (user_id,)).fetchone()
    if not user or user["role"] not in ("student", "staff"):
        flash("User not found.", "danger")
        return redirect(url_for("admin.dashboard"))

    new_state = 0 if user["is_active"] else 1
    db.execute("UPDATE users SET is_active = ? WHERE id = ?", (new_state, user_id))
    db.commit()
    status_label = "activated" if new_state else "deactivated"
    flash(f"Account {user['username']} {status_label}.", "info")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/subjects/<int:subject_id>/toggle-active", methods=["POST"])
@role_required("admin")
def toggle_subject_active(subject_id):
    db = get_db()
    sub = db.execute("SELECT code, is_active FROM subjects WHERE id = ?", (subject_id,)).fetchone()
    if not sub:
        flash("Subject not found.", "danger")
        return redirect(url_for("admin.dashboard"))

    new_state = 0 if sub["is_active"] else 1
    db.execute("UPDATE subjects SET is_active = ? WHERE id = ?", (new_state, subject_id))
    db.commit()
    status_label = "activated" if new_state else "deactivated"
    flash(f"Subject {sub['code']} {status_label}.", "info")
    return redirect(url_for("admin.dashboard"))
