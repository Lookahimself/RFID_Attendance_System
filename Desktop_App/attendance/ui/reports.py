"""Attendance summaries and Excel export."""

from __future__ import annotations

from PySide6.QtCore import QDate

from ..controller import Controller
from .controls import Combo, DateField, Segmented
from .export_action import export_with_feedback
from .widgets import Card, Figure, Page, Table, button, label, ltr, open_path, row, rule


class ReportsPage(Page):
    def __init__(self, controller: Controller):
        super().__init__("التقارير", "نسب الالتزام وتصدير Excel")
        self.controller, self.store = controller, controller.store

        self.scope = Segmented([("كل الجلسات", "all"), ("فترة محددة", "range"),
                                ("جلسة واحدة", "session")])
        self.session = Combo()
        self.session.setMinimumWidth(280)
        self.date_from = DateField(QDate.currentDate().addDays(-30))
        self.date_to = DateField(QDate.currentDate())
        for edit in (self.date_from, self.date_to):
            edit.setCalendarPopup(True)
            edit.setDisplayFormat("yyyy-MM-dd")
        self.from_label, self.to_label = label("من", "muted"), label("إلى", "muted")

        self.export_button = button("تصدير إلى Excel", "primary", self.export, icon="download")
        self.header.addWidget(button("فتح مجلد التقارير", "secondary",
                                     lambda: open_path(controller.paths.exports), icon="folder"))
        self.header.addWidget(self.export_button)

        self.sessions_stat = Figure("الجلسات")
        self.present_stat = Figure("إجمالي الحضور")
        self.absent_stat = Figure("إجمالي الغياب")
        self.rate_stat = Figure("نسبة الالتزام", fmt=lambda v: ltr(f"{v:.0%}"))
        summary = Card(padding=18)
        summary.body.addLayout(row(
            self.scope, self.session, self.from_label, self.date_from,
            self.to_label, self.date_to, stretch_end=True, spacing=12,
        ))
        summary.body.addWidget(rule())
        summary.body.addLayout(row(
            self.sessions_stat, rule(vertical=True), self.present_stat, rule(vertical=True),
            self.absent_stat, rule(vertical=True), self.rate_stat, stretch_end=True, spacing=28,
        ))
        self.root.addWidget(summary)

        self.table = Table(["الطالب", "رقم الطالب", "الصف", "الحضور", "الغياب", "نسبة الالتزام"],
                           empty_text="لا توجد بيانات حضور ضمن هذا النطاق.", people=(0,),
                           empty_icon="report")
        self.root.addWidget(self.table, 1)

        self.scope.changed.connect(lambda _: self.update_preview())
        self.session.currentIndexChanged.connect(lambda _: self.update_preview())
        self.date_from.dateChanged.connect(lambda _: self.update_preview())
        self.date_to.dateChanged.connect(lambda _: self.update_preview())

    def selection(self) -> dict:
        scope = self.scope.value()
        if scope == "session":
            return {"session_id": self.session.currentData() or -1}
        if scope == "range":
            return {
                "date_from": self.date_from.date().toString("yyyy-MM-dd"),
                "date_to": self.date_to.date().toString("yyyy-MM-dd"),
            }
        return {}

    def refresh(self) -> None:
        chosen = self.session.currentData()
        self.session.blockSignals(True)
        self.session.clear()
        for s in self.store.list_sessions():
            self.session.addItem(f"{s.title} — {ltr(s.started_at[:16])}", s.id)
        self.session.setCurrentIndex(max(self.session.findData(chosen), 0))
        self.session.blockSignals(False)
        self.update_preview()

    def update_preview(self) -> None:
        scope = self.scope.value()
        self.session.setVisible(scope == "session")
        for widget in (self.from_label, self.date_from, self.to_label, self.date_to):
            widget.setVisible(scope == "range")

        selection = self.selection()
        summaries = self.store.summaries(**selection)
        present = sum(s.present for s in summaries)
        absent = sum(s.absent for s in summaries)
        sessions = len({e.session_id for e in self.store.roster(**selection)})
        self.sessions_stat.value.show_value(sessions)
        self.present_stat.value.show_value(present)
        self.absent_stat.value.show_value(absent)
        self.rate_stat.value.show_value(present / (present + absent) if present + absent else None)

        rows, tones, rates = [], {}, {}
        for index, s in enumerate(summaries):
            rows.append((s.name, ltr(s.student_no or ""), s.class_name, s.present, s.absent,
                         "—" if s.rate is None else ltr(f"{s.rate:.0%}")))
            if s.rate is not None:
                tone = "success" if s.rate >= 0.85 else "warning" if s.rate >= 0.6 else "danger"
                rates[(index, 5)] = (s.rate, tone)
        self.table.fill(rows, ids=[s.student_id for s in summaries], rates=rates)
        self.export_button.setEnabled(bool(summaries))

    def export(self) -> None:
        export_with_feedback(self, self.controller, **self.selection())
