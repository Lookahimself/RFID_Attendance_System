"""Shared fixtures. Every test uses a temporary folder: real data is never touched."""

import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

APP_DIR = Path(__file__).resolve().parent.parent / "Desktop_App"
sys.path.insert(0, str(APP_DIR))
sys.path.insert(0, str(APP_DIR / "tools"))

from attendance.paths import DataPaths  # noqa: E402
from attendance.store import AttendanceStore  # noqa: E402


class Clock:
    def __init__(self):
        self.value = datetime(2030, 1, 15, 8, 0, 0)

    def __call__(self):
        return self.value

    def advance(self, **delta):
        self.value += timedelta(**delta)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def paths(tmp_path):
    return DataPaths(root=tmp_path).ensure()


@pytest.fixture
def store(paths, clock):
    result = AttendanceStore(paths.database, clock)
    yield result
    result.close()


@pytest.fixture
def three_students(store):
    return [
        store.add_student("طالب أول", "T-1", "أ", "First", "AA000001"),
        store.add_student("طالب ثان", "T-2", "أ", "Second", "AA000002"),
        store.add_student("طالب ثالث", "T-3", "ب", "", "AA000003"),
    ]


@pytest.fixture(scope="session")
def qapp():
    os.environ.setdefault("RFID_ATTENDANCE_HOME", "")
    from main import create_application

    return create_application(["tests"])
