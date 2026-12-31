"""
Tests for Module 5: Anna University result calculation, Principal approval/rejection/
publication, private staff activity page, and Demo Mode SMS/WhatsApp notifications.
"""

import io
import pytest
from app import create_app
from db import get_connection
from results import calculate_exam_summary, get_subject_grade


@pytest.fixture
def app(tmp_path):
    db_file = tmp_path / "test_vsb_m5.db"
    upload_dir = tmp_path / "private_uploads"
    return create_app({
        "TESTING": True,
        "DATABASE_PATH": str(db_file),
        "PRIVATE_UPLOAD_FOLDER": str(upload_dir),
    })


@pytest.fixture
def client(app):
    return app.test_client()


def test_anna_university_grade_bands():
    assert get_subject_grade(95, 45, 0) == ("O", True)
    assert get_subject_grade(85, 45, 0) == ("A+", True)
    assert get_subject_grade(75, 45, 0) == ("A", True)
    assert get_subject_grade(65, 45, 0) == ("B+", True)
    assert get_subject_grade(55, 45, 0) == ("B", True)
    assert get_subject_grade(45, 45, 0) == ("C", True)
    assert get_subject_grade(44, 45, 0) == ("U", False)
    assert get_subject_grade(35, 45, 0) == ("U", False)
    assert get_subject_grade(None, 45, 1) == ("AB", False)

    # Overall U if any subject is < 45 or AB
    summary_u = calculate_exam_summary([
        {"marks_obtained": 92, "max_marks": 100, "pass_marks": 45, "is_absent": 0},
        {"marks_obtained": 40, "max_marks": 100, "pass_marks": 45, "is_absent": 0},
    ])
    assert summary_u["overall_result"] == "U"
    assert summary_u["overall_grade"] == "U"

    summary_pass = calculate_exam_summary([
        {"marks_obtained": 92, "max_marks": 100, "pass_marks": 45, "is_absent": 0},
        {"marks_obtained": 84, "max_marks": 100, "pass_marks": 45, "is_absent": 0},
    ])
    assert summary_pass["overall_result"] == "PASS"
    assert summary_pass["overall_grade"] == "A+"


def test_principal_workflow_and_demo_notifications(app, client):
    # Staff logs in, changes pwd, submits 2 marks (stu1=88 with sheet, stu2=AB)
    client.post("/login", data={"role": "staff", "identifier": "STF101", "password": "Staff1011"})
    client.post("/change-password", data={
        "current_password": "Staff1011",
        "new_password": "NewStaff99",
        "confirm_password": "NewStaff99",
    })

    conn = get_connection(app.config["DATABASE_PATH"])
    sub_id = conn.execute("SELECT id FROM subjects WHERE code='CS3501'").fetchone()["id"]
    cls_id = conn.execute("SELECT id FROM classes WHERE department='CSE' LIMIT 1").fetchone()["id"]
    ex_id = conn.execute("SELECT id FROM exams LIMIT 1").fetchone()["id"]
    stu1_id = conn.execute("SELECT id FROM students WHERE register_no='922524104001'").fetchone()["id"]
    stu2_id = conn.execute("SELECT id FROM students WHERE register_no='922524104002'").fetchone()["id"]
    conn.close()

    url = f"/staff/marks/{ex_id}/{sub_id}/{cls_id}"
    client.post(url, data={
        "student_id": str(stu1_id),
        "marks_obtained": "88",
        "action_type": "submit",
        "answer_sheet": (io.BytesIO(b"\xff\xd8\xff\xe0" + b"0" * 64), "p1.jpg"),
    }, content_type="multipart/form-data")
    client.post(url, data={
        "student_id": str(stu2_id),
        "is_absent": "1",
        "action_type": "submit",
    })

    # Staff cannot access Principal's private staff-activity page
    denied = client.get("/principal/staff-activity", follow_redirects=True)
    assert b"Access denied" in denied.data
    client.get("/logout")

    # Principal logs in
    client.post("/login", data={"role": "principal", "identifier": "principal01", "password": "Principal1234"})

    # View private staff activity page
    act = client.get("/principal/staff-activity")
    assert act.status_code == 200
    assert b"STF101" in act.data
    assert b"MARK ENTRY" in act.data

    conn = get_connection(app.config["DATABASE_PATH"])
    m1_id = conn.execute("SELECT id FROM marks WHERE student_id=? AND subject_id=?", (stu1_id, sub_id)).fetchone()["id"]
    m2_id = conn.execute("SELECT id FROM marks WHERE student_id=? AND subject_id=?", (stu2_id, sub_id)).fetchone()["id"]
    conn.close()

    # Reject m2 with reason, approve m1, then publish
    res_rej = client.post(f"/principal/marks/{m2_id}/reject", data={"reject_reason": "Verify attendance"}, follow_redirects=True)
    assert b"Mark rejected" in res_rej.data

    res_app = client.post(f"/principal/marks/{m1_id}/approve", follow_redirects=True)
    assert b"Mark approved" in res_app.data

    res_pub = client.post(f"/principal/exams/{ex_id}/publish", follow_redirects=True)
    assert b"Published 1 mark(s)! 2 parent SMS/WhatsApp notification(s) logged (Demo mode)." in res_pub.data

    # Verify notification_logs & mark_audit_logs
    conn = get_connection(app.config["DATABASE_PATH"])
    notifs = conn.execute("SELECT channel, mode, status FROM notification_logs ORDER BY id").fetchall()
    assert [(n["channel"], n["mode"], n["status"]) for n in notifs] == [
        ("sms", "demo", "logged"),
        ("whatsapp", "demo", "logged"),
    ]
    actions = [
        r["action"]
        for r in conn.execute("SELECT action FROM mark_audit_logs WHERE mark_id=? ORDER BY id", (m1_id,)).fetchall()
    ]
    assert actions == ["create", "submit", "approve", "publish"]
    conn.close()
