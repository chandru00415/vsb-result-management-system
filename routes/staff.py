"""
Staff Portal blueprint for V.S.B. Engineering College, Karur
Handles assigned-subject mark entry, absent (AB) marking, private answer sheet
uploads (JPG/PNG, max 2 MB), audit logging, and staff mark-entry activity logs.
"""

import io
import os
import uuid
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    send_from_directory,
    session,
    url_for,
)
from auth import log_staff_activity, login_required, role_required
from db import DBIntegrityError, get_db

staff_bp = Blueprint("staff", __name__, url_prefix="/staff")


def _allowed_image(filename):
    if "." not in filename:
        return False
    ext = filename.rsplit(".", 1)[1].lower()
    return ext in current_app.config["ALLOWED_IMAGE_EXTENSIONS"]


def _save_answer_sheet(file_storage):
    """Validate and save an answer sheet photo to PRIVATE_UPLOAD_FOLDER and return bytes."""
    if not file_storage or not file_storage.filename:
        return None, None, None

    if not _allowed_image(file_storage.filename):
        return None, None, "Only JPG and PNG images are allowed for answer sheets."

    raw_bytes = file_storage.read()
    size = len(raw_bytes)
    if size > current_app.config["MAX_CONTENT_LENGTH"]:
        return None, None, "Answer sheet image must be 2 MB or smaller."
    if size == 0:
        return None, None, "Uploaded image file is empty."

    ext = file_storage.filename.rsplit(".", 1)[1].lower()
    unique_name = f"{uuid.uuid4().hex}.{ext}"
    dest = os.path.join(current_app.config["PRIVATE_UPLOAD_FOLDER"], unique_name)
    with open(dest, "wb") as f:
        f.write(raw_bytes)
    return unique_name, raw_bytes, None


