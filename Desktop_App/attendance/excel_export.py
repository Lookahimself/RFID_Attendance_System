"""Formatted, print-ready Arabic Excel reports."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from .store import TIME_FORMAT, AttendanceStore, StoreError

STATUS_LABELS = {"present": "حاضر", "absent": "غائب", "pending": "لم يسجل بعد"}
STATUS_STYLES = {
    "present": ("DCFCE7", "166534"),
    "absent": ("FEE2E2", "991B1B"),
    "pending": ("FEF3C7", "92400E"),
}
SOURCE_LABELS = {"card": "بطاقة", "manual": "يدوي", None: ""}
DEMO_NOTE = "بيانات تجريبية وهمية — ليست سجلات حقيقية"

FONT_NAME = "Segoe UI"
HEADER_FILL = PatternFill("solid", fgColor="0F766E")
BAND_FILL = PatternFill("solid", fgColor="F8FAFC")
LABEL_FILL = PatternFill("solid", fgColor="E2E8F0")
THIN = Side(style="thin", color="CBD5E1")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
RIGHT = Alignment(horizontal="right", vertical="center", wrap_text=True, readingOrder=2)


def _write(sheet: Worksheet, row: int, column: int, value, number_format: str | None = None):
    cell = sheet.cell(row=row, column=column, value=value)
    # Text typed by a user must never be interpreted as an Excel formula.
    if isinstance(value, str):
        cell.data_type = "s"
    cell.font = Font(name=FONT_NAME, size=11)
    cell.border = BORDER
    cell.alignment = CENTER
    if number_format:
        cell.number_format = number_format
    return cell


def _title(sheet: Worksheet, title: str, subtitle: str, columns: int, demo: bool) -> None:
    if demo:
        subtitle = f"{DEMO_NOTE}  •  {subtitle}"
    lines = ((title, 16, "0F172A", True), (subtitle, 10, "B45309" if demo else "64748B", demo))
    for row, (text, size, color, bold) in enumerate(lines, 1):
        sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=columns)
        cell = sheet.cell(row=row, column=1, value=text)
        cell.data_type = "s"
        cell.font = Font(name=FONT_NAME, size=size, bold=bold, color=color)
        cell.alignment = CENTER
    sheet.row_dimensions[1].height = 30
    sheet.row_dimensions[2].height = 18


def _table(sheet: Worksheet, header_row: int, headers: list[str], widths: list[int], rows: list):
    """rows: list of rows, each a list of (value, number_format) tuples."""
    for column, (text, width) in enumerate(zip(headers, widths), 1):
        cell = _write(sheet, header_row, column, text)
        cell.font = Font(name=FONT_NAME, size=11, bold=True, color="FFFFFF")
        cell.fill = HEADER_FILL
        sheet.column_dimensions[get_column_letter(column)].width = width
    sheet.row_dimensions[header_row].height = 26
    for offset, values in enumerate(rows, 1):
        for column, (value, number_format) in enumerate(values, 1):
            cell = _write(sheet, header_row + offset, column, value, number_format)
            if offset % 2 == 0:
                cell.fill = BAND_FILL
        sheet.row_dimensions[header_row + offset].height = 20


def _page_setup(sheet: Worksheet, header_row: int, columns: int) -> None:
    sheet.sheet_view.rightToLeft = True
    sheet.sheet_view.showGridLines = False
    sheet.freeze_panes = sheet.cell(row=header_row + 1, column=1)
    sheet.print_title_rows = f"{header_row}:{header_row}"
    sheet.print_area = f"A1:{get_column_letter(columns)}{sheet.max_row}"
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.print_options.horizontalCentered = True
    sheet.page_margins.left = sheet.page_margins.right = 0.4
    sheet.oddFooter.center.text = "&P / &N"


def _when(text: str | None) -> datetime | None:
    return datetime.strptime(text, TIME_FORMAT) if text else None


def _rate(present: int, absent: int) -> float | None:
    return present / (present + absent) if present + absent else None


def _save(book: Workbook, target: Path) -> None:
    """Write beside the target and swap, so a failure never leaves half a report behind."""
    partial = target.with_name(target.name + ".partial")
    try:
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            book.save(partial)
        except PermissionError as error:
            raise StoreError(
                f"لا يمكن الكتابة في المجلد:\n{target.parent}\nاختر مجلداً آخر."
            ) from error
        try:
            os.replace(partial, target)
        except PermissionError as error:
            raise StoreError(
                "الملف مفتوح في Excel، فلم يُستبدل. أغلقه في Excel ثم صدّر مرة أخرى."
            ) from error
    finally:
        partial.unlink(missing_ok=True)


def export_report(
    store: AttendanceStore,
    target: Path,
    session_id: int | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    demo: bool = False,
) -> Path:
    entries = store.roster(session_id, date_from, date_to)
    if not entries:
        raise StoreError("لا توجد بيانات حضور ضمن الاختيار المحدد.")
    summaries = store.summaries(session_id, date_from, date_to)

    present = sum(e.status == "present" for e in entries)
    absent = sum(e.status == "absent" for e in entries)
    pending = sum(e.status == "pending" for e in entries)
    sessions = {e.session_id: e for e in entries}
    first = min(e.session_started_at for e in entries)[:10]
    last = max(e.session_started_at for e in entries)[:10]
    period = first if first == last else f"{first} إلى {last}"
    scope = sessions[session_id].session_title if session_id is not None else "جميع الجلسات المحددة"
    subtitle = f"{scope}  •  {period}  •  أُنشئ في {store.now()[:16]}"

    book = Workbook()
    book.properties.title = "تقرير الحضور والانصراف" + (" (تجريبي)" if demo else "")
    book.properties.creator = "RFID Smart Attendance"

    # ---- summary --------------------------------------------------------
    sheet = book.active
    sheet.title = "الملخص"
    _title(sheet, "تقرير الحضور والانصراف — الملخص", subtitle, 7, demo)
    overall_rate = _rate(present, absent)
    figures = [
        ("عدد الجلسات", len(sessions), "0"),
        ("عدد الطلاب", len(summaries), "0"),
        ("إجمالي الحضور", present, "0"),
        ("إجمالي الغياب", absent, "0"),
        ("لم يسجل بعد (جلسة مفتوحة)", pending, "0"),
        ("نسبة الالتزام بالحضور", overall_rate, "0.0%"),
    ]
    for row, (label, value, number_format) in enumerate(figures, 4):
        sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=2)
        label_cell = _write(sheet, row, 1, label)
        label_cell.font = Font(name=FONT_NAME, bold=True)
        label_cell.fill = LABEL_FILL
        _write(sheet, row, 2, None)
        _write(sheet, row, 3, "—" if value is None else value, number_format)
        sheet.row_dimensions[row].height = 22

    header_row = 4 + len(figures) + 1
    rows = [
        [
            (index, "0"), (s.name, None), (s.student_no or "", None), (s.class_name, None),
            (s.present, "0"), (s.absent, "0"), ("—" if s.rate is None else s.rate, "0.0%"),
        ]
        for index, s in enumerate(summaries, 1)
    ]
    rows.append([
        ("", None), ("المجموع", None), ("", None), ("", None), (present, "0"), (absent, "0"),
        ("—" if overall_rate is None else overall_rate, "0.0%"),
    ])
    _table(
        sheet, header_row,
        ["م", "اسم الطالب", "رقم الطالب", "الصف", "الحضور", "الغياب", "نسبة الالتزام"],
        [7, 34, 18, 16, 11, 11, 16], rows,
    )
    for column in range(1, 8):
        cell = sheet.cell(row=header_row + len(rows), column=column)
        cell.font = Font(name=FONT_NAME, bold=True)
        cell.fill = LABEL_FILL
    _page_setup(sheet, header_row, 7)

    # ---- details --------------------------------------------------------
    sheet = book.create_sheet("تفاصيل الحضور")
    _title(sheet, "تقرير الحضور والانصراف — التفاصيل", subtitle, 9, demo)
    rows = []
    for index, e in enumerate(entries, 1):
        checked = _when(e.check_in_at)
        rows.append([
            (index, "0"), (e.name, None), (e.card_uid or "", "@"), (e.session_title, None),
            (_when(e.session_started_at).date(), "yyyy-mm-dd"),
            (_when(e.session_started_at).time(), "hh:mm"),
            (checked.time() if checked else "—", "hh:mm:ss"),
            (STATUS_LABELS[e.status], None), (SOURCE_LABELS[e.source], None),
        ])
    _table(
        sheet, 4,
        ["م", "اسم الطالب", "UID البطاقة", "الجلسة", "تاريخ الجلسة", "بداية الجلسة",
         "وقت الحضور", "الحالة", "طريقة التسجيل"],
        [7, 32, 20, 26, 15, 13, 14, 15, 14], rows,
    )
    for offset, e in enumerate(entries, 1):
        fill, color = STATUS_STYLES[e.status]
        cell = sheet.cell(row=4 + offset, column=8)
        cell.fill = PatternFill("solid", fgColor=fill)
        cell.font = Font(name=FONT_NAME, bold=True, color=color)
    sheet.auto_filter.ref = f"A4:I{4 + len(entries)}"
    _page_setup(sheet, 4, 9)

    # ---- students -------------------------------------------------------
    sheet = book.create_sheet("بيانات الطلاب")
    students = store.list_students()
    _title(sheet, "بيانات الطلاب المسجلين", f"أُنشئ في {store.now()[:16]}", 7, demo)
    rows = [
        [
            (index, "0"), (s.name, None), (s.student_no or "", "@"), (s.class_name, None),
            (s.card_uid or "غير مربوطة", "@"), (s.lcd_name, None),
            (_when(s.created_at).date(), "yyyy-mm-dd"),
        ]
        for index, s in enumerate(students, 1)
    ]
    _table(
        sheet, 4,
        ["م", "اسم الطالب", "رقم الطالب", "الصف", "UID البطاقة", "اسم الشاشة", "تاريخ الإضافة"],
        [7, 34, 18, 16, 22, 20, 16], rows,
    )
    _page_setup(sheet, 4, 7)

    _save(book, target)
    store.log("excel_export", target.name)
    return target
