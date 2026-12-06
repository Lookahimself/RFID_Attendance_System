"""Serial protocol and connection handling against the virtual Arduino."""

import re
from pathlib import Path

import pytest

from attendance import protocol
from attendance.device import DeviceLink
from attendance.simulator import VirtualArduino


def test_encode_decode_roundtrip():
    line = protocol.encode("CARD", 7, "DEADBEEF")
    assert line.endswith(b"\n")
    assert protocol.decode(line) == ["CARD", "7", "DEADBEEF"]
    assert protocol.decode(protocol.encode("IDLE", "a", "")) == ["IDLE", "a", ""]


def test_known_checksum_matches_firmware_algorithm():
    assert protocol.encode("PING") == b"$PING*10\n"


@pytest.mark.parametrize("noise", [
    b"", b"CARD,1,AA", b"$CARD,1,AA", b"$CARD,1,AA*00", b"$CARD,1,AA*ZZ", b"\xff\xfe", b"$*00",
])
def test_corrupted_lines_are_discarded(noise):
    assert protocol.decode(noise) is None


def test_leading_garbage_is_skipped():
    assert protocol.decode(b"\x00xx$broken" + protocol.encode("PING")) == ["PING"]


def test_reserved_characters_and_length_rejected():
    with pytest.raises(ValueError):
        protocol.encode("IDLE", "a*b", "")
    with pytest.raises(ValueError):
        protocol.encode("IDLE", "x" * 100, "")
    assert protocol.lcd_text("أحمد A,b*c$ " + "z" * 30) == " Abc zzzzzzzzzzz"


def test_lines_are_assembled_from_fragments():
    assembler = protocol.LineAssembler()
    assert assembler.feed(b"$PI") == []
    assert assembler.feed(b"NG*10\n$PING*10\n$P") == [b"$PING*10", b"$PING*10"]
    assert assembler.feed(b"x" * 1000 + b"\n$PING*10\n")[-1] == b"$PING*10"


class Harness:
    def __init__(self, **options):
        self.now = 100.0
        self.arduino = VirtualArduino()
        self.statuses, self.cards, self.resets = [], [], 0
        self.link = DeviceLink(
            on_status=self.statuses.append,
            on_card=lambda seq, uid: self.cards.append((seq, uid)),
            on_reset=self._reset,
            ports=self.arduino.ports,
            opener=self.arduino.open,
            clock=lambda: self.now,
            **options,
        )

    def _reset(self):
        self.resets += 1

    def run(self, seconds):
        for _ in range(int(seconds * 10)):
            self.now += 0.1
            self.link.step()

    @property
    def state(self):
        return self.link.status.state


def test_connect_and_receive_cards():
    h = Harness()
    h.run(1)
    assert h.state == "connected" and h.link.status.reader_ok and h.resets == 1
    h.arduino.tap("DEADBEEF")
    h.run(0.2)
    assert h.cards == [(1, "DEADBEEF")]


def test_unplug_and_reconnect():
    h = Harness()
    h.run(1)
    h.arduino.plugged = False
    h.run(0.5)
    assert h.state != "connected"
    assert h.link.status.problem
    h.link.send(protocol.encode("IDLE", "a", "b"))   # dropped, not queued for later
    h.run(5)
    h.arduino.plugged = True
    h.run(3)
    assert h.state == "connected"
    assert h.link.outgoing.empty()


def test_silent_device_times_out():
    h = Harness()
    h.run(1)
    h.arduino.responsive = False
    h.run(8)
    assert any(s.problem for s in h.statuses)


def test_wrong_device_on_the_port_is_never_reported_connected():
    h = Harness()

    class Mute:
        def read(self):
            return b"hello from something else\n"

        def write(self, data):
            pass

        def close(self):
            pass

    h.link.opener = lambda port: Mute()
    h.run(20)
    assert all(s.state != "connected" for s in h.statuses)


def test_busy_port_is_reported_and_retried():
    h = Harness()

    def busy(port):
        raise OSError("Access is denied")

    h.link.opener = busy
    h.run(3)
    assert "SIM" in h.link.status.problem
    h.link.opener = h.arduino.open
    h.run(3)
    assert h.state == "connected"


def test_reader_failure_is_reported():
    h = Harness()
    h.run(1)
    h.arduino.reader_ok = False
    h.run(3)
    assert h.link.status.reader_ok is False and h.state == "connected"


def test_saved_port_that_disappeared_is_named():
    h = Harness(present=lambda: {"SIM"})
    h.link.preferred_port = "COM9"
    h.run(2)
    assert h.state == "searching"
    assert "COM9" in h.link.status.problem and "تلقائي" in h.link.status.problem


def test_no_board_message_says_what_to_do():
    h = Harness()
    h.arduino.plugged = False
    h.run(2)
    assert "وصّل كابل USB" in h.link.status.problem


# ------------------------------------------------ firmware and PC in lockstep
FIRMWARE = Path(__file__).resolve().parent.parent / "Arduino_Firmware" / "attendance_firmware"


def test_firmware_line_buffer_holds_the_longest_pc_line():
    header = (FIRMWARE / "protocol.h").read_text("utf-8")
    capacity = int(re.search(r"LINE_CAPACITY = (\d+);", header).group(1))
    assert protocol.MAX_LINE <= capacity - 1     # one byte for the terminating zero


def test_firmware_messages_match_the_documented_formats():
    source = (FIRMWARE / "attendance_firmware.ino").read_text("utf-8")
    assert '"%s,RFIDATT,%s,%d,%02X"' in source and protocol.DEVICE_ID == "RFIDATT"
    assert '"CARD,%u,%s"' in source
    # The firmware accepts exactly the field counts the PC sends.
    assert 'strcmp(fields[0], "IDLE") == 0 && count == 3' in source
    assert len(protocol.decode(protocol.encode("IDLE", "a", "b"))) == 3
    assert 'strcmp(fields[0], "RESULT") == 0 && count == 5' in source
    assert len(protocol.decode(protocol.encode("RESULT", 1, "OK", "a", "b"))) == 5


def test_longest_reply_fits_the_line_limit():
    longest = protocol.encode("RESULT", 65535, "NOSESSION", "x" * 16, "y" * 16)
    assert len(longest) <= protocol.MAX_LINE


def test_line_captured_from_the_real_board_decodes():
    # Firmware 1.1.0 on the UNO (COM3), reader not soldered, 2026-12-06.
    real = b"$HELLO,RFIDATT,1.1.0,0,00*1A\r"
    assert protocol.decode(real) == ["HELLO", "RFIDATT", "1.1.0", "0", "00"]
    assert protocol.encode("HELLO", "RFIDATT", "1.1.0", 0, "00") == real.rstrip(b"\r") + b"\n"