# Project audit

Scope: every file under `Arduino_Firmware`, `Desktop_App`, `Tests` and `Documentation`, read
against the hardware ground truth (LCD 4-bit on D2-D7; RC522 on D10/D11/D13 through 3 x 1 k
dividers, MISO on D12, RST tied to 3.3 V, reader headers not soldered yet).

Baseline before any change: 72 tests pass in 4.8 s; board answers on COM3 (CH340 1A86:7523).

Severity: **H** = can produce a wrong record, a false "working" status, or misleads the owner;
**M** = wrong or unhelpful behaviour in a state the owner will meet; **L** = quality.

## Findings

| # | Sev | Area | Finding | Fix |
|---|---|---|---|---|
| 1 | H | Firmware | Reader health accepts any `VersionReg` except `0x00`/`0xFF`. A floating MISO line on the unsoldered header can return any byte (for example `0x7F`), which is then reported as "reader ok". | Accept only known chip versions **and** require the reader to hold the configuration we wrote (`TPrescalerReg == 0xA9`). The second check also catches a reader that silently reset. |
| 2 | H | Firmware | While the reader is missing, `PCD_Init()` runs every 3 s; its soft reset calls `delay(50)` up to three times, freezing the loop for 150 ms (serial input unread, LCD frozen). | Non-blocking reader state machine: probe the version first (cheap), issue the soft reset, configure on a later loop pass once the chip is awake. No `delay()` in the main path. |
| 3 | H | Desktop | The reply cache `(seq, uid) -> RESULT` never expires. If the board resets and its `HELLO` is lost, a new card that reuses a cached `(seq, uid)` gets the **old** "Present" reply and nothing is recorded. | Cached replies are only replayed for 10 s (the firmware retries within 3 s). Regression test added. |
| 4 | H | Desktop | Excel export writes the target directly. A failure mid-write leaves a corrupt file and destroys the previous report of the same name. | Write to a temporary file in the same folder, then `os.replace`. A locked target (open in Excel) leaves the old file intact and no temporary file behind. |
| 5 | H | Desktop | Demo-mode exports go to the real `Exports` folder and the workbook is not marked, so demo data can be mistaken for real attendance. | Demo exports go to `Exports\Demo`; every sheet of a demo workbook carries a "بيانات تجريبية" banner and the file name starts with `DEMO_`. |
| 6 | H | Docs | `WIRING_AR.md` describes the staged build (5 V wire left unplugged, temporary sense wires on A0-A3, divider hole maps, resistor measurement). None of it matches the final wiring; following it today would ask the owner to move wires. | Rewritten around the final wiring: pin table, divider explanation, soldering checklists, troubleshooting keyed to `VersionReg` and the LCD symptoms. |
| 7 | M | Firmware | The LCD is initialised once. `show()` redraws only changed text, so a glitch on an unsoldered LCD line leaves garbage or a blank screen until reset. | Full redraw every 5 s (cheap, no delays) and a full re-initialisation when the reader recovers and once a minute while idle. |
| 8 | M | Firmware | `lcd_test` alternates text with two rows of full blocks and prints a personal name. Full blocks are exactly the symptom "squares in row 1" that the bring-up question asks about. | Steady neutral text (`LCD TEST OK` + counter), re-initialised every 3 s, heartbeat on serial. |
| 9 | M | Firmware | `rfid_test` halts a card after reading it, so a card held still is read once; UID stability cannot be measured. | Uses WUPA so a held card is re-read every 300 ms; prints a ready line. |
| 10 | M | Desktop | A saved port that no longer exists produces "close Arduino IDE", which is the wrong advice. "No Arduino found" and "database error" messages give no next action. | Each connection state has its own Arabic message with one next action. |
| 11 | M | Desktop | "Reader not responding" (today's real state) only says "check the wiring". Scanning a card in the student form then waits 30 s for a reader that cannot read. | The reader code is explained (`00`/`FF` = contact or soldering) with the bring-up tool as next action; the student form says to type the UID instead. |
| 12 | M | Tools | Bring-up needs five separate commands built for the staged wiring (`resistor`, `level` need temporary wires). There is no single guided path for after soldering. | New `Desktop_App/tools/bringup.py` (+ `فحص القطع` shortcut / `Hardware_Check.bat`): six ordered stages, stops at the first failure, Arabic explanations, timeouts everywhere, always leaves the attendance firmware on the board. |
| 13 | M | Tools | `hardware_check.py`, `resistor_check`, `level_check`, `lcd_probe`, `dividers_map.svg`, `make_divider_map.py` belong to the finished staged build. | Moved to `Archive/staged_build/`; removed in the 1.2.0 pass (kept in the Desktop snapshot). |
| 14 | L | Protocol | `protocol.h` and `protocol.py` agree today but nothing enforces it. | Tests read `LINE_CAPACITY` and the message formats from the firmware source, and decode a line captured from the real board. |
| 15 | L | Desktop | Empty tables show nothing; no keyboard shortcuts for the pages; dead variable in `DashboardPage.refresh`; `assert` used as a check in `demo_data.seed`. | Empty-state text in tables, `Ctrl+1`-`Ctrl+5`, dead code removed. |
| 16 | L | Excel | The summary table has no totals row; workbook has no title metadata. | Totals row and document properties added; verified by reading the file back. |
| 17 | L | Docs | README and user guide point at `hardware_check.py`, miss the bring-up tool and the project status. | Updated; one "حالة المشروع" table separates verified from not verified. |
| 18 | M | Desktop | Found while testing the bring-up smoke test: the device thread's last "disconnected" status is queued and can arrive after `store.close()`, raising "Cannot operate on a closed database" on exit. | `Controller.stop()` sets a flag; status, reset and card events after it are ignored. Regression test added. |
| 19 | L | Desktop | The "add student" button starts with a full-width plus (U+FF0B) that the interface font does not contain; it can render as an empty box. | Plain `+`. Found in the off-screen screenshots. |

## Interface redesign (application 1.2.0, 2026-12-07)

The 1.1 interface was a generic template: indigo-to-violet gradients on every button, ring
and avatar, a dark gradient sidebar, four identical stat cards with icon badges, and pulsing
motion in several places at once. It looked like any other dashboard and said nothing
about the device it drives.

| Area | Change |
|---|---|
| Palette | One pine-green accent (`#0D6B52`) on cool paper (`#EDF0EC`); amber, brick and steel only for status. No gradients anywhere. Dark mode uses dark text on the brighter accent for contrast. |
| Type | Segoe UI for Arabic text; Bahnschrift for every count, time and card number, like an instrument readout. |
| Dashboard | Built around `ui/lcd.py`: a dot-for-dot replica of the 16x2 LCD (classic 5x7 character set) that shows exactly the two lines the device shows, including the 2.5 s reply and the "RFID reader / not responding" text; unlit when no board is connected. The session panel replaces the ring and the four stat cards with three figures and a tally, one mark per student. The register list sits in its own column; below 1000 px the columns stack. |
| Structure | Flat panels with hairline borders, radius 12 for panels and 8 for controls; selection and the active page are marked by a bar on the reading-start edge. Light sidebar. Initials use muted flat tints. |
| Motion | Kept only where it answers an action (page fade, sliding page marker, count-up) and one ambient pulse for an open session. |
| Copy | Labels that started with a Latin word ("Arduino متصل") were laid out left-to-right by the bidi algorithm; they now start with an Arabic word. Removed spaced em-dash and middle-dot chains. |
| Tests | LCD character table, the dashboard mirroring the device text in each state, the tally. 91 tests. |
| Files | Removed `Archive/` (staged-build tools, superseded since the board was soldered), demo database and demo backups (regenerated on demand), caches. A snapshot of the project before this pass is on the Desktop (`Arduino RFID\RFID_snapshot_before_redesign_2026-12-07.zip`). |

## Reviewed with no change needed

- **Threads.** `DeviceLink` runs only in `DeviceThread`; it talks to the interface through queued
  signals and a `queue.Queue`. Database work happens only on the GUI thread. Stop flags are plain
  attributes read under the GIL; `stop()` waits up to 3 s and the loop sends `BYE` on exit.
- **Database.** WAL, `synchronous=FULL`, foreign keys, 5 s busy timeout, `BEGIN IMMEDIATE`
  transactions, unique indexes for card UID, student number, one open session and one attendance
  row per student per session. A scan is committed before the reply is sent.
- **Backups.** Daily startup backup (verified by `backup_once_today` tests), backup on session
  close and before restore/delete, rotation of automatic copies only.
- **Migrations.** Schema version 1 with a "newer than this program" guard. No migration exists
  yet; when one is needed it belongs in `AttendanceStore.migrate()` keyed on `user_version`.
- **Firmware memory and timing.** Fixed buffers, no `String`, bounded `snprintf`; the LCD
  never says a card was recorded unless the PC confirmed it.

## Decisions

- **Version `0x12`.** Accepted as a working clone (the MFRC522 library itself labels it
  "counterfeit"); it must still pass the configuration read-back, so line noise cannot pass.
  The bring-up report names it as a clone so the owner knows.
- **LCD re-initialisation** blocks for about 60 ms inside `LiquidCrystal::begin()`. It runs only
  on a reader recovery and once a minute while nothing is pending, never while a card reply is
  awaited; a lost serial byte is recovered by the existing retry with the same sequence number.
- **No ruff in the venv** and no downloads allowed without asking: formatting matches the
  existing style by hand.
- **Bring-up smoke test** uses a temporary database, so test students never reach the real data.