def _insert_audit_log(db, mark_id, student_id, subject_id, exam_id, old_marks, new_marks, old_status, new_status, changed_by, action, remarks=None):
    db.execute(
        """
        INSERT INTO mark_audit_logs
            (mark_id, student_id, subject_id, exam_id, old_marks, new_marks, old_status, new_status, remarks, changed_by, action)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (mark_id, student_id, subject_id, exam_id, old_marks, new_marks, old_status, new_status, remarks, changed_by, action),
    )


@staff_bp.route("/dashboard")
@role_required("staff")
def dashboard():
    db = get_db()
    staff_id = session["user_id"]

    assignments = db.execute(
        """
        SELECT ss.id AS assignment_id, sub.id AS subject_id, sub.code, sub.name AS subject_name,
               sub.max_marks, sub.pass_marks, sub.semester,
               c.id AS class_id, c.department, c.year, c.section
        FROM staff_subjects ss
        JOIN subjects sub ON sub.id = ss.subject_id
        JOIN classes c ON c.id = ss.class_id
        WHERE ss.staff_user_id = ? AND sub.is_active = 1 AND c.is_active = 1
        ORDER BY c.department, c.year, sub.code
        """,
        (staff_id,),
    ).fetchall()

    exams = db.execute(
        "SELECT * FROM exams WHERE is_active = 1 ORDER BY academic_year DESC, semester DESC, id DESC"
    ).fetchall()

    recent_activity = db.execute(
        """
        SELECT event_type, details, timestamp
        FROM staff_activity_logs
        WHERE staff_user_id = ?
        ORDER BY id DESC
        LIMIT 10
        """,
        (staff_id,),
    ).fetchall()

    return render_template(
        "staff/dashboard.html",
        assignments=assignments,
        exams=exams,
        recent_activity=recent_activity,
    )


@staff_bp.route("/marks/<int:exam_id>/<int:subject_id>/<int:class_id>", methods=["GET", "POST"])
@role_required("staff")
def enter_marks(exam_id, subject_id, class_id):
    db = get_db()
    staff_id = session["user_id"]

    # Verify staff is assigned to this exact (subject, class)
    assignment = db.execute(
        """
        SELECT ss.id, sub.code, sub.name AS subject_name, sub.max_marks, sub.pass_marks,
               c.department, c.year, c.section
        FROM staff_subjects ss
        JOIN subjects sub ON sub.id = ss.subject_id
        JOIN classes c ON c.id = ss.class_id
        WHERE ss.staff_user_id = ? AND ss.subject_id = ? AND ss.class_id = ?
          AND sub.is_active = 1 AND c.is_active = 1
        """,
        (staff_id, subject_id, class_id),
    ).fetchone()

    if not assignment:
        flash("Access denied: you are not assigned to this subject and class.", "danger")
        return redirect(url_for("staff.dashboard"))

    exam = db.execute("SELECT * FROM exams WHERE id = ? AND is_active = 1", (exam_id,)).fetchone()
    if not exam:
        flash("Exam not found or inactive.", "danger")
        return redirect(url_for("staff.dashboard"))

    if request.method == "POST":
        student_id = request.form.get("student_id", type=int)
        action_type = request.form.get("action_type", "draft")  # 'draft' or 'submit'
        is_absent = 1 if request.form.get("is_absent") == "1" else 0
        marks_raw = request.form.get("marks_obtained", "").strip()

        # Verify student belongs to this class
        student = db.execute(
            """
            SELECT s.id, s.register_no, u.name
            FROM students s
            JOIN users u ON u.id = s.user_id
            WHERE s.id = ? AND s.class_id = ? AND u.is_active = 1
            """,
            (student_id, class_id),
        ).fetchone()
        if not student:
            flash("Invalid student for this class.", "danger")
            return redirect(url_for("staff.enter_marks", exam_id=exam_id, subject_id=subject_id, class_id=class_id))

        existing = db.execute(
            "SELECT * FROM marks WHERE student_id = ? AND subject_id = ? AND exam_id = ?",
            (student_id, subject_id, exam_id),
        ).fetchone()

        if existing and existing["status"] in ("approved", "published"):
            flash(f"Marks for {student['register_no']} are already {existing['status']} and locked.", "warning")
            return redirect(url_for("staff.enter_marks", exam_id=exam_id, subject_id=subject_id, class_id=class_id))

        # Validate marks when not absent
        marks_val = None
        if not is_absent:
            if marks_raw == "":
                flash(f"Enter marks for {student['register_no']} or mark as Absent (AB).", "danger")
                return redirect(url_for("staff.enter_marks", exam_id=exam_id, subject_id=subject_id, class_id=class_id))
            try:
                marks_val = int(marks_raw)
            except ValueError:
                flash("Marks must be a whole number.", "danger")
                return redirect(url_for("staff.enter_marks", exam_id=exam_id, subject_id=subject_id, class_id=class_id))
            if marks_val < 0 or marks_val > assignment["max_marks"]:
                flash(f"Marks must be between 0 and {assignment['max_marks']}.", "danger")
                return redirect(url_for("staff.enter_marks", exam_id=exam_id, subject_id=subject_id, class_id=class_id))

        # Handle optional/required answer sheet upload
        uploaded_file = request.files.get("answer_sheet")
        new_filename, new_bytes, upload_err = _save_answer_sheet(uploaded_file)
        if upload_err:
            flash(upload_err, "danger")
            return redirect(url_for("staff.enter_marks", exam_id=exam_id, subject_id=subject_id, class_id=class_id))

        final_filename = new_filename or (existing["answer_sheet_file"] if existing else None)
        final_bytes = new_bytes if new_bytes is not None else (existing["answer_sheet_data"] if existing else None)
        if is_absent:
            final_filename = None
            final_bytes = None

        target_status = "submitted" if action_type == "submit" else "draft"

        if target_status == "submitted" and not is_absent and not final_filename:
            flash(f"Answer sheet photo (JPG/PNG, max 2 MB) is required before submitting {student['register_no']}.", "danger")
            return redirect(url_for("staff.enter_marks", exam_id=exam_id, subject_id=subject_id, class_id=class_id))

        try:
            if not existing:
                cur = db.execute(
                    """
                    INSERT INTO marks
                        (student_id, subject_id, exam_id, is_absent, marks_obtained, answer_sheet_file, answer_sheet_data, status, entered_by)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (student_id, subject_id, exam_id, is_absent, marks_val, final_filename, final_bytes, target_status, staff_id),
                )
                mark_id = cur.lastrowid
                _insert_audit_log(
                    db, mark_id, student_id, subject_id, exam_id,
                    None, marks_val, None, "draft" if target_status == "submitted" else target_status,
                    staff_id, "create",
                    "Marked Absent (AB)" if is_absent else None,
                )
                if target_status == "submitted":
                    _insert_audit_log(
                        db, mark_id, student_id, subject_id, exam_id,
                        marks_val, marks_val, "draft", "submitted",
                        staff_id, "submit", "Submitted for Principal approval",
                    )
            else:
                old_marks = existing["marks_obtained"]
                old_status = existing["status"]
                db.execute(
                    """
                    UPDATE marks
                    SET is_absent = ?, marks_obtained = ?, answer_sheet_file = ?, answer_sheet_data = ?,
                        status = ?, reject_reason = NULL, entered_by = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (is_absent, marks_val, final_filename, final_bytes, target_status, staff_id, existing["id"]),
                )
                if old_marks != marks_val or existing["is_absent"] != is_absent or new_filename:
                    _insert_audit_log(
                        db, existing["id"], student_id, subject_id, exam_id,
                        old_marks, marks_val, old_status, target_status,
                        staff_id, "update",
                        "Updated to Absent (AB)" if is_absent else None,
                    )
                if target_status == "submitted" and old_status != "submitted":
                    _insert_audit_log(
                        db, existing["id"], student_id, subject_id, exam_id,
                        marks_val, marks_val, old_status, "submitted",
                        staff_id, "submit", "Submitted for Principal approval",
                    )

            db.commit()
            log_staff_activity(
                staff_id,
                "mark_entry",
                f"{assignment['code']} | {student['register_no']} | {'AB' if is_absent else marks_val} ({target_status})",
            )
            flash(f"Saved {student['register_no']} ({'AB' if is_absent else marks_val}) as {target_status}.", "success")
        except DBIntegrityError as exc:
            db.rollback()
            flash(f"Database validation error: {exc}", "danger")

        return redirect(url_for("staff.enter_marks", exam_id=exam_id, subject_id=subject_id, class_id=class_id))

    # GET: fetch all active students in the class with any existing mark row
    rows = db.execute(
        """
        SELECT s.id AS student_id, s.register_no, u.name AS student_name,
               m.id AS mark_id, m.is_absent, m.marks_obtained, m.answer_sheet_file,
               m.status, m.reject_reason, m.updated_at
        FROM students s
        JOIN users u ON u.id = s.user_id
        LEFT JOIN marks m
            ON m.student_id = s.id AND m.subject_id = ? AND m.exam_id = ?
        WHERE s.class_id = ? AND u.is_active = 1
        ORDER BY s.register_no
        """,
        (subject_id, exam_id, class_id),
    ).fetchall()

    return render_template(
        "staff/enter_marks.html",
        assignment=assignment,
        exam=exam,
        rows=rows,
    )


@staff_bp.route("/answer-sheet/<int:mark_id>")
@login_required
def view_answer_sheet(mark_id):
    """
    Serve private answer sheet images ONLY to:
    - Principal or Admin
    - Staff assigned to that mark's subject & student class
    Students and unauthenticated users are strictly blocked.
    """
    role = session.get("role")
    if role not in ("staff", "principal", "admin"):
        abort(403)

    db = get_db()
    mark = db.execute(
        """
        SELECT m.answer_sheet_file, m.answer_sheet_data, m.subject_id, s.class_id
        FROM marks m
        JOIN students s ON s.id = m.student_id
        WHERE m.id = ?
        """,
        (mark_id,),
    ).fetchone()

    if not mark or not mark["answer_sheet_file"]:
        abort(404)

    if role == "staff":
        assigned = db.execute(
            """
            SELECT 1 FROM staff_subjects
            WHERE staff_user_id = ? AND subject_id = ? AND class_id = ?
            """,
            (session["user_id"], mark["subject_id"], mark["class_id"]),
        ).fetchone()
        if not assigned:
            abort(403)

    file_path = os.path.join(current_app.config["PRIVATE_UPLOAD_FOLDER"], mark["answer_sheet_file"])
    if os.path.exists(file_path):
        return send_from_directory(current_app.config["PRIVATE_UPLOAD_FOLDER"], mark["answer_sheet_file"])

    if mark["answer_sheet_data"]:
        ext = mark["answer_sheet_file"].rsplit(".", 1)[-1].lower()
        mime = "image/png" if ext == "png" else "image/jpeg"
        return send_file(io.BytesIO(bytes(mark["answer_sheet_data"])), mimetype=mime)

    abort(404)
