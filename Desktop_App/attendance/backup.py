"""Database backup and restore using SQLite's online backup API."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from .store import REQUIRED_TABLES, SCHEMA_VERSION, AttendanceStore, StoreError

PREFIX = "attendance_"
# Automatic copies are rotated; manual and pre-restore copies are never deleted.
AUTOMATIC_REASONS = ("startup", "session")
KEEP_AUTOMATIC = 30


def create_backup(store: AttendanceStore, folder: Path, reason: str = "manual") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    stamp = store.clock().strftime("%Y%m%d_%H%M%S")
    target = folder / f"{PREFIX}{stamp}_{reason}.db"
    counter = 2
    while target.exists():
        target = folder / f"{PREFIX}{stamp}-{counter}_{reason}.db"
        counter += 1
    partial = target.with_suffix(".partial")
    try:
        with closing(sqlite3.connect(str(partial))) as destination:
            store.db.backup(destination)
            # A backup must be a single self-contained file.
            destination.execute("PRAGMA journal_mode = DELETE")
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    _rotate(folder)
    return target


def _rotate(folder: Path) -> None:
    automatic = sorted(
        (p for p in folder.glob(f"{PREFIX}*.db") if p.stem.rsplit("_", 1)[-1] in AUTOMATIC_REASONS),
        key=lambda p: p.name,
    )
    for old in automatic[:-KEEP_AUTOMATIC]:
        old.unlink(missing_ok=True)


def backup_once_today(store: AttendanceStore, folder: Path) -> Path | None:
    today = store.clock().strftime("%Y%m%d")
    if any(folder.glob(f"{PREFIX}{today}_*_startup.db")):
        return None
    return create_backup(store, folder, "startup")


def list_backups(folder: Path) -> list[tuple[Path, datetime, int]]:
    items = []
    for path in folder.glob(f"{PREFIX}*.db"):
        info = path.stat()
        items.append((path, datetime.fromtimestamp(info.st_mtime), info.st_size))
    return sorted(items, key=lambda item: item[0].name, reverse=True)


def validate_backup(path: Path) -> int:
    """Return the number of students in a healthy backup, else raise StoreError."""
    if not path.is_file():
        raise StoreError("ملف النسخة الاحتياطية غير موجود.")
    try:
        uri = path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise StoreError("ملف النسخة الاحتياطية تالف.")
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not REQUIRED_TABLES <= tables:
                raise StoreError("هذا الملف ليس نسخة احتياطية لنظام الحضور.")
            if db.execute("PRAGMA user_version").fetchone()[0] > SCHEMA_VERSION:
                raise StoreError("النسخة أنشأها إصدار أحدث من البرنامج.")
            return db.execute("SELECT COUNT(*) FROM students WHERE deleted_at IS NULL").fetchone()[0]
    except sqlite3.DatabaseError as error:
        raise StoreError("تعذرت قراءة ملف النسخة الاحتياطية.") from error


def restore_backup(store: AttendanceStore, source: Path, folder: Path) -> Path:
    """Replace the live data with a backup, after saving the current data."""
    validate_backup(source)
    safety = create_backup(store, folder, "before-restore")
    uri = source.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as origin:
        origin.backup(store.db)
    store.db.execute("PRAGMA journal_mode = WAL")
    store.migrate()
    store.log("restored", source.name)
    return safety
