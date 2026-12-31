"""
Student Portal blueprint for V.S.B. Engineering College, Karur
Students can view ONLY their own published results and download a PDF marksheet.
"""

import io
import os
from flask import (
    Blueprint,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from auth import role_required
from db import get_db
from pdf_generator import generate_marksheet_pdf
from results import calculate_exam_summary

student_bp = Blueprint("student", __name__, url_prefix="/student")


def _get_student_profile(db, user_id):
    return db.execute(
        """
        SELECT s.id AS student_id, s.register_no, s.dob, s.parent_whatsapp,
               u.name, u.email, c.department, c.year, c.section
        FROM students s
        JOIN users u ON u.id = s.user_id
        JOIN classes c ON c.id = s.class_id
        WHERE s.user_id = ?
        """,
        (user_id,),
    ).fetchone()


def _get_published_marks(db, student_id, exam_id):
    return db.execute(
        """
        SELECT sub.code, sub.name AS subject_name, sub.max_marks, sub.pass_marks,
               m.is_absent, m.marks_obtained, m.updated_at
        FROM marks m
        JOIN subjects sub ON sub.id = m.subject_id
        WHERE m.student_id = ? AND m.exam_id = ? AND m.status = 'published'
        ORDER BY sub.code
        """,
        (student_id, exam_id),
    ).fetchall()


@student_bp.route("/dashboard")
@role_required("student")
def dashboard():
    db = get_db()
    student = _get_student_profile(db, session["user_id"])
    if not student:
        flash("Student profile not found.", "danger")
        return redirect(url_for("logout"))

    # List exams that have at least one published mark for this student
    exams = db.execute(
        """
        SELECT DISTINCT ex.*
        FROM exams ex
        JOIN marks m ON m.exam_id = ex.id
        WHERE m.student_id = ? AND m.status = 'published' AND ex.is_active = 1
        ORDER BY ex.academic_year DESC, ex.semester DESC, ex.id DESC
        """,
        (student["student_id"],),
    ).fetchall()

    selected_exam = None
    summary = None
    if exams:
        selected_exam_id = request.args.get("exam_id", type=int) or exams[0]["id"]
        selected_exam = next((ex for ex in exams if ex["id"] == selected_exam_id), exams[0])
        mark_rows = _get_published_marks(db, student["student_id"], selected_exam["id"])
        summary = calculate_exam_summary(mark_rows)

    return render_template(
        "student/dashboard.html",
        student=student,
        exams=exams,
        selected_exam=selected_exam,
        summary=summary,
    )


@student_bp.route("/marksheet/<int:exam_id>/pdf")
@role_required("student")
def download_pdf(exam_id):
    db = get_db()
    student = _get_student_profile(db, session["user_id"])
    exam = db.execute("SELECT * FROM exams WHERE id = ? AND is_active = 1", (exam_id,)).fetchone()
    if not student or not exam:
        flash("Result not found.", "warning")
        return redirect(url_for("student.dashboard"))

    mark_rows = _get_published_marks(db, student["student_id"], exam_id)
    if not mark_rows:
        flash("No published results available for this exam yet.", "warning")
        return redirect(url_for("student.dashboard"))

    summary = calculate_exam_summary(mark_rows)
    logo_abs = os.path.join(current_app.root_path, "static", current_app.config["COLLEGE_LOGO_PATH"])

    pdf_bytes = generate_marksheet_pdf(
        current_app.config["COLLEGE_NAME"],
        current_app.config["COLLEGE_SUBTITLE"],
        logo_abs,
        student,
        exam,
        summary,
    )

    filename = f"{student['register_no']}_Sem{exam['semester']}_Marksheet.pdf"
    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=filename,
    )
