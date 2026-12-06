"""The guided bring-up tool: its judgements and the stage flow, against fake hardware."""

import threading

import pytest

import board
import bringup
from attendance.simulator import VirtualArduino
from board import ATMEGA328P, PortInfo
from bringup import Bringup, judge_probe, judge_reader, parse_card_line, stable_uid

CH340_PORT = PortInfo("COM3", "USB-SERIAL CH340 (COM3)", 0x1A86, 0x7523)
CARD, TOKEN = "A1B2C3D4", "04112233445566"
READER_OK = ["READY,RFIDTEST"] + ["V,92,100"] * 6
READER_DEAD = ["READY,RFIDTEST"] + ["V,FF,0"] * 6
HOLD_CARD = [f"C,{CARD}"] * 3 + ["V,92,100"]
HOLD_TOKEN = [f"C,{CARD}", f"C,{TOKEN}", f"C,{TOKEN}", f"C,{TOKEN}", "V,92,100"]


class FakeMonitor:
    def __init__(self, lines):
        self._lines = lines

    def lines(self, seconds, cancelled=lambda: False):
        while self._lines:
            yield self._lines.pop(0)

    def close(self):
        pass


class FakeHardware:
    """Stands in for the board module: each sketch prints a scripted list of lines."""

    PortInfo = PortInfo
    ATMEGA328P = ATMEGA328P

    def __init__(self, scripts, ports=(CH340_PORT,), signature=ATMEGA328P):
        self.scripts = {name: list(lines) for name, lines in scripts.items()}
        self.ports, self.signature = list(ports), signature
        self.uploads = []
        self.arduino = VirtualArduino()

    def find_ports(self):
        return self.ports

    def read_signature(self, port):
        return self.signature

    def upload(self, sketch, port):
        self.uploads.append(sketch)

    def Monitor(self, port):
        return FakeMonitor(self.scripts.setdefault(self.uploads[-1], []))

    def firmware_version(self):
        return "sim"

    def device_options(self, port):
        return {"ports": self.arduino.ports, "opener": self.arduino.open}


class FakeUi:
    def __init__(self, answers=None, arduino=None):
        self.answers = answers or {}
        self.arduino = arduino
        self.states, self.text, self.taps = {}, [], 0

    def stage(self, number, state):
        self.states[number] = state

    def say(self, text):
        self.text.append(text)

    def instruct(self, text):
        self.text.append(text)
        if self.arduino is not None and "مرّر البطاقة" in text:
            threading.Timer(0.2, self.arduino.tap, args=(CARD,)).start()

    def ask(self, key, question, options):
        return self.answers[key]

    def cancelled(self):
        return False


@pytest.fixture(autouse=True)
def quick(monkeypatch, tmp_path):
    monkeypatch.setattr(bringup, "REMOVAL_GAP", 0)
    monkeypatch.setattr(bringup, "REPLY_RETRY_WAIT", 0.3)
    monkeypatch.setattr(bringup, "REPORT_FILE", tmp_path / "report.txt")


def stage_results(runner):
    return {o.stage: o.passed for o in runner.outcomes}


# ------------------------------------------------------------------- judgements
def test_reader_verdicts():
    assert judge_reader([("92", 100)] * 6)[0]
    passed, text, _ = judge_reader([("12", 100)] * 6)
    assert passed and "مقلدة" in text                  # a clone works but is named
    passed, text, evidence = judge_reader([("FF", 0)] * 6)
    assert not passed and "0x00 أو 0xFF" in text and "0xFF" in evidence
    assert not judge_reader([("92", 100), ("92", 63)])[0]   # one weak reading fails
    assert not judge_reader([("7F", 100)])[0]               # noise is not a chip
    assert not judge_reader([])[0]


@pytest.mark.parametrize("row, finding", [
    ((9, 20, 20, "FF", 0), "floating"),    # MISO stays high even with SS low
    ((0, 20, 0, "00", 0), "constant"),     # the chip holds MISO but never answers
    ((0, 20, 0, "92", 10), "unstable"),    # slow reads work: the fast bus is unreliable
    ((4, 20, 11, "FF", 0), "unstable"),    # MISO comes and goes
])
def test_probe_findings(row, finding):
    assert judge_probe([row] * 5)[0] == finding


