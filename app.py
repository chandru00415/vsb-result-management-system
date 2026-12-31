"""
Flask application entry point for V.S.B. Engineering College, Karur
Student Result Management System.
"""

import hashlib
import os
import random
from datetime import datetime, timezone
from flask import Flask, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash
from config import Config
from db import close_db, get_db, init_db, seed_sample_data
from results import calculate_exam_summary
from auth import (
    authenticate_user,
    check_session_timeout,
    log_staff_activity,
    login_required,
    role_required,
    update_user_password,
    validate_password_strength,
)


def create_app(test_config=None):
    """Create and configure the Flask application."""
    app = Flask(__name__)
    app.config.from_object(Config)

    if test_config:
        app.config.update(test_config)

    # Ensure private upload directory exists
    os.makedirs(app.config["PRIVATE_UPLOAD_FOLDER"], exist_ok=True)

    # Register per-request DB teardown and session timeout / forced password check
    app.teardown_appcontext(close_db)
    app.before_request(check_session_timeout)

    # Initialize schema and seed fake sample data on first run
    db_target = app.config.get("DATABASE_URL") or app.config["DATABASE_PATH"]
    init_db(db_target)
    seed_sample_data(db_target)

    @app.route("/")
    def index():
        return render_template("index.html")

    @app.route("/demo")
    def demo():
        """
        Public, password-free demo result viewer.
        Generates deterministic sample marks from any entered ID without DB writes,
        PDF downloads, or SMS/WhatsApp notifications.
        """
        demo_id = request.args.get("id", "").strip()
        summary = None

        if demo_id:
            seed_hex = hashlib.sha256(demo_id.upper().encode("utf-8")).hexdigest()
            rng = random.Random(int(seed_hex[:16], 16))
            demo_subjects = [
                ("CS3501", "Database Management Systems"),
                ("CS3502", "Operating Systems"),
                ("CS3503", "Computer Networks"),
                ("CS3504", "Software Engineering"),
                ("CS3505", "Web Technologies"),
            ]
            mark_rows = [
                {
                    "code": code,
                    "subject_name": name,
                    "max_marks": 100,
                    "pass_marks": 45,
                    "is_absent": 0,
                    "marks_obtained": rng.randint(28, 98),
                }
                for code, name in demo_subjects
            ]
            summary = calculate_exam_summary(mark_rows)

        return render_template("demo.html", demo_id=demo_id, summary=summary)

    @app.route("/login", methods=["GET", "POST"])
    def login():
        role = request.values.get("role", "student").lower()
        if role not in ("student", "staff", "principal", "admin"):
            role = "student"

        if request.method == "POST":
            identifier = request.form.get("identifier", "").strip()
            password = request.form.get("password", "")
            email = request.form.get("email", "").strip()
            dob = request.form.get("dob", "").strip()

            user, error = authenticate_user(role, identifier, password, email=email, dob=dob)
            if error:
                flash(error, "danger")
                return render_template("login.html", role=role), 401

            session.clear()
            session.permanent = True
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["role"] = user["role"]
            session["name"] = user["name"]
            session["must_change_password"] = bool(user["must_change_password"])
            session["last_activity"] = datetime.now(timezone.utc).timestamp()

            if user["must_change_password"]:
                flash("Please set a new password before continuing.", "info")
                return redirect(url_for("change_password"))

            flash(f"Welcome back, {user['name']}!", "success")
            return redirect(url_for("dashboard"))

        return render_template("login.html", role=role)

    @app.route("/logout")
    def logout():
        role = session.get("role")
        user_id = session.get("user_id")
        if role == "staff" and user_id:
            log_staff_activity(user_id, "logout", f"Staff {session.get('username')} logged out")
        session.clear()
        flash("You have been logged out.", "info")
        return redirect(url_for("index"))

    @app.route("/change-password", methods=["GET", "POST"])
    @login_required
    def change_password():
        if request.method == "POST":
            current_pwd = request.form.get("current_password", "")
            new_pwd = request.form.get("new_password", "")
            confirm_pwd = request.form.get("confirm_password", "")

            db = get_db()
            user = db.execute("SELECT * FROM users WHERE id = ?", (session["user_id"],)).fetchone()

            if not check_password_hash(user["password_hash"], current_pwd):
                flash("Current password is incorrect.", "danger")
                return render_template("change_password.html"), 400

            if new_pwd != confirm_pwd:
                flash("New password and confirmation do not match.", "danger")
                return render_template("change_password.html"), 400

            if new_pwd == current_pwd:
                flash("New password must be different from your current password.", "danger")
                return render_template("change_password.html"), 400

            is_valid, err_msg = validate_password_strength(new_pwd)
            if not is_valid:
                flash(err_msg, "danger")
                return render_template("change_password.html"), 400

            update_user_password(user["id"], new_pwd)
            session["must_change_password"] = False
            flash("Password updated successfully.", "success")
            return redirect(url_for("dashboard"))

        return render_template("change_password.html")

    # Register blueprints
    from routes.admin import admin_bp
    from routes.staff import staff_bp
    from routes.principal import principal_bp
    from routes.student import student_bp
    app.register_blueprint(admin_bp)
    app.register_blueprint(staff_bp)
    app.register_blueprint(principal_bp)
    app.register_blueprint(student_bp)

    @app.errorhandler(413)
    def file_too_large(e):
        flash("Uploaded file exceeds the 2 MB limit.", "danger")
        return redirect(request.referrer or url_for("dashboard"))

    @app.route("/dashboard")
    @login_required
    def dashboard():
        role = session.get("role")
        if role == "admin":
            return redirect(url_for("admin.dashboard"))
        if role == "staff":
            return redirect(url_for("staff.dashboard"))
        if role == "principal":
            return redirect(url_for("principal.dashboard"))
        return redirect(url_for("student.dashboard"))

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
