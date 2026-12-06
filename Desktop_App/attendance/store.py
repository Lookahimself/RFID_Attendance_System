"""SQLite storage and all attendance business rules.

Nothing in this module depends on Qt or on the serial port, so every rule can be
tested directly.
"""

from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Callable, Iterator

SCHEMA_VERSION = 1
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
# A session left open longer than this no longer accepts cards, so that a scan
# is never silently recorded into a forgotten, older session.
STALE_SESSION_AFTER = timedelta(hours=12)

SCHEMA = """
CREATE TABLE IF NOT EXISTS students (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL CHECK (length(trim(name)) > 0),
    student_no  TEXT,
    class_name  TEXT NOT NULL DEFAULT '',
    lcd_name    TEXT NOT NULL DEFAULT '',
    card_uid    TEXT,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    deleted_at  TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_students_uid ON students(card_uid)
    WHERE card_uid IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS ux_students_no ON students(student_no)
    WHERE student_no IS NOT NULL AND deleted_at IS NULL;

CREATE TABLE IF NOT EXISTS sessions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    started_at  TEXT NOT NULL,
    ended_at    TEXT
);
-- At most one session can be open at any time.
CREATE UNIQUE INDEX IF NOT EXISTS ux_sessions_open ON sessions((1)) WHERE ended_at IS NULL;

CREATE TABLE IF NOT EXISTS attendance (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    student_id  INTEGER NOT NULL REFERENCES students(id),
    status      TEXT NOT NULL CHECK (status IN ('pending', 'present', 'absent')),
    check_in_at TEXT,
    card_uid    TEXT,
    source      TEXT CHECK (source IN ('card', 'manual')),
    UNIQUE (session_id, student_id)
);

CREATE TABLE IF NOT EXISTS audit_log (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    at      TEXT NOT NULL,
    action  TEXT NOT NULL,
    details TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

REQUIRED_TABLES = {"students", "sessions", "attendance", "audit_log", "settings"}


class StoreError(Exception):
    """A rule violation; the message is Arabic and safe to show to the user."""


class DuplicateCardError(StoreError):
    pass


class DuplicateStudentNumberError(StoreError):
    pass


class ScanCode(str, Enum):
    RECORDED = "OK"
    DUPLICATE = "DUP"
    UNKNOWN_CARD = "UNKNOWN"
    NO_SESSION = "NOSESSION"
    STALE_SESSION = "STALE"
    INVALID = "ERR"


@dataclass(frozen=True)
class Student:
    id: int
    name: str
    student_no: str | None
    class_name: str
    lcd_name: str
    card_uid: str | None
    created_at: str
    deleted_at: str | None


@dataclass(frozen=True)
class Session:
    id: int
    title: str
    started_at: str
    ended_at: str | None
    present: int = 0
    absent: int = 0
    pending: int = 0

    @property
    def is_open(self) -> bool:
        return self.ended_at is None

    @property
    def total(self) -> int:
        return self.present + self.absent + self.pending

    @property
    def rate(self) -> float:
        return self.present / self.total if self.total else 0.0


@dataclass(frozen=True)
class RosterEntry:
    session_id: int
    session_title: str
    session_started_at: str
    student_id: int
    name: str
    student_no: str | None
    class_name: str
    card_uid: str | None
    status: str
    check_in_at: str | None
    source: str | None


@dataclass(frozen=True)
class StudentSummary:
    student_id: int
    name: str
    student_no: str | None
    class_name: str
    card_uid: str | None
    present: int
    absent: int

    @property
    def rate(self) -> float | None:
        counted = self.present + self.absent
        return self.present / counted if counted else None


@dataclass(frozen=True)
class ScanResult:
    code: ScanCode
    uid: str
    at: str
    student: Student | None = None
    session: Session | None = None
    check_in_at: str | None = None


def normalize_uid(raw: str) -> str:
    """Return the UID as upper-case hex, or raise StoreError.

    ISO 14443A cards have 4, 7 or 10 byte identifiers.
    """
    cleaned = re.sub(r"[\s:\-]", "", raw or "").upper()
    if len(cleaned) not in (8, 14, 20) or not re.fullmatch(r"[0-9A-F]+", cleaned):
        raise StoreError("رقم البطاقة (UID) غير صالح.")
    return cleaned


def clean_lcd_name(raw: str) -> str:
    """Keep only what the 16x2 character LCD and the serial protocol can carry."""
    allowed = "".join(c for c in (raw or "") if 32 <= ord(c) < 127 and c not in ",*$\\~")
    return " ".join(allowed.split())[:16]


def open_database(path: Path | str) -> sqlite3.Connection:
    connection = sqlite3.connect(str(path), timeout=5, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    # FULL: a committed attendance record survives a power cut.
    connection.execute("PRAGMA synchronous = FULL")
    return connection


class AttendanceStore:
    def __init__(self, path: Path | str, clock: Callable[[], datetime] = datetime.now):
        self.path = Path(path)
        self.clock = clock
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = open_database(self.path)
        self.migrate()

    def migrate(self) -> None:
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise StoreError("قاعدة البيانات أنشأها إصدار أحدث من البرنامج.")
        self.db.executescript(SCHEMA)
        self.db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def close(self) -> None:
        self.db.close()

    def now(self) -> str:
        return self.clock().strftime(TIME_FORMAT)

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield self.db
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    # ------------------------------------------------------------------ log
    def log(self, action: str, details: str = "") -> None:
        self.db.execute(
            "INSERT INTO audit_log (at, action, details) VALUES (?, ?, ?)",
            (self.now(), action, details),
        )

    def recent_log(self, limit: int = 200) -> list[tuple[str, str, str]]:
        rows = self.db.execute(
            "SELECT at, action, details FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)
        )
        return [(r["at"], r["action"], r["details"]) for r in rows]

    # ------------------------------------------------------------- settings
    def get_setting(self, key: str, default: str = "") -> str:
        row = self.db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        self.db.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    # ------------------------------------------------------------- students
    @staticmethod
    def _student(row: sqlite3.Row | None) -> Student | None:
        if row is None:
            return None
        return Student(**{k: row[k] for k in Student.__dataclass_fields__})

    def get_student(self, student_id: int) -> Student | None:
        return self._student(
            self.db.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
        )

    def student_by_uid(self, uid: str) -> Student | None:
        return self._student(
            self.db.execute(
                "SELECT * FROM students WHERE card_uid = ? AND deleted_at IS NULL", (uid,)
            ).fetchone()
        )

    def list_students(self, search: str = "") -> list[Student]:
        sql = "SELECT * FROM students WHERE deleted_at IS NULL"
        params: list[str] = []
        term = search.strip()
        if term:
            escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            uid_term = re.sub(r"[\s:\-]", "", escaped)
            sql += (
                " AND (name LIKE ? ESCAPE '\\' OR IFNULL(student_no,'') LIKE ? ESCAPE '\\'"
                " OR IFNULL(card_uid,'') LIKE ? ESCAPE '\\')"
            )
            params = [f"%{escaped}%", f"%{escaped}%", f"%{uid_term or escaped}%"]
        sql += " ORDER BY name COLLATE NOCASE, id"
        return [self._student(r) for r in self.db.execute(sql, params)]

    def _check_unique(self, student_no: str | None, uid: str | None, own_id: int | None) -> None:
        if student_no:
            row = self.db.execute(
                "SELECT name FROM students WHERE student_no = ? AND deleted_at IS NULL "
                "AND id IS NOT ?",
                (student_no, own_id),
            ).fetchone()
            if row:
                raise DuplicateStudentNumberError(f"رقم الطالب مستخدم من قبل: {row['name']}")
        if uid:
            row = self.db.execute(
                "SELECT name FROM students WHERE card_uid = ? AND id IS NOT ?", (uid, own_id)
            ).fetchone()
            if row:
                raise DuplicateCardError(f"هذه البطاقة مربوطة بالفعل بالطالب: {row['name']}")

    @staticmethod
    def _clean_fields(name: str, student_no: str | None, class_name: str, lcd_name: str):
        name = " ".join((name or "").split())
        if not name:
            raise StoreError("اسم الطالب مطلوب.")
        student_no = (student_no or "").strip() or None
        return name, student_no, (class_name or "").strip(), clean_lcd_name(lcd_name)

    def add_student(
        self,
        name: str,
        student_no: str | None = None,
        class_name: str = "",
        lcd_name: str = "",
        card_uid: str | None = None,
    ) -> int:
        name, student_no, class_name, lcd_name = self._clean_fields(
            name, student_no, class_name, lcd_name
        )
        uid = normalize_uid(card_uid) if card_uid else None
        with self.transaction():
            self._check_unique(student_no, uid, None)
            now = self.now()
            student_id = self.db.execute(
                "INSERT INTO students (name, student_no, class_name, lcd_name, card_uid, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (name, student_no, class_name, lcd_name, uid, now, now),
            ).lastrowid
            # A student added while a session is running joins that session.
            self.db.execute(
                "INSERT INTO attendance (session_id, student_id, status) "
                "SELECT id, ?, 'pending' FROM sessions WHERE ended_at IS NULL",
                (student_id,),
            )
            self.log("student_added", f"{name} (#{student_id}) uid={uid or '-'}")
        return student_id

    def update_student(
        self,
        student_id: int,
        name: str,
        student_no: str | None = None,
        class_name: str = "",
        lcd_name: str = "",
        card_uid: str | None = None,
    ) -> None:
        """Replace all editable fields; card_uid=None unlinks the card."""
        name, student_no, class_name, lcd_name = self._clean_fields(
            name, student_no, class_name, lcd_name
        )
        uid = normalize_uid(card_uid) if card_uid else None
        with self.transaction():
            current = self.get_student(student_id)
            if current is None or current.deleted_at:
                raise StoreError("الطالب غير موجود.")
            self._check_unique(student_no, uid, student_id)
            self.db.execute(
                "UPDATE students SET name = ?, student_no = ?, class_name = ?, lcd_name = ?, "
                "card_uid = ?, updated_at = ? WHERE id = ?",
                (name, student_no, class_name, lcd_name, uid, self.now(), student_id),
            )
            self.log("student_updated", f"{name} (#{student_id})")
            if current.card_uid != uid:
                self.log("card_changed", f"#{student_id}: {current.card_uid or '-'} -> {uid or '-'}")

    def assign_card(self, student_id: int, card_uid: str) -> None:
        uid = normalize_uid(card_uid)
        with self.transaction():
            student = self.get_student(student_id)
            if student is None or student.deleted_at:
                raise StoreError("الطالب غير موجود.")
            self._check_unique(None, uid, student_id)
            self.db.execute(
                "UPDATE students SET card_uid = ?, updated_at = ? WHERE id = ?",
                (uid, self.now(), student_id),
            )
            self.log("card_assigned", f"{student.name} (#{student_id}) uid={uid}")

    def unassign_card(self, student_id: int) -> None:
        with self.transaction():
            student = self.get_student(student_id)
            if student is None:
                raise StoreError("الطالب غير موجود.")
            self.db.execute(
                "UPDATE students SET card_uid = NULL, updated_at = ? WHERE id = ?",
                (self.now(), student_id),
            )
            self.log("card_unassigned", f"{student.name} (#{student_id}) uid={student.card_uid}")

    def delete_student(self, student_id: int) -> None:
        """Hide the student and free the card; past attendance stays in reports."""
        with self.transaction():
            student = self.get_student(student_id)
            if student is None or student.deleted_at:
                raise StoreError("الطالب غير موجود.")
            now = self.now()
            self.db.execute(
                "UPDATE students SET deleted_at = ?, card_uid = NULL, updated_at = ? WHERE id = ?",
                (now, now, student_id),
            )
            self.db.execute(
                "DELETE FROM attendance WHERE student_id = ? AND status = 'pending'", (student_id,)
            )
            self.log("student_deleted", f"{student.name} (#{student_id}) uid={student.card_uid}")

    # ------------------------------------------------------------- sessions
    _SESSION_SQL = """
        SELECT s.id, s.title, s.started_at, s.ended_at,
               COALESCE(SUM(a.status = 'present'), 0) AS present,
               COALESCE(SUM(a.status = 'absent'), 0)  AS absent,
               COALESCE(SUM(a.status = 'pending'), 0) AS pending
        FROM sessions s LEFT JOIN attendance a ON a.session_id = s.id
    """

    def _sessions(self, where: str = "", params: tuple = ()) -> list[Session]:
        sql = f"{self._SESSION_SQL} {where} GROUP BY s.id ORDER BY s.started_at DESC, s.id DESC"
        return [Session(**dict(r)) for r in self.db.execute(sql, params)]

    def list_sessions(self) -> list[Session]:
        return self._sessions()

    def get_session(self, session_id: int) -> Session | None:
        found = self._sessions("WHERE s.id = ?", (session_id,))
        return found[0] if found else None

    def open_session(self) -> Session | None:
        found = self._sessions("WHERE s.ended_at IS NULL")
        return found[0] if found else None

    def is_stale(self, session: Session) -> bool:
        started = datetime.strptime(session.started_at, TIME_FORMAT)
        return session.is_open and self.clock() - started > STALE_SESSION_AFTER

    def start_session(self, title: str = "") -> int:
        with self.transaction():
            if self.db.execute("SELECT 1 FROM sessions WHERE ended_at IS NULL").fetchone():
                raise StoreError("توجد جلسة مفتوحة بالفعل. أغلقها أولاً.")
            if not self.db.execute("SELECT 1 FROM students WHERE deleted_at IS NULL").fetchone():
                raise StoreError("أضف طالباً واحداً على الأقل قبل بدء الجلسة.")
            now = self.now()
            title = " ".join((title or "").split()) or f"جلسة {now[:10]}"
            session_id = self.db.execute(
                "INSERT INTO sessions (title, started_at) VALUES (?, ?)", (title, now)
            ).lastrowid
            self.db.execute(
                "INSERT INTO attendance (session_id, student_id, status) "
                "SELECT ?, id, 'pending' FROM students WHERE deleted_at IS NULL",
                (session_id,),
            )
            self.log("session_started", f"{title} (#{session_id})")
        return session_id

    def close_session(self, session_id: int) -> int:
        """Close the session and mark everyone who did not check in as absent."""
        with self.transaction():
            session = self.get_session(session_id)
            if session is None or not session.is_open:
                raise StoreError("الجلسة غير مفتوحة.")
            absent = self.db.execute(
                "UPDATE attendance SET status = 'absent' WHERE session_id = ? AND status = 'pending'",
                (session_id,),
            ).rowcount
            self.db.execute(
                "UPDATE sessions SET ended_at = ? WHERE id = ?", (self.now(), session_id)
            )
            self.log("session_closed", f"{session.title} (#{session_id}) absent={absent}")
        return absent

    def delete_session(self, session_id: int) -> None:
        with self.transaction():
            session = self.get_session(session_id)
            if session is None:
                raise StoreError("الجلسة غير موجودة.")
            self.db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            self.log("session_deleted", f"{session.title} (#{session_id})")

    def set_manual_status(self, session_id: int, student_id: int, present: bool) -> None:
        """Administrator override, e.g. for a forgotten card."""
        with self.transaction():
            session = self.get_session(session_id)
            if session is None:
                raise StoreError("الجلسة غير موجودة.")
            row = self.db.execute(
                "SELECT status FROM attendance WHERE session_id = ? AND student_id = ?",
                (session_id, student_id),
            ).fetchone()
            if row is None:
                raise StoreError("الطالب ليس ضمن قائمة هذه الجلسة.")
            if present:
                if row["status"] == "present":
                    return
                self.db.execute(
                    "UPDATE attendance SET status = 'present', check_in_at = ?, card_uid = NULL, "
                    "source = 'manual' WHERE session_id = ? AND student_id = ?",
                    (self.now(), session_id, student_id),
                )
            else:
                status = "pending" if session.is_open else "absent"
                self.db.execute(
                    "UPDATE attendance SET status = ?, check_in_at = NULL, card_uid = NULL, "
                    "source = 'manual' WHERE session_id = ? AND student_id = ?",
                    (status, session_id, student_id),
                )
            self.log(
                "manual_status",
                f"session #{session_id} student #{student_id} present={int(present)}",
            )

    # ----------------------------------------------------------------- scans
    def process_scan(self, raw_uid: str) -> ScanResult:
        now = self.now()
        try:
            uid = normalize_uid(raw_uid)
        except StoreError:
            return ScanResult(ScanCode.INVALID, raw_uid, now)

        with self.transaction():
            student = self.student_by_uid(uid)
            session = self.open_session()
            check_in_at = None
            if student is None:
                code = ScanCode.UNKNOWN_CARD
            elif session is None:
                code = ScanCode.NO_SESSION
            elif self.is_stale(session):
                code = ScanCode.STALE_SESSION
            else:
                self.db.execute(
                    "INSERT OR IGNORE INTO attendance (session_id, student_id, status) "
                    "VALUES (?, ?, 'pending')",
                    (session.id, student.id),
                )
                updated = self.db.execute(
                    "UPDATE attendance SET status = 'present', check_in_at = ?, card_uid = ?, "
                    "source = 'card' WHERE session_id = ? AND student_id = ? AND status <> 'present'",
                    (now, uid, session.id, student.id),
                ).rowcount
                code = ScanCode.RECORDED if updated else ScanCode.DUPLICATE
                check_in_at = self.db.execute(
                    "SELECT check_in_at FROM attendance WHERE session_id = ? AND student_id = ?",
                    (session.id, student.id),
                ).fetchone()["check_in_at"]
                session = self.get_session(session.id)
            who = f"{student.name} (#{student.id})" if student else "-"
            self.log("scan", f"{code.value} uid={uid} student={who}")
        return ScanResult(code, uid, now, student, session, check_in_at)

    # --------------------------------------------------------------- reports
    def roster(
        self,
        session_id: int | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> list[RosterEntry]:
        """Attendance rows. Dates are 'YYYY-MM-DD' and inclusive.

        A session roster keeps the student's UID used at check-in; otherwise the
        student's current card is shown.
        """
        clauses, params = [], []
        if session_id is not None:
            clauses.append("s.id = ?")
            params.append(session_id)
        if date_from:
            clauses.append("substr(s.started_at, 1, 10) >= ?")
            params.append(date_from)
        if date_to:
            clauses.append("substr(s.started_at, 1, 10) <= ?")
            params.append(date_to)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = self.db.execute(
            f"""
            SELECT s.id AS session_id, s.title AS session_title,
                   s.started_at AS session_started_at, t.id AS student_id, t.name,
                   t.student_no, t.class_name, COALESCE(a.card_uid, t.card_uid) AS card_uid,
                   a.status, a.check_in_at, a.source
            FROM attendance a
            JOIN sessions s ON s.id = a.session_id
            JOIN students t ON t.id = a.student_id
            {where}
            ORDER BY s.started_at, s.id, t.name COLLATE NOCASE, t.id
            """,
            params,
        )
        return [RosterEntry(**dict(r)) for r in rows]

    def summaries(
        self,
        session_id: int | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> list[StudentSummary]:
        """Per-student totals. Pending (still open) rows are not counted."""
        totals: dict[int, list] = {}
        for entry in self.roster(session_id, date_from, date_to):
            item = totals.setdefault(entry.student_id, [entry, 0, 0])
            item[1] += entry.status == "present"
            item[2] += entry.status == "absent"
        result = []
        for student_id, (entry, present, absent) in totals.items():
            student = self.get_student(student_id)
            result.append(
                StudentSummary(
                    student_id, entry.name, entry.student_no, entry.class_name,
                    student.card_uid, present, absent,
                )
            )
        return sorted(result, key=lambda s: (s.name.casefold(), s.student_id))

    def dashboard(self) -> dict:
        total = self.db.execute(
            "SELECT COUNT(*) FROM students WHERE deleted_at IS NULL"
        ).fetchone()[0]
        session = self.open_session()
        if session is None:
            # Show the most recent session's figures when none is running.
            recent = self.list_sessions()
            session = recent[0] if recent else None
        last = self.db.execute(
            """
            SELECT t.name, a.check_in_at, s.title FROM attendance a
            JOIN students t ON t.id = a.student_id
            JOIN sessions s ON s.id = a.session_id
            WHERE a.status = 'present' ORDER BY a.check_in_at DESC, a.id DESC LIMIT 1
            """
        ).fetchone()
        return {
            "total_students": total,
            "session": session,
            "last_check_in": dict(last) if last else None,
        }
