"""Database, students, cards, sessions, attendance and absence."""

import sqlite3

import pytest

from attendance.store import (
    AttendanceStore, DuplicateCardError, DuplicateStudentNumberError, ScanCode, StoreError,
    clean_lcd_name, normalize_uid,
)


def test_uid_normalisation():
    assert normalize_uid("de ad:be-ef") == "DEADBEEF"
    assert normalize_uid("04112233445566") == "04112233445566"
    for bad in ("", "123", "ZZZZZZZZ", "0011223344", None):
        with pytest.raises(StoreError):
            normalize_uid(bad)


def test_lcd_name_is_safe_for_display_and_protocol():
    assert clean_lcd_name("  Ali,*$  Hassan  ") == "Ali Hassan"
    assert clean_lcd_name("محمد") == ""
    assert len(clean_lcd_name("x" * 40)) == 16


def test_add_edit_search_student(store):
    student_id = store.add_student("  سعيد   محمود ", "A-9", "ثالث", "Saeed", "aa bb cc dd")
    student = store.get_student(student_id)
    assert (student.name, student.card_uid, student.lcd_name) == ("سعيد محمود", "AABBCCDD", "Saeed")
    store.update_student(student_id, "سعيد علي", "A-9", "رابع", "Saeed", student.card_uid)
    assert store.get_student(student_id).class_name == "رابع"
    assert [s.id for s in store.list_students("علي")] == [student_id]
    assert [s.id for s in store.list_students("AA:BB")] == [student_id]
    assert [s.id for s in store.list_students("a-9")] == [student_id]
    assert store.list_students("%") == []


def test_name_is_required(store):
    with pytest.raises(StoreError):
        store.add_student("   ")


def test_duplicate_uid_and_number_rejected(store, three_students):
    first, second, _ = three_students
    with pytest.raises(DuplicateCardError):
        store.add_student("آخر", card_uid="AA000001")
    with pytest.raises(DuplicateCardError):
        store.assign_card(second, "aa000001")
    with pytest.raises(DuplicateStudentNumberError):
        store.add_student("آخر", "T-1")
    # Even bypassing the checks, the database itself refuses.
    with pytest.raises(sqlite3.IntegrityError):
        store.db.execute("UPDATE students SET card_uid = 'AA000001' WHERE id = ?", (second,))
    assert len(store.list_students()) == 3  # the failed additions left nothing behind


def test_unlink_then_reassign(store, three_students):
    first, second, _ = three_students
    store.unassign_card(first)
    store.assign_card(second, "AA000001")
    assert store.student_by_uid("AA000001").id == second
    assert store.student_by_uid("AA000002") is None


def test_attendance_flow_duplicates_and_absence(store, three_students, clock):
    session_id = store.start_session("حصة")
    clock.advance(minutes=1)
    first = store.process_scan("AA000001")
    assert first.code is ScanCode.RECORDED
    clock.advance(minutes=5)
    again = store.process_scan("AA000001")
    assert again.code is ScanCode.DUPLICATE
    assert again.check_in_at == first.check_in_at  # the first time is preserved

    assert store.process_scan("FFFFFFFF").code is ScanCode.UNKNOWN_CARD
    assert store.process_scan("junk").code is ScanCode.INVALID
    assert store.get_session(session_id).pending == 2

    assert store.close_session(session_id) == 2
    session = store.get_session(session_id)
    assert (session.present, session.absent, session.pending) == (1, 2, 0)
    assert store.process_scan("AA000002").code is ScanCode.NO_SESSION
    assert store.get_session(session_id).present == 1


def test_unknown_card_is_never_linked(store, three_students):
    store.start_session()
    store.process_scan("0BADBEEF")
    assert store.student_by_uid("0BADBEEF") is None
    assert len(store.list_students()) == 3


def test_only_one_open_session(store, three_students):
    store.start_session()
    with pytest.raises(StoreError):
        store.start_session()
    with pytest.raises(sqlite3.IntegrityError):
        store.db.execute("INSERT INTO sessions (title, started_at) VALUES ('x', 'y')")


def test_session_needs_students(store):
    with pytest.raises(StoreError):
        store.start_session()


def test_forgotten_session_refuses_cards(store, three_students, clock):
    session_id = store.start_session()
    clock.advance(hours=13)
    assert store.process_scan("AA000001").code is ScanCode.STALE_SESSION
    assert store.get_session(session_id).present == 0


def test_student_added_during_session_joins_it(store, three_students):
    session_id = store.start_session()
    store.add_student("متأخر", card_uid="AA000009")
    assert store.get_session(session_id).total == 4
    assert store.process_scan("AA000009").code is ScanCode.RECORDED


def test_manual_override(store, three_students):
    session_id = store.start_session()
    first = three_students[0]
    store.set_manual_status(session_id, first, True)
    assert store.process_scan("AA000001").code is ScanCode.DUPLICATE
    store.close_session(session_id)
    store.set_manual_status(session_id, first, False)
    assert store.get_session(session_id).absent == 3


def test_delete_student_keeps_history_and_frees_card(store, three_students):
    first, second, _ = three_students
    closed = store.start_session("قديمة")
    store.process_scan("AA000001")
    store.close_session(closed)
    current = store.start_session("حالية")
    store.delete_student(first)
    assert {s.id for s in store.list_students()} == {second, three_students[2]}
    assert store.get_session(closed).present == 1
    assert store.get_session(current).total == 2
    store.assign_card(second, "AA000001")       # card can be reused
    store.add_student("جديد", "T-1")             # and so can the number
    assert any(e.student_id == first and e.card_uid == "AA000001" for e in store.roster(closed))


def test_data_survives_restart(paths, clock):
    first = AttendanceStore(paths.database, clock)
    first.add_student("باق", card_uid="12345678")
    first.start_session("محفوظة")
    first.process_scan("12345678")
    first.close()
    second = AttendanceStore(paths.database, clock)
    assert second.student_by_uid("12345678").name == "باق"
    assert second.open_session().present == 1
    assert second.process_scan("12345678").code is ScanCode.DUPLICATE
    second.close()


def test_failed_transaction_leaves_no_partial_data(store, three_students, monkeypatch):
    store.start_session()

    def broken_log(*_):
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr(store, "log", broken_log)
    with pytest.raises(sqlite3.OperationalError):
        store.process_scan("AA000001")
    assert store.open_session().present == 0


def test_operations_are_logged(store, three_students):
    store.start_session()
    store.process_scan("AA000001")
    actions = [action for _, action, _ in store.recent_log()]
    assert {"student_added", "session_started", "scan"} <= set(actions)


def test_summaries_ignore_pending(store, three_students, clock):
    one = store.start_session("1")
    store.process_scan("AA000001")
    store.close_session(one)
    clock.advance(days=1)
    store.start_session("2")
    by_id = {s.student_id: s for s in store.summaries()}
    assert by_id[three_students[0]].rate == 1.0
    assert by_id[three_students[1]].rate == 0.0
    day_two = store.summaries(date_from="2030-01-16", date_to="2030-01-16")
    assert all(s.rate is None for s in day_two)
