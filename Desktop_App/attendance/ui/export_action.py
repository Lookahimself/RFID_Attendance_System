"""Ask where to save an Excel report, write it and offer to open it."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtWidgets import QFileDialog

from ..excel_export import export_report
from ..store import StoreError
from .widgets import notify, open_path, show_message


def export_with_feedback(parent, controller, **selection) -> None:
    demo = controller.paths.demo
    stamp = controller.store.clock().strftime("%Y-%m-%d_%H%M")
    prefix = "DEMO_" if demo else ""
    suggested = controller.paths.exports / f"{prefix}تقرير_الحضور_{stamp}.xlsx"
    chosen, _ = QFileDialog.getSaveFileName(
        parent, "حفظ تقرير Excel", str(suggested), "Excel (*.xlsx)"
    )
    if not chosen:
        return
    target = Path(chosen)
    if target.suffix.lower() != ".xlsx":
        target = target.with_name(target.name + ".xlsx")
    try:
        export_report(controller.store, target, demo=demo, **selection)
    except StoreError as error:
        show_message(parent, "تعذر التصدير", str(error), error=True)
        return
    except Exception as error:
        logging.getLogger(__name__).exception("export failed")
        show_message(parent, "تعذر التصدير", str(error), error=True)
        return

    notify(parent, f"حُفظ التقرير: {target.name}", "success", "فتح الملف", lambda: open_path(target))
