"""
Tests for Module 3: Admin Portal (student/staff creation, bulk CSV upload,
subject assignments, password reset/unlock, and soft deactivation).
"""

import io
import pytest
from app import create_app
from db import get_connection


@pytest.fixture
def app(tmp_path):
    db_file = tmp_path / "test_vsb_m3.db"
    upload_dir = tmp_path / "private_uploads"
    return create_app({
        "TESTING": True,
        "DATABASE_PATH": str(db_file),
        "PRIVATE_UPLOAD_FOLDER": str(upload_dir),
    })


@pytest.fixture
def client(app):
    return app.test_client()


def _login_admin(client):
    return client.post("/login", data={
        "role": "admin",
        "identifier": "admin01",
        "password": "Admin1234",
    }, follow_redirects=True)


def test_create_student_and_bulk_csv_upload(app, client):
    _login_admin(client)

    conn = get_connection(app.config["DATABASE_PATH"])
    class_id = conn.execute("SELECT id FROM classes WHERE department='CSE' LIMIT 1").fetchone()["id"]
    conn.close()

    # 1. Create single student
    res = client.post("/admin/students/create", data={
        "name": "Deepak V",
        "register_no": "922524104007",
        "email": "deepak.922524104007@vsbec-demo.edu.in",
        "dob": "2005-03-11",
        "parent_whatsapp": "+919000000007",
        "class_id": str(class_id),
        "temporary_password": "Temp2026a",
    }, follow_redirects=True)
    assert b"Student Deepak V (922524104007) created" in res.data

    # 2. Sample CSV download
    csv_dl = client.get("/admin/students/sample-csv")
    assert csv_dl.status_code == 200
    assert b"register_no" in csv_dl.data

    # 3. Bulk CSV upload (2 valid + 1 weak password row)
    csv_content = (
        "name,register_no,email,dob,parent_whatsapp,department,year,section,temporary_password\n"
        "Harini R,922524104008,harini.08@vsbec-demo.edu.in,2005-08-21,+919000000008,IT,3,A,Temp2026b\n"
        "Surya K,922524104009,surya.09@vsbec-demo.edu.in,2005-10-05,+919000000009,ECE,3,A,Temp2026c\n"
        "Bad Row,922524104010,bad.10@vsbec-demo.edu.in,2005-01-01,+919000000010,CSE,3,A,short\n"
    )
    res_bulk = client.post(
        "/admin/students/bulk-csv",
        data={"csv_file": (io.BytesIO(csv_content.encode("utf-8")), "students.csv")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert b"2 student(s) added" in res_bulk.data
    assert b"Some rows were skipped" in res_bulk.data


def test_create_staff_subject_and_assignment(app, client):
    _login_admin(client)

    res_stf = client.post("/admin/staff/create", data={
        "staff_id": "STF103",
        "name": "Prof. R. Aravind",
        "email": "aravind.cse@vsbec-demo.edu.in",
        "temporary_password": "Staff1033",
    }, follow_redirects=True)
    assert b"Staff Prof. R. Aravind (STF103) created" in res_stf.data

    res_sub = client.post("/admin/subjects/create", data={
        "code": "CS3506",
        "name": "Compiler Design",
        "semester": "5",
        "max_marks": "100",
        "pass_marks": "45",
    }, follow_redirects=True)
    assert b"Subject CS3506 - Compiler Design added" in res_sub.data

    conn = get_connection(app.config["DATABASE_PATH"])
    staff_uid = conn.execute("SELECT id FROM users WHERE username='STF103'").fetchone()["id"]
    sub_id = conn.execute("SELECT id FROM subjects WHERE code='CS3506'").fetchone()["id"]
    cls_id = conn.execute("SELECT id FROM classes WHERE department='CSE' LIMIT 1").fetchone()["id"]
    conn.close()

    res_assign = client.post("/admin/assignments/create", data={
        "staff_user_id": str(staff_uid),
        "subject_id": str(sub_id),
        "class_id": str(cls_id),
    }, follow_redirects=True)
    assert b"Subject assigned to staff successfully" in res_assign.data


def test_reset_unlock_and_deactivate_user(app, client):
    # Lock student 922524104001 via 5 failed attempts
    for _ in range(5):
        client.post("/login", data={
            "role": "student",
            "identifier": "922524104001",
            "email": "aarav.922524104001@vsbec-demo.edu.in",
            "dob": "2005-04-12",
            "password": "WrongPassword1",
        })

    _login_admin(client)
    conn = get_connection(app.config["DATABASE_PATH"])
    stu_uid = conn.execute("SELECT id FROM users WHERE username='922524104001'").fetchone()["id"]
    conn.close()

    # Reset & unlock
    res_reset = client.post(f"/admin/users/{stu_uid}/reset-password", data={
        "new_password": "Reset2026",
    }, follow_redirects=True)
    assert b"Password reset &amp; account unlocked" in res_reset.data

    # Deactivate user
    client.post(f"/admin/users/{stu_uid}/toggle-active", follow_redirects=True)
    client.get("/logout")

    # Deactivated student cannot log in even with new password
    res_login = client.post("/login", data={
        "role": "student",
        "identifier": "922524104001",
        "email": "aarav.922524104001@vsbec-demo.edu.in",
        "dob": "2005-04-12",
        "password": "Reset2026",
    })
    assert res_login.status_code == 401
    assert b"deactivated" in res_login.data
