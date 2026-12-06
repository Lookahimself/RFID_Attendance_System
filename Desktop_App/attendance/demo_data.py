"""Obviously fictional data for demo mode and screenshots."""

from __future__ import annotations

from datetime import datetime, timedelta

from .store import AttendanceStore

DEMO_STUDENTS = [
    ("طالب تجريبي: أحمد", "D-001", "الأول أ", "Demo Ahmed", "DE000001"),
    ("طالبة تجريبية: سارة", "D-002", "الأول أ", "Demo Sara", "DE000002"),
    ("طالب تجريبي: يوسف", "D-003", "الأول أ", "Demo Yousef", "DE000003"),
    ("طالبة تجريبية: مريم", "D-004", "الأول ب", "Demo Mariam", "DE000004"),
    ("طالب تجريبي: خالد", "D-005", "الأول ب", "Demo Khaled", "DE000005"),
    ("طالبة تجريبية: ليلى", "D-006", "الأول ب", "Demo Layla", "DE000006"),
    ("طالب تجريبي: عمر", "D-007", "الثاني أ", "Demo Omar", "DE000007"),
    ("طالبة تجريبية: نور", "D-008", "الثاني أ", "Demo Noor", None),
]
UNKNOWN_DEMO_UID = "DEFFFFFF"


def seed(store: AttendanceStore) -> None:
    """Fill an empty database with students and two finished sessions."""
    if store.list_students():
        return
    for student in DEMO_STUDENTS:
        store.add_student(*student)
    real_clock = store.clock
    try:
        for days_ago, attendees in ((2, DEMO_STUDENTS[:6]), (1, DEMO_STUDENTS[1:7])):
            start = real_clock().replace(hour=8, minute=0, second=0) - timedelta(days=days_ago)
            moment = [start]
            store.clock = lambda: moment[0]
            session_id = store.start_session("حصة تجريبية")
            for index, student in enumerate(attendees, 1):
                moment[0] = start + timedelta(seconds=47 * index)
                store.process_scan(student[4])
            moment[0] = start + timedelta(minutes=45)
            store.close_session(session_id)
    finally:
        store.clock = real_clock
