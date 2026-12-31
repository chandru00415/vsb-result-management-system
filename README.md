# Student Result Management System — V.S.B. Engineering College, Karur

A clean, mobile-friendly **Student Result Management System** built with **Python Flask**, **SQLite**, and **Bootstrap 5** for a third-year college project.

---

## Features & Roles

1. **Admin (Exam Cell Management)**
   - Create individual student accounts (`name`, `register_no`, unique `email`, `dob`, `parent_whatsapp`, `class_id`, temporary password) and staff accounts (`staff_id`, `name`, `email`).
   - Bulk CSV upload for students with row-level validation and a downloadable sample CSV.
   - Assign subjects to staff per class (`(staff, subject, class)`).
   - Reset passwords and unlock locked accounts; soft-deactivate users/subjects (`is_active`) without deleting historical marks or audit logs.

2. **Staff**
   - Log in with **Staff ID** and password.
   - Enter marks only for assigned subjects and classes, with **Absent (`AB`)** support.
   - Upload the revised first page of each answer sheet (**JPG/PNG, max 2 MB**) stored privately outside `static/`.
   - Save drafts or submit marks for Principal approval (submission is blocked without an answer sheet photo unless marked `AB`).

3. **Principal**
   - Review submitted marks and private answer sheet images.
   - Approve (individually or in bulk), reject with a required reason, and publish results.
   - **Private Staff Activity Page** showing staff `login`, `logout`, and `mark_entry` timestamps.
   - View immutable **Mark Audit Logs** and **Parent Notification Logs**.

4. **Student**
   - Log in with **Register No**, **Email**, **Date of Birth**, and **Password**.
   - View only their own **published** results (Anna University grade bands: `O`, `A+`, `A`, `B+`, `B`, `C`, and `U` for `< 45` or `AB`).
   - Download an official **PDF Marksheet** with V.S.B. Engineering College, Karur branding.

5. **Security & Notifications**
   - Werkzeug salted password hashing; minimum 8 characters with letters and numbers.
   - Forced password change on first login and after Admin reset.
   - Account lockout after **5** consecutive failed login attempts; **30-minute** inactivity session timeout.
   - SQLite triggers enforcing `marks <= max_marks`, answer sheet requirement on submission, `username == register_no`, `ON DELETE RESTRICT`, and immutable `mark_audit_logs`.
   - Separate `notifications.py` module with **Demo Mode** logging SMS & WhatsApp messages to `notification_logs`.

---

## Project Structure

```text
vsb_result_system/
├── app.py                  # Flask app factory, auth routes, blueprint registration
├── config.py               # College branding, upload limits, security settings
├── db.py                   # SQLite schema, triggers, and fake sample data seeder
├── auth.py                 # Password policy, lockout, session timeout, RBAC
├── results.py              # Anna University grade & pass/fail calculation
├── notifications.py        # Standalone SMS & WhatsApp module (Demo Mode)
├── pdf_generator.py        # fpdf2 PDF marksheet generator
├── routes/
│   ├── admin.py            # Admin portal routes
│   ├── staff.py            # Staff portal & private answer sheet routes
│   ├── principal.py        # Principal portal & private staff activity routes
│   └── student.py          # Student portal & PDF download routes
├── templates/              # Bootstrap 5 responsive HTML templates
├── static/                 # CSS and college logo
├── private_uploads/        # Private answer sheet photos (not publicly served)
├── tests/                  # Pytest suite (Modules 1–6)
├── requirements.txt
└── README.md
```

---

## Fake Sample Credentials (Demo Data)

> All seeded accounts use **fake** sample data. Staff and Student accounts require changing their temporary password on first login.

| Role | Identifier / Username | Email | DOB | Temporary Password |
| :--- | :--- | :--- | :--- | :--- |
| **Admin** | `admin01` | `admin@vsbec-demo.edu.in` | — | `Admin1234` |
| **Principal** | `principal01` | `principal@vsbec-demo.edu.in` | — | `Principal1234` |
| **Staff** | `STF101` / `STF102` | `kavitha.cse@vsbec-demo.edu.in` | — | `Staff1011` / `Staff1022` |
| **Student** | `922524104001` | `aarav.922524104001@vsbec-demo.edu.in` | `2005-04-12` | `Temp2026` |

---

## Local Setup & Testing

```bash
cd vsb_result_system
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

# Run automated tests
python -m pytest -v tests/

# Run the development server
python app.py
```

Open `http://127.0.0.1:5000` in your browser.

---

## Deploying to PythonAnywhere (Step-by-Step)

1. **Create a PythonAnywhere Account**
   - Sign up for a free Beginner account at `https://www.pythonanywhere.com`.

2. **Upload Your Code**
   - Open the **Files** tab (or **Bash** console) and upload/clone the `vsb_result_system` folder into `/home/<your-username>/vsb_result_system`.

3. **Create a Virtual Environment & Install Dependencies**
   - Open a **Bash** console on PythonAnywhere and run:
     ```bash
     cd ~/vsb_result_system
     python3 -m venv venv
     source venv/bin/activate
     pip install -r requirements.txt
     ```

4. **Create the Web App**
   - Go to the **Web** tab -> **Add a new web app** -> **Manual configuration** -> **Python 3.12** (or 3.10+).

5. **Configure Virtualenv & Static Files**
   - Under **Virtualenv**, enter: `/home/<your-username>/vsb_result_system/venv`
   - Under **Static files**, add:
     - URL: `/static/`
     - Directory: `/home/<your-username>/vsb_result_system/static`

6. **Edit the WSGI Configuration File**
   - Click the **WSGI configuration file** link on the **Web** tab and replace its contents with:
     ```python
     import os
     import sys

     project_home = '/home/<your-username>/vsb_result_system'
     if project_home not in sys.path:
         sys.path.insert(0, project_home)

     os.environ['SECRET_KEY'] = 'replace-with-a-long-random-secret-key'

     from app import create_app
     application = create_app()
     ```

7. **Reload & Visit Your Site**
   - Click **Reload `<your-username>.pythonanywhere.com`** on the **Web** tab and open your live URL.
