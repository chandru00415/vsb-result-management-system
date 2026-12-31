"""
Application configuration for V.S.B. Engineering College, Karur
Student Result Management System.
"""

import os
from datetime import timedelta

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
IS_VERCEL = bool(os.environ.get("VERCEL"))
WRITABLE_DIR = "/tmp" if IS_VERCEL else BASE_DIR


class Config:
    # Secret key for session cookies (override with SECRET_KEY env var in production)
    SECRET_KEY = os.environ.get("SECRET_KEY", "vsb-karur-dev-secret-change-in-prod")

    # PostgreSQL connection URL (set on Vercel via Neon/Supabase/Vercel Postgres)
    _raw_db_url = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL")
    if _raw_db_url and _raw_db_url.startswith("postgres://"):
        _raw_db_url = _raw_db_url.replace("postgres://", "postgresql://", 1)
    DATABASE_URL = _raw_db_url

    # SQLite database path (used locally or on PythonAnywhere when DATABASE_URL is unset)
    DATABASE_PATH = os.environ.get("DATABASE_PATH", os.path.join(WRITABLE_DIR, "vsb_results.db"))

    # Private folder for answer sheet images (never inside static/)
    PRIVATE_UPLOAD_FOLDER = os.path.join(WRITABLE_DIR, "private_uploads")
    ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png"}
    MAX_CONTENT_LENGTH = 2 * 1024 * 1024  # 2 MB upload limit

    # College branding
    COLLEGE_NAME = "V.S.B. Engineering College, Karur"
    COLLEGE_SUBTITLE = "An Autonomous Institution | NH-67 Covai Road, Karur - 639 111"
    COLLEGE_LOGO_PATH = "images/vsb_logo.png"

    # Academic constants
    DEPARTMENTS = [
        "CSE", "IT", "ECE", "AI&ML", "AI&DS", "CCE",
        "Civil", "Chemical", "Mechanical", "Biotech", "Biomedical",
    ]
    EXAM_TYPES = ["Semester", "Internal 1", "Internal 2", "Arrear"]
    DEFAULT_MAX_MARKS = 100
    DEFAULT_PASS_MARKS = 45

    # Security settings
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=30)
    MAX_FAILED_ATTEMPTS = 5

    # Notification settings (Demo Mode logs SMS/WhatsApp messages without external API calls)
    NOTIFICATION_DEMO_MODE = True
