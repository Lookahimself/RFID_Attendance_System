"""Guided hardware check, to run right after soldering.

    pythonw tools/bringup.py              window (what the «فحص القطع» shortcut opens)
    python  tools/bringup.py --console    the same stages in a terminal
    python  tools/bringup.py --compile    build every sketch: warnings and memory use

The stages run in order and stop at the first failure:
    1 board   2 LCD   3 RC522   4 card and token   5 whole system   6 report
Whatever happens, a board that answered in stage 1 is left running the attendance
firmware. Close the attendance application first: only one program can use the port.
"""

from __future__ import annotations

import argparse
import statistics
import sys
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Protocol

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import board  # noqa: E402
from attendance import diagnosis  # noqa: E402
from attendance.device import ARDUINO_VENDOR_IDS  # noqa: E402

STAGES = {
    1: "اللوحة", 2: "الشاشة", 3: "قارئ البطاقات", 4: "البطاقة والميدالية",
    5: "النظام كاملاً", 6: "التقرير",
}
SKETCH_NAMES = {
    "lcd_test": "فحص الشاشة", "rfid_test": "فحص القارئ",
    "rfid_probe": "الفحص البطيء للقارئ", "attendance_firmware": "برنامج الحضور",
}
ALL_SKETCHES = ("attendance_firmware", "lcd_test", "rfid_test", "rfid_probe")
REPORT_FILE = board.ROOT / "Database" / "bringup_report.txt"

CARD_WAIT = 30.0
REMOVAL_GAP = 1.5  # seconds without a card line = the card was taken away
REPLY_RETRY_WAIT = 2.5  # the firmware repeats an unanswered card after 1.5 s
READER_SAMPLES = 6
STABLE_READS = 3
TEST_STUDENT = ("طالب اختبار الفحص", "Bringup Test")

LCD_OPTIONS = [
    "لا إضاءة إطلاقاً",
    "إضاءة فقط، بلا مربعات ولا حروف",
    "صف مربعات في السطر الأول",
    "نص واضح: LCD TEST OK وتحته أرقام",
]
LCD_VERDICTS = [
    (False, "الشاشة لا تصلها الكهرباء. افحص: VDD إلى 5V، و VSS إلى GND، و BLA إلى 5V عبر "
            "مقاومة 220 أوم، و BLK إلى GND، ولحام هذه الأطراف."),
    (False, "الشاشة مضاءة لكن التباين غير مضبوط. أدر المقاومة المتغيرة ببطء من طرف إلى "
            "طرف. إن لم يظهر شيء فافحص طرف V0 وسلكه إلى الرجل الوسطى للمقاومة المتغيرة."),
    (False, "الشاشة لم تستقبل أمر التهيئة. افحص لحام RS (منفذ 2) و E (منفذ 3) و D4–D7 "
            "(منافذ 4–7)، وأن RW موصول بـ GND."),
    (True, "الشاشة تعمل والنص واضح."),
]
SCREEN_OPTIONS = [
    "Bringup Test وتحته Present مع الوقت",
    "ظهرت رسالة أخرى",
    "لم يتغير شيء على الشاشة",
]
PROBE_FINDINGS = {
    "floating": (
        "النتيجة: خط MISO عائم — القارئ لا يرد حتى عند اختياره.\n"
        "الأسباب بالترتيب:\n"
        "1) طرف 3.3V أو GND في القارئ غير ملحوم جيداً.\n"
        "2) طرف SDA لا تصله الإشارة من منفذ 10 (عبر المقسم).\n"
        "3) طرف MISO لا يصل إلى منفذ 12.\n"
        "أعد لحام هذه الأطراف ثم أعد الفحص."
    ),
    "constant": (
        "النتيجة: مستوى ثابت — القارئ يستجيب عند اختياره لكن ردّه لا يتغير.\n"
        "السبب: إشارة SCK (منفذ 13) أو MOSI (منفذ 11) لا تصل، أو مقسمها مفصول.\n"
        "أعد لحام طرفي SCK و MOSI وافحص سلكي مقسميهما."
    ),
    "unstable": (
        "النتيجة: الثبات أقل من 100 — القارئ يرد لكن الاتصال يتقطع.\n"
        "السبب: لحام ضعيف أو سلك مرتخٍ في SCK أو MOSI أو MISO أو GND.\n"
        "أعد لحام أطراف القارئ الثمانية واضغط الأسلاك في أماكنها."
    ),
}


