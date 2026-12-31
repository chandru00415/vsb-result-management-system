"""
Tests for Module 6: Student Portal (view only own published results)
and PDF marksheet download.
"""

import io
import pytest
from app import create_app
from db import get_connection


@pytest.fixture
def app(tmp_path):
    db_file = tmp_path / "test_vsb_m6.db"
    upload_dir = tmp_path / "private_uploads"
    return create_app({
        "TESTING": True,
        "DATABASE_PATH": str(db_file),
        "PRIVATE_UPLOAD_FOLDER": str(upload_dir),
    })


@pytest.fixture
def client(app):
    return app.test_client()


def _login_student(client, reg_no, email, dob):
    client.post("/login", data={
        "role": "student",
        "identifier": reg_no,
        "email": email,
        "dob": dob,
        "password": "Temp2026",
    })
    client.post("/change-password", data={
        "current_password": "Temp2026",
        "new_password": "Student99",
        "confirm_password": "Student99",
    })


def test_student_views_only_own_published_results_and_downloads_pdf(app, client):
    # Staff submits 2 subjects for student 1 (CS3501=88, CS3502=38 -> U)
    client.post("/login", data={"role": "staff", "identifier": "STF101", "password": "Staff1011"})
    client.post("/change-password", data={
        "current_password": "Staff1011",
        "new_password": "NewStaff99",
        "confirm_password": "NewStaff99",
    })

    conn = get_connection(app.config["DATABASE_PATH"])
    sub1_id = conn.execute("SELECT id FROM subjects WHERE code='CS3501'").fetchone()["id"]
    sub2_id = conn.execute("SELECT id FROM subjects WHERE code='CS3502'").fetchone()["id"]
    cls_id = conn.execute("SELECT id FROM classes WHERE department='CSE' LIMIT 1").fetchone()["id"]
    ex_id = conn.execute("SELECT id FROM exams LIMIT 1").fetchone()["id"]
    stu1_id = conn.execute("SELECT id FROM students WHERE register_no='922524104001'").fetchone()["id"]
    conn.close()

    fake_jpg = b"\xff\xd8\xff\xe0" + b"0" * 64
    client.post(f"/staff/marks/{ex_id}/{sub1_id}/{cls_id}", data={
        "student_id": str(stu1_id),
        "marks_obtained": "88",
        "action_type": "submit",
        "answer_sheet": (io.BytesIO(fake_jpg), "s1.jpg"),
    }, content_type="multipart/form-data")
    client.post(f"/staff/marks/{ex_id}/{sub2_id}/{cls_id}", data={
        "student_id": str(stu1_id),
        "marks_obtained": "38",
        "action_type": "submit",
        "answer_sheet": (io.BytesIO(fake_jpg), "s2.jpg"),
    }, content_type="multipart/form-data")
    client.get("/logout")

    # Before publishing, student 1 sees no published results and cannot download PDF
    _login_student(client, "922524104001", "aarav.922524104001@vsbec-demo.edu.in", "2005-04-12")
    res_before = client.get("/student/dashboard")
    assert b"No Published Results Yet" in res_before.data
    pdf_before = client.get(f"/student/marksheet/{ex_id}/pdf", follow_redirects=True)
    assert b"No published results available" in pdf_before.data
    client.get("/logout")

    # Principal approves & publishes
    client.post("/login", data={"role": "principal", "identifier": "principal01", "password": "Principal1234"})
    client.post(f"/principal/exams/{ex_id}/approve-all")
    client.post(f"/principal/exams/{ex_id}/publish")
    client.get("/logout")

    # Student 1 logs in and sees published results + downloads PDF
    client.post("/login", data={
        "role": "student",
        "identifier": "922524104001",
        "email": "aarav.922524104001@vsbec-demo.edu.in",
        "dob": "2005-04-12",
        "password": "Student99",
    })
    res_after = client.get("/student/dashboard")
    assert b"CS3501" in res_after.data
    assert b"CS3502" in res_after.data
    assert b"Download PDF Marksheet" in res_after.data

    pdf_res = client.get(f"/student/marksheet/{ex_id}/pdf")
    assert pdf_res.status_code == 200
    assert pdf_res.mimetype == "application/pdf"
    assert pdf_res.data.startswith(b"%PDF-")
    client.get("/logout")

    # Student 2 does NOT see Student 1's results
    _login_student(client, "922524104002", "divya.922524104002@vsbec-demo.edu.in", "2005-07-19")
    res_s2 = client.get("/student/dashboard")
    assert b"No Published Results Yet" in res_s2.data
