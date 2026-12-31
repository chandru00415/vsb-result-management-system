"""
Result calculation helpers following Anna University norms for
V.S.B. Engineering College, Karur.
"""


def get_subject_grade(marks_obtained, pass_marks=45, is_absent=0):
    """
    Return (grade, is_passed) for a single subject:
    - Absent (is_absent=1) -> ('AB', False)
    - Below pass_marks (45) -> ('U', False)
    - 91-100: O, 81-90: A+, 71-80: A, 61-69/70: B+, 51-60: B, 45-50: C
    """
    if is_absent:
        return "AB", False
    if marks_obtained is None or marks_obtained < pass_marks:
        return "U", False
    if marks_obtained >= 91:
        return "O", True
    if marks_obtained >= 81:
        return "A+", True
    if marks_obtained >= 71:
        return "A", True
    if marks_obtained >= 61:
        return "B+", True
    if marks_obtained >= 51:
        return "B", True
    return "C", True


def calculate_exam_summary(mark_rows):
    """
    Compute total, max_total, percentage, overall_grade, and overall_result
    for a list of mark rows (each having marks_obtained, max_marks, pass_marks, is_absent).
    """
    if not mark_rows:
        return {
            "total_obtained": 0,
            "total_max": 0,
            "percentage": 0.0,
            "overall_grade": "U",
            "overall_result": "U",
            "subjects": [],
        }

    total_obtained = 0
    total_max = 0
    all_passed = True
    enriched = []

    for row in mark_rows:
        is_abs = int(row["is_absent"])
        max_m = int(row["max_marks"])
        pass_m = int(row["pass_marks"])
        marks_val = 0 if (is_abs or row["marks_obtained"] is None) else int(row["marks_obtained"])

        grade, passed = get_subject_grade(row["marks_obtained"], pass_m, is_abs)
        if not passed:
            all_passed = False

        total_obtained += marks_val
        total_max += max_m

        item = dict(row)
        item["display_marks"] = "AB" if is_abs else marks_val
        item["grade"] = grade
        item["subject_result"] = "PASS" if passed else ("AB" if is_abs else "U")
        enriched.append(item)

    percentage = round((total_obtained / total_max) * 100, 2) if total_max > 0 else 0.0
    if not all_passed:
        overall_result = "U"
        overall_grade = "U"
    else:
        overall_result = "PASS"
        overall_grade, _ = get_subject_grade(round(percentage), 45, 0)

    return {
        "total_obtained": total_obtained,
        "total_max": total_max,
        "percentage": percentage,
        "overall_grade": overall_grade,
        "overall_result": overall_result,
        "subjects": enriched,
    }
