"""
PDF Marksheet generator using fpdf2 for V.S.B. Engineering College, Karur.
"""

import os
from datetime import datetime
from fpdf import FPDF


def generate_marksheet_pdf(college_name, college_subtitle, logo_abs_path, student, exam, summary):
    """
    Generate an official-looking PDF marksheet and return it as bytes.
    """
    pdf = FPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)

    # Header with optional college logo
    if logo_abs_path and os.path.exists(logo_abs_path):
        pdf.image(logo_abs_path, x=12, y=10, w=22)

    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(0, 8, college_name, new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 5, college_subtitle, new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.ln(3)

    pdf.set_draw_color(15, 41, 74)
    pdf.set_line_width(0.6)
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(5)

    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 7, f"STATEMENT OF MARKS - {exam['name'].upper()}", new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, f"Semester {exam['semester']} | Academic Year: {exam['academic_year']}", new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.ln(5)

    # Student details box
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(38, 7, "Student Name:", border=0)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(65, 7, student["name"], border=0)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(35, 7, "Register No:", border=0)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 7, student["register_no"], border=0, new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(38, 7, "Department:", border=0)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(65, 7, f"{student['department']} (Year {student['year']} - {student['section']})", border=0)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(35, 7, "Date of Birth:", border=0)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 7, student["dob"], border=0, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(5)

    # Marks table header
    pdf.set_fill_color(15, 41, 74)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 9)
    col_widths = [24, 76, 20, 20, 20, 15, 15]
    headers = ["Code", "Subject Name", "Max", "Pass", "Marks", "Grade", "Result"]
    for w, h in zip(col_widths, headers):
        pdf.cell(w, 8, h, border=1, align="C", fill=True)
    pdf.ln()

    # Marks table rows
    pdf.set_text_color(0, 0, 0)
    pdf.set_font("Helvetica", "", 9)
    for sub in summary["subjects"]:
        pdf.cell(col_widths[0], 7, str(sub["code"]), border=1, align="C")
        pdf.cell(col_widths[1], 7, str(sub["subject_name"])[:42], border=1, align="L")
        pdf.cell(col_widths[2], 7, str(sub["max_marks"]), border=1, align="C")
        pdf.cell(col_widths[3], 7, str(sub["pass_marks"]), border=1, align="C")
        pdf.cell(col_widths[4], 7, str(sub["display_marks"]), border=1, align="C")
        pdf.cell(col_widths[5], 7, str(sub["grade"]), border=1, align="C")
        pdf.cell(col_widths[6], 7, str(sub["subject_result"]), border=1, align="C")
        pdf.ln()

    pdf.ln(5)

    # Summary row
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_fill_color(240, 244, 248)
    pdf.cell(50, 8, f"Total: {summary['total_obtained']} / {summary['total_max']}", border=1, align="C", fill=True)
    pdf.cell(50, 8, f"Percentage: {summary['percentage']}%", border=1, align="C", fill=True)
    pdf.cell(45, 8, f"Grade: {summary['overall_grade']}", border=1, align="C", fill=True)
    pdf.cell(45, 8, f"Result: {summary['overall_result']}", border=1, align="C", fill=True)
    pdf.ln(18)

    # Footer / Signature
    pdf.set_font("Helvetica", "", 9)
    today_str = datetime.now().strftime("%d-%m-%Y")
    pdf.cell(95, 6, f"Generated on: {today_str}", align="L")
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(95, 6, "Principal", align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 8)
    pdf.cell(0, 5, college_name, align="R")

    return bytes(pdf.output())
