"""Locations of the project data folders (database, exports, backups)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_FOLDER = "RFID_Attendance_System"


def documents_dir() -> Path:
    """The user's real Documents folder (honours OneDrive redirection)."""
    from PySide6.QtCore import QStandardPaths

    location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
    return Path(location) if location else Path.home() / "Documents"


@dataclass(frozen=True)
class DataPaths:
    root: Path
    demo: bool = False

    @property
    def database_dir(self) -> Path:
        return self.root / "Database"

    @property
    def database(self) -> Path:
        # Demo mode never touches the real database.
        return self.database_dir / ("demo.db" if self.demo else "attendance.db")

    # Demo files get their own folders so they can never be mistaken for real records.
    @property
    def exports(self) -> Path:
        base = self.root / "Exports"
        return base / "Demo" if self.demo else base

    @property
    def backups(self) -> Path:
        base = self.root / "Backups"
        return base / "Demo" if self.demo else base

    @property
    def log_file(self) -> Path:
        return self.database_dir / "app.log"

    def ensure(self) -> "DataPaths":
        for folder in (self.database_dir, self.exports, self.backups):
            folder.mkdir(parents=True, exist_ok=True)
        return self


def resolve(demo: bool = False) -> DataPaths:
    override = os.environ.get("RFID_ATTENDANCE_HOME")
    root = Path(override) if override else documents_dir() / PROJECT_FOLDER
    return DataPaths(root=root, demo=demo).ensure()
