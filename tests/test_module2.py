"""
Tests for Module 2: Authentication, password policy, forced change,
5-attempt lockout, session timeout, RBAC, and staff login/logout logging.
"""

from datetime import datetime, timedelta, timezone
import pytest
from app import create_app
from db import get_connection


@pytest.fixture
def app(tmp_path):
    db_file = tmp_path / "test_vsb_m2.db"
    upload_dir = tmp_path / "private_uploads"
    return create_app({
        "TESTING": True,
        "DATABASE_PATH": str(db_file),
        "PRIVATE_UPLOAD_FOLDER": str(upload_dir),
    })


@pytest.fixture
def client(app):
    return app.test_client()


def test_admin_and_principal_login_and_rbac(client):
    # Admin login
    res = client.post("/login", data={
        "role": "admin",
        "identifier": "admin01",
        "password": "Admin1234",
    }, follow_redirects=True)
    assert res.status_code == 200
    assert b"ADMIN PORTAL" in res.data

    # Admin blocked from principal & staff dashboards
    res_p = client.get("/principal/dashboard", follow_redirects=True)
    assert b"Access denied" in res_p.data

    client.get("/logout")

    # Principal login
    res = client.post("/login", data={
        "role": "principal",
        "identifier": "principal01",
        "password": "Principal1234",
    }, follow_redirects=True)
    assert res.status_code == 200
    assert b"PRINCIPAL PORTAL" in res.data


def test_staff_forced_password_change_and_activity_logs(app, client):
    # Staff logs in with temporary password
    res = client.post("/login", data={
        "role": "staff",
        "identifier": "STF101",
        "password": "Staff1011",
    }, follow_redirects=False)
    assert res.status_code == 302
    assert "/change-password" in res.location

    # Cannot bypass /change-password to reach /staff/dashboard
    bypass = client.get("/staff/dashboard", follow_redirects=False)
    assert bypass.status_code == 302
    assert "/change-password" in bypass.location

    # Weak password rejected (letters only)
    weak = client.post("/change-password", data={
        "current_password": "Staff1011",
        "new_password": "onlyletters",
        "confirm_password": "onlyletters",
    })
    assert weak.status_code == 400
    assert b"at least one number" in weak.data

    # Valid password accepted
    ok = client.post("/change-password", data={
        "current_password": "Staff1011",
        "new_password": "NewStaff99",
        "confirm_password": "NewStaff99",
    }, follow_redirects=True)
    assert ok.status_code == 200
    assert b"STAFF PORTAL" in ok.data

    client.get("/logout")

    # Verify login & logout logged in staff_activity_logs
    conn = get_connection(app.config["DATABASE_PATH"])
    try:
        events = [
            row["event_type"]
            for row in conn.execute("SELECT event_type FROM staff_activity_logs ORDER BY id").fetchall()
        ]
        assert events == ["login", "logout"]
    finally:
        conn.close()


def test_student_4_field_login_and_lockout_after_5_attempts(client):
    # Wrong DOB fails
    bad = client.post("/login", data={
        "role": "student",
        "identifier": "922524104001",
        "email": "aarav.922524104001@vsbec-demo.edu.in",
        "dob": "2000-01-01",
        "password": "Temp2026",
    })
    assert bad.status_code == 401
    assert b"4 attempt(s) remaining" in bad.data

    # 4 more wrong password attempts -> locks on 5th
    for _ in range(4):
        res = client.post("/login", data={
            "role": "student",
            "identifier": "922524104001",
            "email": "aarav.922524104001@vsbec-demo.edu.in",
            "dob": "2005-04-12",
            "password": "WrongPassword1",
        })
    assert b"Account locked after 5 failed login attempts" in res.data

    # Even correct credentials are rejected while locked
    locked = client.post("/login", data={
        "role": "student",
        "identifier": "922524104001",
        "email": "aarav.922524104001@vsbec-demo.edu.in",
        "dob": "2005-04-12",
        "password": "Temp2026",
    })
    assert locked.status_code == 401
    assert b"Account is locked" in locked.data


def test_session_inactivity_timeout(client):
    client.post("/login", data={
        "role": "admin",
        "identifier": "admin01",
        "password": "Admin1234",
    })
    # Simulate 31 minutes of inactivity
    with client.session_transaction() as sess:
        sess["last_activity"] = (datetime.now(timezone.utc) - timedelta(minutes=31)).timestamp()

    res = client.get("/admin/dashboard", follow_redirects=True)
    assert res.status_code == 200
    assert b"session expired due to inactivity" in res.data