class StageFailed(Exception):
    """A stage did not pass; the message is the Arabic explanation."""


class Cancelled(Exception):
    pass


class Ui(Protocol):
    def stage(self, number: int, state: str) -> None: ...   # running | passed | failed
    def say(self, text: str) -> None: ...
    def instruct(self, text: str) -> None: ...              # something the person must do
    def ask(self, key: str, question: str, options: list[str]) -> int: ...
    def cancelled(self) -> bool: ...


@dataclass
class Outcome:
    stage: int
    passed: bool
    summary: str
    evidence: list[str] = field(default_factory=list)


# ------------------------------------------------------------------- judgement
def judge_lcd(answer: int) -> tuple[bool, str]:
    return LCD_VERDICTS[answer]


def parse_version_line(line: str) -> tuple[str, int] | None:
    """``V,<chip hex>,<good of 100>`` from rfid_test."""
    parts = line.split(",")
    if len(parts) != 3 or parts[0] != "V" or not parts[2].isdigit():
        return None
    return diagnosis.normalize_chip(parts[1]), int(parts[2])


def parse_probe_line(line: str) -> tuple[int, int, int, str, int] | None:
    """``P,<free>,<pulled up>,<selected>,<chip hex>,<good of 10>`` from rfid_probe."""
    parts = line.split(",")
    if len(parts) != 6 or parts[0] != "P" or not all(p.isdigit() for p in parts[1:4] + parts[5:]):
        return None
    free, pulled, selected, good = (int(p) for p in (*parts[1:4], parts[5]))
    return free, pulled, selected, diagnosis.normalize_chip(parts[4]), good


def parse_card_line(line: str) -> str | None:
    parts = line.split(",")
    if len(parts) != 2 or parts[0] != "C":
        return None
    uid = parts[1].upper()
    valid = len(uid) in (8, 14, 20) and all(c in "0123456789ABCDEF" for c in uid)
    return uid if valid else None


def judge_reader(samples: list[tuple[str, int]]) -> tuple[bool, str, str]:
    """(passed, explanation, evidence) from the rfid_test readings."""
    if not samples:
        return False, "لم تصل قراءات من برنامج فحص القارئ.", "لا قراءات"
    chips = sorted({chip for chip, _ in samples})
    worst = min(good for _, good in samples)
    evidence = (f"VersionReg: {', '.join('0x' + c for c in chips)} — "
                f"الثبات: أسوأ قراءة {worst}/100 من {len(samples)} قراءات")
    if all(diagnosis.chip_name(c) for c in chips) and worst == 100:
        names = "، ".join(f"{diagnosis.chip_name(c)} (0x{c})" for c in chips)
        clone = " هذه نسخة مقلدة من الشريحة لكنها تعمل." if diagnosis.CLONES & set(chips) else ""
        return True, f"القارئ يرد: {names}، والاتصال ثابت 100/100.{clone}", evidence
    if set(chips) <= diagnosis.NO_CONTACT:
        text = ("القارئ لا يرد (الرمز 0x00 أو 0xFF): مشكلة توصيل. "
                "ابدأ باللحام والتلامس قبل الشك في القارئ نفسه.")
    elif any(diagnosis.chip_name(c) for c in chips):
        text = "القارئ يرد أحياناً فقط: الاتصال متقطع."
    else:
        text = "قراءات عشوائية من القارئ: خط MISO لا يلامس جيداً."
    return False, text, evidence


