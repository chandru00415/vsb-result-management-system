"""
Authentication, password policy, lockout, session timeout, and RBAC decorators
for V.S.B. Engineering College, Karur - Student Result Management System.
"""

import re
from datetime import datetime, timezone
from functools import wraps
from flask import current_app, flash, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from db import get_db


def validate_password_strength(password):
    """
    Validate password meets college security policy:
    - Minimum 8 characters
    - Contains at least one letter (A-Z or a-z)
    - Contains at least one number (0-9)
    Returns (is_valid: bool, error_message: str | None).
    """
    if not password or len(password) < 8:
        return False, "Password must be at least 8 characters long."
    if not re.search(r"[A-Za-z]", password):
        return False, "Password must contain at least one letter."
    if not re.search(r"[0-9]", password):
        return False, "Password must contain at least one number."
    return True, None


def log_staff_activity(staff_user_id, event_type, details=None):
    """Record staff login, logout, or mark_entry in staff_activity_logs."""
    db = get_db()
    db.execute(
        """
        INSERT INTO staff_activity_logs (staff_user_id, event_type, details)
        VALUES (?, ?, ?)
        """,
        (staff_user_id, event_type, details),
    )
    db.commit()


def check_session_timeout():
    """
    Enforce inactivity session timeout (default 30 minutes).
    Called in app.before_request.
    """
    if "user_id" not in session:
        return None

    now_ts = datetime.now(timezone.utc).timestamp()
    last_ts = session.get("last_activity")
    timeout_secs = current_app.config["PERMANENT_SESSION_LIFETIME"].total_seconds()

    if last_ts is not None and (now_ts - last_ts) > timeout_secs:
        role = session.get("role")
        user_id = session.get("user_id")
        if role == "staff" and user_id:
            log_staff_activity(user_id, "logout", "Session timed out due to inactivity")
        session.clear()
        flash("Your session expired due to inactivity. Please log in again.", "warning")
        return redirect(url_for("login", role=role or "student"))

    session["last_activity"] = now_ts

    # Force password change before accessing any other page
    allowed_endpoints = {"change_password", "logout", "static"}
    if session.get("must_change_password") and request.endpoint not in allowed_endpoints:
        return redirect(url_for("change_password"))

    return None


def login_required(view):
    """Require an authenticated, active user."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def role_required(*allowed_roles):
    """Require the logged-in user to have one of the specified roles."""
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if session.get("role") not in allowed_roles:
                flash("Access denied: you do not have permission to view this page.", "danger")
                return redirect(url_for("dashboard"))
            return view(*args, **kwargs)
        return wrapped
    return decorator


def authenticate_user(role, identifier, password, email=None, dob=None):
    """
    Authenticate a user for the given role.
    - For 'student': requires register_no (identifier), email, dob, and password.
    - For 'staff', 'principal', 'admin': requires username/staff_id (identifier) and password.
    Handles 5-attempt lockout and resets failed_attempts on success.
    Returns (user_row | None, error_message | None).
    """
    db = get_db()
    user = db.execute(
        "SELECT * FROM users WHERE username = ? AND role = ?",
        (identifier.strip(), role),
    ).fetchone()

    if not user:
        return None, "Invalid credentials."

    if not user["is_active"]:
        return None, "This account has been deactivated. Contact the Exam Cell Admin."

    if user["is_locked"]:
        return None, "Account is locked after 5 failed attempts. Contact Admin to unlock and reset your password."

    # Verify password and (for students) email + DOB
    valid = check_password_hash(user["password_hash"], password)
    if valid and role == "student":
        student = db.execute(
            "SELECT dob FROM students WHERE user_id = ?",
            (user["id"],),
        ).fetchone()
        if (
            not student
            or not email
            or user["email"].lower() != email.strip().lower()
            or student["dob"] != (dob or "").strip()
        ):
            valid = False

    if not valid:
        new_attempts = user["failed_attempts"] + 1
        max_attempts = current_app.config["MAX_FAILED_ATTEMPTS"]
        is_locked = 1 if new_attempts >= max_attempts else 0
        db.execute(
            "UPDATE users SET failed_attempts = ?, is_locked = ? WHERE id = ?",
            (new_attempts, is_locked, user["id"]),
        )
        db.commit()
        if is_locked:
            return None, "Account locked after 5 failed login attempts. Contact Admin to unlock."
        remaining = max_attempts - new_attempts
        return None, f"Invalid credentials. {remaining} attempt(s) remaining before lockout."

    # Successful login: reset failed_attempts
    db.execute(
        "UPDATE users SET failed_attempts = 0 WHERE id = ?",
        (user["id"],),
    )
    db.commit()

    if role == "staff":
        log_staff_activity(user["id"], "login", f"Staff {user['username']} logged in")

    return user, None


def update_user_password(user_id, new_password):
    """Hash and save a new password and clear must_change_password."""
    db = get_db()
    db.execute(
        """
        UPDATE users
        SET password_hash = ?, must_change_password = 0
        WHERE id = ?
        """,
        (generate_password_hash(new_password), user_id),
    )
    db.commit()
