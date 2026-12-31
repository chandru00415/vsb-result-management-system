"""
Tests for the public /demo page and strictness of real /login.
"""

import pytest
from app import create_app
from db import get_connection


@pytest.fixture
def app(tmp_path):
    db_file = tmp_path / "test_vsb_demo.db"
    upload_dir = tmp_path / "private_uploads"
    return create_app({
        "TESTING": True,
        "DATABASE_PATH": str(db_file),
        "PRIVATE_UPLOAD_FOLDER": str(upload_dir),
    })


@pytest.fixture
def client(app):
    return app.test_client()


def test_demo_page_branding_determinism_and_no_db_writes(app, client):
    res1 = client.get("/demo?id=ANYID999")
    res2 = client.get("/demo?id=ANYID999")

    assert res1.status_code == 200
    assert res1.data == res2.data  # Same ID always shows exact same marks
    assert b"Demo College" in res1.data
    assert b"SAMPLE DATA - NOT A REAL RESULT" in res1.data
    assert b"V.S.B." not in res1.data
    assert b"vsb_logo.png" not in res1.data
    assert b"Download PDF" not in res1.data

    # Verify zero DB writes from /demo
    conn = get_connection(app.config["DATABASE_PATH"])
    assert conn.execute("SELECT COUNT(*) FROM users WHERE username = 'ANYID999'").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM notification_logs").fetchone()[0] == 0
    conn.close()


def test_real_login_remains_strict(client):
    # Arbitrary ID that works on /demo MUST fail on real /login
    res = client.post("/login", data={
        "role": "student",
        "identifier": "ANYID999",
        "email": "any@example.com",
        "dob": "2005-01-01",
        "password": "AnyPassword1",
    })
    assert res.status_code == 401
    assert b"Invalid credentials" in res.data