def test_card_lines_and_stability():
    assert parse_card_line("C,a1b2c3d4") == "A1B2C3D4"
    assert parse_card_line("C,123") is None and parse_card_line("V,92,100") is None
    assert stable_uid([CARD, CARD, CARD]) == CARD
    assert stable_uid([CARD, TOKEN, CARD]) is None


# -------------------------------------------------------------------- the flow
def test_full_pass_leaves_the_attendance_firmware(qapp):
    hardware = FakeHardware({"lcd_test": ["LCD,1"], "rfid_test": READER_OK + HOLD_CARD + HOLD_TOKEN})
    ui = FakeUi({"lcd": 3, "screen": 0}, hardware.arduino)
    runner = Bringup(ui, hardware=hardware)
    runner.run()
    assert stage_results(runner) == {1: True, 2: True, 3: True, 4: True, 5: True}
    assert (runner.card_uid, runner.token_uid) == (CARD, TOKEN)
    assert hardware.uploads == ["lcd_test", "rfid_test", "attendance_firmware"]
    report = bringup.REPORT_FILE.read_text("utf-8")
    assert report.count("نجح على القطع الحقيقية") == 5 and "كل شيء يعمل" in report
    results = hardware.arduino.results()
    assert results[-1][2:4] == ["OK", "Bringup Test"]      # the reply reached the board


def test_unsoldered_reader_runs_the_probe_and_explains(qapp):
    hardware = FakeHardware({
        "lcd_test": ["LCD,1"],
        "rfid_test": READER_DEAD,
        "rfid_probe": ["P,9,20,20,FF,0"] * 5,
    })
    runner = Bringup(FakeUi({"lcd": 3}), hardware=hardware)
    runner.run()
    assert stage_results(runner) == {1: True, 2: True, 3: False}
    failure = runner.outcomes[-1].summary
    assert "0x00 أو 0xFF" in failure and "عائم" in failure
    assert hardware.uploads == ["lcd_test", "rfid_test", "rfid_probe", "attendance_firmware"]
    report = bringup.REPORT_FILE.read_text("utf-8")
    assert "4. البطاقة والميدالية: لم يُختبر" in report and "برنامج الحضور sim" in report


def test_missing_board_uploads_nothing():
    hardware = FakeHardware({}, ports=[])
    runner = Bringup(FakeUi(), hardware=hardware)
    runner.run()
    assert stage_results(runner) == {1: False}
    assert "وصّل كابل USB" in runner.outcomes[0].summary
    assert hardware.uploads == []


def test_wrong_chip_signature_fails_stage_one():
    runner = Bringup(FakeUi(), hardware=FakeHardware({}, signature=b"\x1e\x95\x14"))
    runner.run()
    assert stage_results(runner) == {1: False}


@pytest.mark.parametrize("answer, hint", [(0, "BLA"), (1, "المقاومة المتغيرة"), (2, "RS")])
def test_lcd_answers_point_at_the_right_wires(answer, hint):
    hardware = FakeHardware({"lcd_test": ["LCD,1"]})
    runner = Bringup(FakeUi({"lcd": answer}), hardware=hardware)
    runner.run()
    assert stage_results(runner) == {1: True, 2: False}
    assert hint in runner.outcomes[-1].summary
    assert hardware.uploads[-1] == "attendance_firmware"


def test_silent_lcd_sketch_is_not_judged_by_the_person():
    runner = Bringup(FakeUi(), hardware=FakeHardware({"lcd_test": []}))
    runner.run()
    assert stage_results(runner) == {1: True, 2: False}


def test_changing_uid_fails_the_card_stage():
    flicker = READER_OK + [f"C,{CARD}", "C,A1B2C3D5"] * 6
    hardware = FakeHardware({"lcd_test": ["LCD,1"], "rfid_test": flicker})
    runner = Bringup(FakeUi({"lcd": 3}), hardware=hardware)
    runner.run()
    assert stage_results(runner)[4] is False
    assert "يتغير" in runner.outcomes[-1].summary


def test_busy_port_is_explained(monkeypatch):
    hardware = FakeHardware({})

    def busy(port):
        raise board.BoardError("المنفذ COM3 مشغول. أغلق برنامج الحضور و Arduino IDE ثم أعد الفحص.")

    hardware.read_signature = busy
    runner = Bringup(FakeUi(), hardware=hardware)
    runner.run()
    assert "مشغول" in runner.outcomes[0].summary and hardware.uploads == []
