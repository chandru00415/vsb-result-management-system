"""
Principal Portal blueprint for V.S.B. Engineering College, Karur
Handles mark approval, rejection (with reason), result publication,
parent SMS/WhatsApp notifications, private staff activity monitoring,
and immutable mark audit logs.
"""

from flask import (
    Blueprint,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from auth import role_required
from db import get_db
from notifications import send_result_notifications

principal_bp = Blueprint("principal", __name__, url_prefix="/principal")


def _log_audit(db, mark_row, new_status, changed_by, action, remarks=None):
    db.execute(
        """
        INSERT INTO mark_audit_logs
            (mark_id, student_id, subject_id, exam_id, old_marks, new_marks, old_status, new_status, remarks, changed_by, action)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            mark_row["id"],
            mark_row["student_id"],
            mark_row["subject_id"],
            mark_row["exam_id"],
            mark_row["marks_obtained"],
            mark_row["marks_obtained"],
            mark_row["status"],
            new_status,
            remarks,
            changed_by,
            action,
        ),
    )


@principal_bp.route("/dashboard")
@role_required("principal")
def dashboard():
    db = get_db()
    exams = db.execute(
        "SELECT * FROM exams WHERE is_active = 1 ORDER BY academic_year DESC, semester DESC, id DESC"
    ).fetchall()

    selected_exam_id = request.args.get("exam_id", type=int)
    if not selected_exam_id and exams:
        selected_exam_id = exams[0]["id"]

    marks = []
    counts = {"submitted": 0, "approved": 0, "published": 0, "rejected": 0}
    if selected_exam_id:
        marks = db.execute(
            """
            SELECT m.*, s.register_no, stu_u.name AS student_name,
                   sub.code AS subject_code, sub.name AS subject_name, sub.pass_marks,
                   c.department, c.year, c.section,
                   stf_u.username AS staff_id, stf_u.name AS staff_name
            FROM marks m
            JOIN students s ON s.id = m.student_id
            JOIN users stu_u ON stu_u.id = s.user_id
            JOIN classes c ON c.id = s.class_id
            JOIN subjects sub ON sub.id = m.subject_id
            JOIN users stf_u ON stf_u.id = m.entered_by
            WHERE m.exam_id = ?
            ORDER BY
                CASE m.status
                    WHEN 'submitted' THEN 1
                    WHEN 'approved' THEN 2
                    WHEN 'rejected' THEN 3
                    WHEN 'published' THEN 4
                    ELSE 5
                END,
                sub.code, s.register_no
            """,
            (selected_exam_id,),
        ).fetchall()

        for m in marks:
            if m["status"] in counts:
                counts[m["status"]] += 1

    return render_template(
        "principal/dashboard.html",
        exams=exams,
        selected_exam_id=selected_exam_id,
        marks=marks,
        counts=counts,
    )


@principal_bp.route("/marks/<int:mark_id>/approve", methods=["POST"])
@role_required("principal")
def approve_mark(mark_id):
    db = get_db()
    mark = db.execute("SELECT * FROM marks WHERE id = ?", (mark_id,)).fetchone()
    if not mark or mark["status"] != "submitted":
        flash("Only submitted marks can be approved.", "warning")
        return redirect(url_for("principal.dashboard"))

    db.execute(
        "UPDATE marks SET status = 'approved', reject_reason = NULL, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (mark_id,),
    )
    _log_audit(db, mark, "approved", session["user_id"], "approve", "Approved by Principal")
    db.commit()
    flash("Mark approved.", "success")
    return redirect(url_for("principal.dashboard", exam_id=mark["exam_id"]))


@principal_bp.route("/marks/<int:mark_id>/reject", methods=["POST"])
@role_required("principal")
def reject_mark(mark_id):
    reason = request.form.get("reject_reason", "").strip()
    if not reason:
        flash("Please provide a reason when rejecting a mark.", "danger")
        return redirect(url_for("principal.dashboard"))

    db = get_db()
    mark = db.execute("SELECT * FROM marks WHERE id = ?", (mark_id,)).fetchone()
    if not mark or mark["status"] not in ("submitted", "approved"):
        flash("Only submitted or approved marks can be rejected.", "warning")
        return redirect(url_for("principal.dashboard"))

    db.execute(
        "UPDATE marks SET status = 'rejected', reject_reason = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (reason, mark_id),
    )
    _log_audit(db, mark, "rejected", session["user_id"], "reject", reason)
    db.commit()
    flash("Mark rejected and sent back to staff.", "info")
    return redirect(url_for("principal.dashboard", exam_id=mark["exam_id"]))


@principal_bp.route("/exams/<int:exam_id>/approve-all", methods=["POST"])
@role_required("principal")
def approve_all(exam_id):
    db = get_db()
    submitted = db.execute(
        "SELECT * FROM marks WHERE exam_id = ? AND status = 'submitted'",
        (exam_id,),
    ).fetchall()

    if not submitted:
        flash("No submitted marks pending approval for this exam.", "info")
        return redirect(url_for("principal.dashboard", exam_id=exam_id))

    for mark in submitted:
        db.execute(
            "UPDATE marks SET status = 'approved', reject_reason = NULL, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (mark["id"],),
        )
        _log_audit(db, mark, "approved", session["user_id"], "approve", "Bulk approved by Principal")

    db.commit()
    flash(f"Approved {len(submitted)} submitted mark(s).", "success")
    return redirect(url_for("principal.dashboard", exam_id=exam_id))


@principal_bp.route("/exams/<int:exam_id>/publish", methods=["POST"])
@role_required("principal")
def publish_results(exam_id):
    db = get_db()
    approved = db.execute(
        "SELECT * FROM marks WHERE exam_id = ? AND status = 'approved'",
        (exam_id,),
    ).fetchall()

    if not approved:
        flash("No approved marks ready to publish for this exam.", "warning")
        return redirect(url_for("principal.dashboard", exam_id=exam_id))

    student_ids = []
    for mark in approved:
        db.execute(
            "UPDATE marks SET status = 'published', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (mark["id"],),
        )
        _log_audit(db, mark, "published", session["user_id"], "publish", "Published by Principal")
        student_ids.append(mark["student_id"])

    db.commit()

    demo_mode = current_app.config.get("NOTIFICATION_DEMO_MODE", True)
    notif_count = send_result_notifications(db, exam_id, student_ids, demo_mode=demo_mode)

    flash(
        f"Published {len(approved)} mark(s)! {notif_count} parent SMS/WhatsApp notification(s) logged ({'Demo' if demo_mode else 'Live'} mode).",
        "success",
    )
    return redirect(url_for("principal.dashboard", exam_id=exam_id))


@principal_bp.route("/staff-activity")
@role_required("principal")
def staff_activity():
    """Private Principal-only page showing staff login, logout, and mark entry times."""
    db = get_db()
    logs = db.execute(
        """
        SELECT sal.id, sal.event_type, sal.details, sal.timestamp,
               u.username AS staff_id, u.name AS staff_name
        FROM staff_activity_logs sal
        JOIN users u ON u.id = sal.staff_user_id
        ORDER BY sal.id DESC
        LIMIT 200
        """
    ).fetchall()
    return render_template("principal/staff_activity.html", logs=logs)


@principal_bp.route("/audit-logs")
@role_required("principal")
def audit_logs():
    """View immutable mark audit logs and parent notification logs."""
    db = get_db()
    audits = db.execute(
        """
        SELECT mal.*, s.register_no, sub.code AS subject_code, ex.name AS exam_name,
               u.username AS actor_username, u.name AS actor_name
        FROM mark_audit_logs mal
        JOIN students s ON s.id = mal.student_id
        JOIN subjects sub ON sub.id = mal.subject_id
        JOIN exams ex ON ex.id = mal.exam_id
        JOIN users u ON u.id = mal.changed_by
        ORDER BY mal.id DESC
        LIMIT 200
        """
    ).fetchall()

    notifications = db.execute(
        """
        SELECT nl.*, s.register_no, u.name AS student_name, ex.name AS exam_name
        FROM notification_logs nl
        JOIN students s ON s.id = nl.student_id
        JOIN users u ON u.id = s.user_id
        JOIN exams ex ON ex.id = nl.exam_id
        ORDER BY nl.id DESC
        LIMIT 200
        """
    ).fetchall()

    return render_template(
        "principal/audit_logs.html",
        audits=audits,
        notifications=notifications,
    )
