"""
Tests for Module 4: Staff Portal, assigned-subject restriction, answer sheet
JPG/PNG (<=2 MB) private uploads, absent (AB) marking, and audit/activity logs.
"""

import io
import pytest
from app import create_app
from db import get_connection


@pytest.fixture
def app(tmp_path):
    db_file = tmp_path / "test_vsb_m4.db"
    upload_dir = tmp_path / "private_uploads"
    return create_app({
        "TESTING": True,
        "DATABASE_PATH": str(db_file),
        "PRIVATE_UPLOAD_FOLDER": str(upload_dir),
    })


@pytest.fixture
def client(app):
    return app.test_client()


def _login_staff(client, staff_id="STF101", old_pwd="Staff1011", new_pwd="NewStaff99"):
    client.post("/login", data={"role": "staff", "identifier": staff_id, "password": old_pwd})
    client.post("/change-password", data={
        "current_password": old_pwd,
        "new_password": new_pwd,
        "confirm_password": new_pwd,
    })


def test_staff_cannot_access_unassigned_subject(app, client):
    _login_staff(client, "STF101", "Staff1011", "NewStaff99")
    conn = get_connection(app.config["DATABASE_PATH"])
    # CS3504 is assigned to STF102, not STF101
    sub_id = conn.execute("SELECT id FROM subjects WHERE code='CS3504'").fetchone()["id"]
    cls_id = conn.execute("SELECT id FROM classes WHERE department='CSE' LIMIT 1").fetchone()["id"]
    ex_id = conn.execute("SELECT id FROM exams LIMIT 1").fetchone()["id"]
    conn.close()

    res = client.get(f"/staff/marks/{ex_id}/{sub_id}/{cls_id}", follow_redirects=True)
    assert b"Access denied: you are not assigned" in res.data


def test_mark_entry_upload_validation_and_private_image_access(app, client):
    _login_staff(client, "STF101", "Staff1011", "NewStaff99")
    conn = get_connection(app.config["DATABASE_PATH"])
    sub_id = conn.execute("SELECT id FROM subjects WHERE code='CS3501'").fetchone()["id"]
    cls_id = conn.execute("SELECT id FROM classes WHERE department='CSE' LIMIT 1").fetchone()["id"]
    ex_id = conn.execute("SELECT id FROM exams LIMIT 1").fetchone()["id"]
    stu1_id = conn.execute("SELECT id FROM students WHERE register_no='922524104001'").fetchone()["id"]
    stu2_id = conn.execute("SELECT id FROM students WHERE register_no='922524104002'").fetchone()["id"]
    conn.close()

    url = f"/staff/marks/{ex_id}/{sub_id}/{cls_id}"

    # 1. Block marks > 100
    res_over = client.post(url, data={
        "student_id": str(stu1_id),
        "marks_obtained": "105",
        "action_type": "draft",
    }, follow_redirects=True)
    assert b"between 0 and 100" in res_over.data

    # 2. Block submit without answer sheet photo
    res_no_img = client.post(url, data={
        "student_id": str(stu1_id),
        "marks_obtained": "85",
        "action_type": "submit",
    }, follow_redirects=True)
    assert b"Answer sheet photo (JPG/PNG, max 2 MB) is required" in res_no_img.data

    # 3. Reject non-image file
    res_bad_ext = client.post(url, data={
        "student_id": str(stu1_id),
        "marks_obtained": "85",
        "action_type": "submit",
        "answer_sheet": (io.BytesIO(b"not an image"), "sheet.pdf"),
    }, content_type="multipart/form-data", follow_redirects=True)
    assert b"Only JPG and PNG images are allowed" in res_bad_ext.data

    # 4. Valid JPG upload + submit succeeds
    fake_jpg = b"\xff\xd8\xff\xe0" + b"0" * 128
    res_ok = client.post(url, data={
        "student_id": str(stu1_id),
        "marks_obtained": "88",
        "action_type": "submit",
        "answer_sheet": (io.BytesIO(fake_jpg), "page1.jpg"),
    }, content_type="multipart/form-data", follow_redirects=True)
    assert b"Saved 922524104001 (88) as submitted" in res_ok.data

    # 5. Absent student (AB) can submit without marks or answer sheet
    res_ab = client.post(url, data={
        "student_id": str(stu2_id),
        "is_absent": "1",
        "action_type": "submit",
    }, follow_redirects=True)
    assert b"Saved 922524104002 (AB) as submitted" in res_ab.data

    # Verify audit logs and staff_activity_logs
    conn = get_connection(app.config["DATABASE_PATH"])
    mark_id = conn.execute(
        "SELECT id FROM marks WHERE student_id = ? AND subject_id = ?",
        (stu1_id, sub_id),
    ).fetchone()["id"]
    audits = conn.execute("SELECT action FROM mark_audit_logs WHERE mark_id = ? ORDER BY id", (mark_id,)).fetchall()
    assert [a["action"] for a in audits] == ["create", "submit"]
    mark_entries = conn.execute("SELECT COUNT(*) FROM staff_activity_logs WHERE event_type = 'mark_entry'").fetchone()[0]
    assert mark_entries == 2
    conn.close()

    # Assigned staff can view private answer sheet
    img_ok = client.get(f"/staff/answer-sheet/{mark_id}")
    assert img_ok.status_code == 200
    assert img_ok.data.startswith(b"\xff\xd8\xff\xe0")

    client.get("/logout")

    # Unassigned staff (STF102) gets 403
    _login_staff(client, "STF102", "Staff1022", "NewStaff88")
    img_denied_staff = client.get(f"/staff/answer-sheet/{mark_id}")
    assert img_denied_staff.status_code == 403
    client.get("/logout")

    # Student gets 403
    client.post("/login", data={
        "role": "student",
        "identifier": "922524104001",
        "email": "aarav.922524104001@vsbec-demo.edu.in",
        "dob": "2005-04-12",
        "password": "Temp2026",
    })
    client.post("/change-password", data={
        "current_password": "Temp2026",
        "new_password": "Student99",
        "confirm_password": "Student99",
    })
    img_denied_stu = client.get(f"/staff/answer-sheet/{mark_id}")
    assert img_denied_stu.status_code == 403
