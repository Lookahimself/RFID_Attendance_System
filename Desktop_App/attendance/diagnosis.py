"""What the RC522 version byte means, for the status display and the bring-up tool.

The firmware reports the raw byte it read from ``VersionReg``. Only a few values come
from a working chip; a line that is not connected reads ``00`` or ``FF``, and a line
that touches only now and then returns arbitrary bytes.
"""

from __future__ import annotations

KNOWN_CHIPS = {
    "91": "MFRC522 v1.0",
    "92": "MFRC522 v2.0",
    "88": "FM17522",
    "B2": "MFRC522 compatible",
    "12": "MFRC522 clone",
    "82": "MFRC522 clone",
}
CLONES = {"12", "82"}
NO_CONTACT = {"00", "FF"}


def normalize_chip(code: str) -> str:
    return code.strip().upper().zfill(2)


def chip_name(code: str) -> str | None:
    return KNOWN_CHIPS.get(normalize_chip(code))


def reader_problem(code: str) -> str:
    """Arabic explanation and next step for a reader the firmware reports as not working."""
    code = normalize_chip(code)
    if code in NO_CONTACT:
        return (
            f"قارئ البطاقات لا يرد (الرمز {code}). السبب المعتاد: أطراف القارئ غير ملحومة "
            "أو لا تلامس جيداً. بعد اللحام شغّل «فحص القطع»."
        )
    if code in KNOWN_CHIPS:
        return (
            f"القارئ يرد (الرمز {code}) لكنه يعيد التهيئة الآن. انتظر بضع ثوانٍ؛ "
            "إن بقيت الرسالة فافصل كابل USB ثم أعد توصيله."
        )
    return (
        f"قراءة غير مفهومة من القارئ (الرمز {code}): التلامس متقطع. "
        "بعد اللحام شغّل «فحص القطع»."
    )
