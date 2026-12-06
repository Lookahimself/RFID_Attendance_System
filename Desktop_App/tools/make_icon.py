"""Write the application mark as an .ico file (used by the shortcuts and build_exe.ps1).

    python tools/make_icon.py app.ico
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication  # noqa: E402

from attendance.ui.icons import brand_pixmap  # noqa: E402

app = QApplication(sys.argv[:1])
if not brand_pixmap(256).toImage().save(sys.argv[1], "ICO"):
    raise SystemExit("could not write the icon")
