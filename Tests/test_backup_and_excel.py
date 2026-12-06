"""Backups, restore and the Excel report."""

from datetime import date, time

import pytest
from openpyxl import load_workbook

from attendance import backup
from attendance.excel_export import export_report
from attendance.store import StoreError


def test_backup_and_restore(store, paths, three_students):
    copy = backup.create_backup(store, paths.backups)
    assert backup.validate_backup(copy) == 3
    store.delete_student(three_students[0])
    safety = backup.restore_backup(store, copy, paths.backups)
    assert len(store.list_students()) == 3
    assert backup.validate_backup(safety) == 2  # the replaced data was saved too
    store.add_student("بعد الاستعادة")           # the live database still works


def test_damaged_or_foreign_files_are_refused(store, paths, three_students, tmp_path):
    junk = tmp_path / "junk.db"
    junk.write_bytes(b"this is not a database" * 100)
    empty = tmp_path / "empty.db"
    empty.write_bytes(b"")
    for source in (junk, empty, tmp_path / "missing.db"):
        with pytest.raises(StoreError):
            backup.restore_backup(store, source, paths.backups)
    assert len(store.list_students()) == 3


def test_automatic_backups_rotate_but_manual_ones_stay(store, paths, clock):
    manual = backup.create_backup(store, paths.backups, "manual")
    for _ in range(backup.KEEP_AUTOMATIC + 5):
        clock.advance(days=1)
        assert backup.backup_once_today(store, paths.backups)
        assert backup.backup_once_today(store, paths.backups) is None
    assert len(list(paths.backups.glob("*_startup.db"))) == backup.KEEP_AUTOMATIC
    assert manual.exists()
    assert not list(paths.backups.glob("*.partial"))


def test_excel_report(store, paths, three_students, clock):
    store.update_student(three_students[2], '=HYPERLINK("http://x")', "007", "ب", "", "AA000003")
    session_id = store.start_session("رياضيات")
    clock.advance(minutes=3)
    store.process_scan("AA000001")
    store.process_scan("AA000002")
    store.close_session(session_id)

    book = load_workbook(export_report(store, paths.exports / "r.xlsx"))
    assert book.sheetnames == ["الملخص", "تفاصيل الحضور", "بيانات الطلاب"]
    assert all(sheet.sheet_view.rightToLeft for sheet in book)

    summary = book["الملخص"]
    figures = {summary.cell(r, 1).value: summary.cell(r, 3).value for r in range(4, 10)}
    assert figures["إجمالي الحضور"] == 2
    assert figures["إجمالي الغياب"] == 1
    assert figures["نسبة الالتزام بالحضور"] == pytest.approx(2 / 3)

    details = book["تفاصيل الحضور"]
    rows = {details.cell(r, 3).value: r for r in range(5, 8)}
    present = rows["AA000001"]
    assert details.cell(present, 8).value == "حاضر"
    assert details.cell(present, 5).value.date() == date(2030, 1, 15)
    assert details.cell(present, 7).value == time(8, 3)
    assert details.cell(present, 7).number_format == "hh:mm:ss"
    assert details.cell(rows["AA000003"], 8).value == "غائب"
    assert details.cell(rows["AA000003"], 8).fill.fgColor.rgb != details.cell(present, 8).fill.fgColor.rgb

    # A name that looks like a formula stays plain text.
    hostile = details.cell(rows["AA000003"], 2)
    assert hostile.data_type == "s" and hostile.value.startswith("=")
    assert book["بيانات الطلاب"].max_row == 7


def test_excel_with_nothing_to_report(store, paths):
    with pytest.raises(StoreError):
        export_report(store, paths.exports / "none.xlsx")


def test_excel_totals_row_and_metadata(store, paths, three_students):
    session_id = store.start_session("علوم")
    store.process_scan("AA000001")
    store.close_session(session_id)
    book = load_workbook(export_report(store, paths.exports / "t.xlsx"))
    assert book.properties.title == "تقرير الحضور والانصراف"
    summary = book["الملخص"]
    totals = [row for row in summary.iter_rows(values_only=True) if row[1] == "المجموع"]
    assert totals and totals[0][4:7] == (1, 2, pytest.approx(1 / 3))
    assert summary.freeze_panes and summary.page_setup.orientation == "landscape"


def test_export_over_a_file_open_in_excel_keeps_the_old_report(store, paths, three_students,
                                                                monkeypatch):
    store.start_session()
    store.process_scan("AA000001")
    target = paths.exports / "open.xlsx"
    export_report(store, target)
    before = target.read_bytes()

    def locked(*_):
        raise PermissionError("The process cannot access the file")

    monkeypatch.setattr("attendance.excel_export.os.replace", locked)
    with pytest.raises(StoreError, match="مفتوح في Excel"):
        export_report(store, target)
    assert target.read_bytes() == before
    assert list(paths.exports.iterdir()) == [target]     # no half-written file left behind


def test_demo_reports_are_marked_and_kept_apart(store, tmp_path, three_students):
    from attendance.paths import DataPaths

    demo = DataPaths(tmp_path, demo=True)
    assert demo.exports != DataPaths(tmp_path).exports
    store.start_session()
    book = load_workbook(export_report(store, demo.exports / "d.xlsx", demo=True))
    for sheet in book:
        assert "بيانات تجريبية" in sheet["A2"].value
    assert "تجريبي" in book.properties.title