def judge_probe(rows: list[tuple[int, int, int, str, int]]) -> tuple[str, str]:
    """Which of the three findings the slow bit-banged probe shows."""
    if not rows:
        return "none", "لم تصل قراءات من الفحص البطيء."
    selected_high = statistics.median(row[2] for row in rows)
    slow_good = statistics.median(row[4] for row in rows)
    if slow_good >= 5:
        key = "unstable"           # works when slow, fails at full speed
    elif selected_high >= 18:
        key = "floating"           # nobody pulls MISO low even with SS low
    elif selected_high <= 2:
        key = "constant"           # the chip drives MISO but never answers with data
    else:
        key = "unstable"           # MISO comes and goes
    return key, PROBE_FINDINGS[key]


def stable_uid(reads: list[str]) -> str | None:
    tail = reads[-STABLE_READS:]
    return tail[0] if len(tail) == STABLE_READS and len(set(tail)) == 1 else None


# ---------------------------------------------------------------------- runner
class Bringup:
    def __init__(self, ui: Ui, port: str | None = None, hardware=board,
                 preset_answers: frozenset[str] = frozenset()):
        self.ui, self.requested_port, self.hw = ui, port, hardware
        self.preset_answers = preset_answers
        self.port = ""
        self.on_board: str | None = None
        self.monitor = None
        self.card_uid = self.token_uid = ""
        self.outcomes: list[Outcome] = []
        self.firmware_note = ""

    def run(self) -> list[Outcome]:
        stages: list[tuple[int, Callable[[list[str]], str]]] = [
            (1, self.check_board), (2, self.check_lcd), (3, self.check_reader),
            (4, self.check_cards), (5, self.check_system),
        ]
        try:
            for number, stage in stages:
                if not self._run_stage(number, stage):
                    break
        except Cancelled:
            self.ui.say("أُوقف الفحص بطلبك.")
        finally:
            self._close_monitor()
            self._restore_firmware()
            self._report()
        return self.outcomes

    @property
    def passed(self) -> bool:
        return len(self.outcomes) == 5 and all(o.passed for o in self.outcomes)

    def _run_stage(self, number: int, stage: Callable[[list[str]], str]) -> bool:
        self.ui.stage(number, "running")
        self.ui.say(f"\n— المرحلة {number}: {STAGES[number]}")
        evidence: list[str] = []
        try:
            summary = stage(evidence)
        except (StageFailed, board.BoardError) as error:
            self.outcomes.append(Outcome(number, False, str(error), evidence))
            self.ui.stage(number, "failed")
            self.ui.say(f"فشل: {error}")
            return False
        self.outcomes.append(Outcome(number, True, summary, evidence))
        self.ui.stage(number, "passed")
        self.ui.say(f"نجح: {summary}")
        return True

    def _ask(self, key: str, question: str, options: list[str], evidence: list[str]) -> int:
        answer = self.ui.ask(key, question, options)
        source = ("إجابة مُمررة في سطر الأوامر، لم يرَ أحد الشاشة" if key in self.preset_answers
                  else "وصفك للشاشة")
        evidence.append(f"{source}: {options[answer]}")
        return answer

    def _check_cancel(self) -> None:
        if self.ui.cancelled():
            raise Cancelled

    def _upload(self, sketch: str) -> None:
        self._close_monitor()
        self.ui.say(f"أرفع «{SKETCH_NAMES[sketch]}» إلى اللوحة… (أقل من دقيقة)")
        self.on_board = None
        self.hw.upload(sketch, self.port)
        self.on_board = sketch

    def _open_monitor(self):
        self._close_monitor()
        self.monitor = self.hw.Monitor(self.port)
        return self.monitor

    def _close_monitor(self) -> None:
        if self.monitor is not None:
            self.monitor.close()
            self.monitor = None

    def _lines(self, seconds: float):
        yield from self.monitor.lines(seconds, self.ui.cancelled)
        self._check_cancel()

    # ---------------------------------------------------------------- stage 1
    def _choose_port(self) -> board.PortInfo:
        ports = self.hw.find_ports()
        if self.requested_port:
            chosen = [p for p in ports if p.device.upper() == self.requested_port.upper()]
            if not chosen:
                raise StageFailed(f"المنفذ {self.requested_port} غير موجود. وصّل كابل USB.")
            return chosen[0]
        boards = [p for p in ports if p.is_ch340] or [p for p in ports if p.vid in ARDUINO_VENDOR_IDS]
        if not boards:
            raise StageFailed(
                "لم أجد لوحة Arduino. وصّل كابل USB. إن كان موصولاً: جرّب منفذ USB آخر أو "
                "كابلاً آخر (بعض الكوابل للشحن فقط)، وتأكد من تثبيت تعريف CH340 من مجلد Drivers."
            )
        if len(boards) > 1:
            names = "، ".join(p.device for p in boards)
            raise StageFailed(f"وجدت أكثر من لوحة ({names}). اترك لوحة واحدة موصولة فقط.")
        return boards[0]

    def check_board(self, evidence: list[str]) -> str:
        found = self._choose_port()
        self.port = found.device
        usb = f"{found.vid:04X}:{found.pid:04X}" if found.vid is not None else "?"
        evidence.append(f"{found.device} — {found.description} (USB {usb})")
        signature = self.hw.read_signature(self.port)
        evidence.append(f"توقيع المعالج من الـ bootloader: {signature.hex(' ').upper()}")
        if signature != board.ATMEGA328P:
            raise StageFailed(
                f"المعالج ليس ATmega328P (التوقيع {signature.hex(' ').upper()}). "
                "هذه ليست لوحة UNO متوافقة."
            )
        return f"اللوحة على {self.port} ترد، والمعالج ATmega328P."

    # ---------------------------------------------------------------- stage 2
    def check_lcd(self, evidence: list[str]) -> str:
        self._upload("lcd_test")
        self._open_monitor()
        alive = any(line.startswith("LCD,") for line in self._lines(8))
        self._close_monitor()
        if not alive:
            raise StageFailed("برنامج فحص الشاشة لا يعمل على اللوحة (لم تصل إشارته). أعد الفحص.")
        evidence.append("برنامج فحص الشاشة يعمل (وصلت إشارته عبر USB)")
        answer = self._ask("lcd", "انظر إلى الشاشة الآن. ماذا ترى؟", LCD_OPTIONS, evidence)
        passed, text = judge_lcd(answer)
        if not passed:
            raise StageFailed(text)
        return text

    # ---------------------------------------------------------------- stage 3
    def check_reader(self, evidence: list[str]) -> str:
        self._upload("rfid_test")
        self._open_monitor()
        samples = []
        for line in self._lines(10):
            if parsed := parse_version_line(line):
                samples.append(parsed)
                if len(samples) >= READER_SAMPLES:
                    break
        passed, text, reading = judge_reader(samples)
        evidence.append(reading)
        if passed:
            return text
        self.ui.say(text)
        self.ui.say("أشغّل الفحص البطيء لتحديد مكان المشكلة…")
        self._upload("rfid_probe")
        self._open_monitor()
        rows = []
        for line in self._lines(8):
            if parsed := parse_probe_line(line):
                rows.append(parsed)
                if len(rows) >= 5:
                    break
        self._close_monitor()
        key, finding = judge_probe(rows)
        if rows:
            middle = rows[len(rows) // 2]
            evidence.append(
                f"الفحص البطيء: MISO عند اختيار القارئ مرتفع {middle[2]}/20، "
                f"قراءات صحيحة {middle[4]}/10، VersionReg 0x{middle[3]} — الحكم: {key}"
            )
        raise StageFailed(f"{text}\n{finding}")

    # ---------------------------------------------------------------- stage 4
    def _wait_for_uid(self, instruction: str, name: str, other: str, evidence: list[str]) -> str:
        self.ui.instruct(instruction)
        reads: list[str] = []
        warned = False
        for line in self._lines(CARD_WAIT):
            uid = parse_card_line(line)
            if uid is None:
                continue
            if uid == other:
                if not warned:
                    self.ui.say(f"هذه القطعة السابقة نفسها. ضع {name}.")
                    warned = True
                continue
            reads.append(uid)
            if stable_uid(reads):
                evidence.append(f"{name}: {uid} (قراءات متتالية: {len(reads)})")
                return uid
            if len(reads) >= 3 * STABLE_READS:
                raise StageFailed(
                    f"رقم {name} يتغير بين القراءات ({'، '.join(sorted(set(reads)))}): "
                    "الاتصال بالقارئ متقطع. أعد لحام أطرافه."
                )
        raise StageFailed(
            f"لم تُقرأ {name} خلال {CARD_WAIT:.0f} ثانية. ضعها ملامسة لوجه القارئ في منتصفه. "
            "إن تكرر: القطعة ليست من نوع 13.56MHz، أو هوائي القارئ تالف."
        )

    def _wait_until_removed(self) -> None:
        last_card = time.monotonic()
        for line in self._lines(15):
            if parse_card_line(line):
                last_card = time.monotonic()
            elif time.monotonic() - last_card > REMOVAL_GAP:
                return

    def check_cards(self, evidence: list[str]) -> str:
        if self.monitor is None:
            self._open_monitor()
        self.card_uid = self._wait_for_uid(
            "ضع البطاقة على القارئ وأبقها ثابتة.", "البطاقة", "", evidence)
        self.ui.instruct("أبعد البطاقة عن القارئ.")
        self._wait_until_removed()
        self.token_uid = self._wait_for_uid(
            "الآن ضع الميدالية على القارئ وأبقها ثابتة.", "الميدالية", self.card_uid, evidence)
        self.ui.instruct("أبعد الميدالية عن القارئ.")
        self._wait_until_removed()
        self._close_monitor()
        return f"البطاقة ({self.card_uid}) والميدالية ({self.token_uid}) تُقرآن برقم ثابت."

    # ---------------------------------------------------------------- stage 5
    def _pump(self, condition: Callable[[], bool], seconds: float) -> bool:
        from PySide6.QtCore import QCoreApplication

        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            QCoreApplication.processEvents()
            if condition():
                return True
            self._check_cancel()
            time.sleep(0.02)
        return condition()

    def check_system(self, evidence: list[str]) -> str:
        from attendance.controller import Controller, DeviceThread
        from attendance.paths import DataPaths
        from attendance.store import AttendanceStore

        self._upload("attendance_firmware")
        # A throw-away database: the test student never reaches the real records.
        with tempfile.TemporaryDirectory(prefix="rfid_bringup_") as folder:
            paths = DataPaths(Path(folder)).ensure()
            store = AttendanceStore(paths.database)
            device = DeviceThread(**self.hw.device_options(self.port))
            controller = Controller(store, paths, device)
            try:
                return self._smoke_test(controller, device, evidence)
            finally:
                controller.stop()
                store.close()

    def _smoke_test(self, controller, device, evidence: list[str]) -> str:
        from openpyxl import load_workbook

        from attendance.excel_export import export_report
        from attendance.store import ScanCode

        store = controller.store
        cards: list[tuple[int, str]] = []
        scans = []
        device.card_read.connect(lambda seq, uid: cards.append((seq, uid)))
        controller.scan_processed.connect(scans.append)
        controller.start()

        if not self._pump(lambda: controller.device_status.state == "connected", 15):
            raise StageFailed(f"برنامج الحضور لم يتصل بعد رفعه. {controller.device_status.problem}")
        status = controller.device_status
        expected = self.hw.firmware_version()
        if status.firmware != expected:
            raise StageFailed(f"على اللوحة إصدار {status.firmware} والمتوقع {expected}. أعد الفحص.")
        evidence.append(f"برنامج الحضور {status.firmware} متصل على {status.port}")
        if not self._pump(lambda: controller.device_status.reader_ok, 6):
            raise StageFailed(diagnosis.reader_problem(controller.device_status.chip))
        evidence.append(f"برنامج الحضور يرى القارئ (0x{controller.device_status.chip})")

        captured: list[str] = []
        controller.begin_enrollment(captured.append)
        self.ui.instruct("مرّر البطاقة مرة واحدة أمام القارئ ثم أبعدها (لتسجيلها لطالب الاختبار).")
        if not self._pump(lambda: bool(captured), CARD_WAIT):
            controller.end_enrollment()
            raise StageFailed("لم تصل البطاقة إلى برنامج الحضور. أعد الفحص.")
        uid = captured[0]
        if self.card_uid and uid != self.card_uid:
            raise StageFailed(f"رقم البطاقة اختلف: {uid} بدلاً من {self.card_uid}. الاتصال متقطع.")
        name, lcd_name = TEST_STUDENT
        store.add_student(name, lcd_name=lcd_name, card_uid=uid)
        session_id = store.start_session("جلسة فحص القطع")
        controller.notify_changed()
        evidence.append(f"سُجّل طالب اختبار بالبطاقة {uid} في قاعدة بيانات مؤقتة")

        self.ui.instruct("انتظر 3 ثوانٍ، ثم راقب الشاشة ومرّر البطاقة مرة أخرى. "
                         "تظهر النتيجة على الشاشة لثانيتين ونصف.")
        if not self._pump(lambda: bool(scans), CARD_WAIT):
            raise StageFailed("لم يصل التمرير الثاني إلى برنامج الحضور. أعد الفحص.")
        result = scans[0]
        if result.code is not ScanCode.RECORDED:
            raise StageFailed(f"لم يُسجل الحضور (النتيجة {result.code.value}).")
        sequence = cards[-1][0]
        # Without our RESULT the firmware repeats the card after 1.5 s.
        self._pump(lambda: False, REPLY_RETRY_WAIT)
        if cards.count((sequence, uid)) > 1:
            raise StageFailed("اللوحة لم تستلم رد الكمبيوتر وأعادت إرسال البطاقة. أعد الفحص.")
        evidence.append("سُجل الحضور، واستلمت اللوحة الرد دون إعادة إرسال")

        answer = self._ask("screen", "ماذا ظهر على الشاشة بعد التمرير الثاني؟", SCREEN_OPTIONS,
                           evidence)
        if answer != 0:
            raise StageFailed("الرد وصل إلى اللوحة (مؤكد عبر USB) لكن الشاشة لم تعرضه. "
                              "افحص تلامس أطراف الشاشة ثم أعد الفحص.")

        store.close_session(session_id)
        target = export_report(store, controller.paths.exports / "bringup_check.xlsx")
        details = load_workbook(target)["تفاصيل الحضور"]
        row = next((r for r in details.iter_rows(min_row=5, values_only=True) if r[2] == uid), None)
        if row is None or row[7] != "حاضر":
            raise StageFailed("ملف Excel لا يحتوي سجل الحضور المتوقع.")
        evidence.append("صُدّر ملف Excel وأعيد فتحه: الطالب «حاضر» برقم بطاقته")
        return "البطاقة سُجلت، والحضور حُفظ، والشاشة عرضت النتيجة، وملف Excel سليم."

    # ------------------------------------------------------------------ finish
    def _restore_firmware(self) -> None:
        board_answered = any(o.stage == 1 and o.passed for o in self.outcomes)
        if not board_answered:
            self.firmware_note = "لم يُرفع أي برنامج إلى اللوحة."
            return
        if self.on_board != "attendance_firmware":
            self.ui.say("أعيد برنامج الحضور إلى اللوحة… لا تفصل الكابل.")
            try:
                self.hw.upload("attendance_firmware", self.port)
                self.on_board = "attendance_firmware"
            except board.BoardError as error:
                self.firmware_note = f"تعذر إعادة برنامج الحضور: {error}"
                return
        self.firmware_note = f"اللوحة تعمل الآن ببرنامج الحضور {self.hw.firmware_version()}."

    def report_text(self) -> str:
        lines = [f"تقرير فحص القطع — {datetime.now():%Y-%m-%d %H:%M}"]
        if self.port:
            lines.append(f"المنفذ: {self.port}")
        lines.append("")
        done = {o.stage: o for o in self.outcomes}
        for number in range(1, 6):
            outcome = done.get(number)
            if outcome is None:
                lines.append(f"{number}. {STAGES[number]}: لم يُختبر (توقف الفحص قبله).")
                continue
            verdict = "نجح على القطع الحقيقية" if outcome.passed else "فشل"
            lines.append(f"{number}. {STAGES[number]}: {verdict}")
            lines.extend(f"   • {item}" for item in outcome.evidence)
            if not outcome.passed:
                lines.extend(f"   {text}" for text in outcome.summary.splitlines())
        lines += ["", self.firmware_note]
        lines.append("النتيجة: كل شيء يعمل." if self.passed
                     else "النتيجة: لم يكتمل الفحص. أصلح ما ذُكر أعلاه ثم شغّل «فحص القطع» من جديد.")
        return "\n".join(lines)

    def _report(self) -> None:
        self.ui.stage(6, "running")
        text = self.report_text()
        try:
            REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
            REPORT_FILE.write_text(text + "\n", encoding="utf-8")
            saved = f"\n(حُفظ التقرير في {REPORT_FILE})"
        except OSError:
            saved = ""
        self.ui.say(f"\n— المرحلة 6: {STAGES[6]}\n{text}{saved}")
        self.ui.stage(6, "passed" if self.passed else "failed")


# --------------------------------------------------------------------- console
class ConsoleUi:
    def __init__(self, answers: dict[str, int]):
        self.answers = answers

    def stage(self, number: int, state: str) -> None:
        pass

    def say(self, text: str) -> None:
        print(text, flush=True)

    def instruct(self, text: str) -> None:
        print(f">>> {text}", flush=True)

    def cancelled(self) -> bool:
        return False

    def ask(self, key: str, question: str, options: list[str]) -> int:
        print(question)
        for number, option in enumerate(options, 1):
            print(f"   {number}) {option}")
        if key in self.answers:
            choice = self.answers[key] - 1
            print(f"(الإجابة مُعطاة في سطر الأوامر، لم تُرَ بالعين: {options[choice]})", flush=True)
            return choice
        for _ in range(3):
            raw = sys.stdin.readline()
            if not raw:            # end of input: nobody is there to answer
                break
            text = raw.strip()
            if text.isdigit() and 1 <= int(text) <= len(options):
                return int(text) - 1
            print(f"اكتب رقماً من 1 إلى {len(options)} ثم Enter.", flush=True)
        raise StageFailed("لم تصل إجابة.")


def compile_all() -> int:
    clean = True
    for sketch in ALL_SKETCHES:
        built = board.build(sketch)
        clean &= not built.warnings
        print(f"{sketch}: flash {built.flash} B, SRAM {built.sram} of 2048 B, "
              f"warnings {len(built.warnings)}", flush=True)
        for warning in built.warnings:
            print(f"   {warning}")
    return 0 if clean else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Guided hardware check after soldering")
    parser.add_argument("--console", action="store_true", help="run in the terminal")
    parser.add_argument("--compile", action="store_true", help="only build every sketch")
    parser.add_argument("--port", help="for example COM3 (default: find the board)")
    parser.add_argument("--lcd-answer", type=int, choices=range(1, 5),
                        help="answer to the LCD question, for unattended runs")
    parser.add_argument("--screen-answer", type=int, choices=range(1, 4),
                        help="answer to the stage 5 screen question, for unattended runs")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    try:
        if args.compile:
            return compile_all()
        if args.console:
            from PySide6.QtCore import QCoreApplication

            app = QCoreApplication.instance() or QCoreApplication(sys.argv[:1])  # noqa: F841
            answers = {key: value for key, value in
                       (("lcd", args.lcd_answer), ("screen", args.screen_answer)) if value}
            runner = Bringup(ConsoleUi(answers), args.port, preset_answers=frozenset(answers))
            runner.run()
            return 0 if runner.passed else 1
    except board.BoardError as error:
        print(error)
        return 2

    from bringup_window import run_window

    return run_window(args.port)


if __name__ == "__main__":
    sys.exit(main())
