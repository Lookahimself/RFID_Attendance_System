/*
  RFID Smart Attendance System - Arduino UNO firmware

  LCD 1602 (4-bit):  RS=D2  E=D3  D4=D4  D5=D5  D6=D6  D7=D7   (RW to GND)
  RC522 (3.3 V):     SDA=D10  SCK=D13  MOSI=D11  each through a 3 x 1k divider (5 V -> 3.33 V)
                     MISO=D12 direct   RST tied to 3.3 V   IRQ not connected

  WARNING: never connect an RC522 input pin straight to an Arduino output.

  The PC owns the database. This sketch reads cards, shows messages and never
  claims that attendance was recorded unless the PC confirmed it.
*/
#include <LiquidCrystal.h>
#include <MFRC522.h>
#include <SPI.h>

#include "protocol.h"

const char FIRMWARE_VERSION[] = "1.1.0";
const uint8_t RFID_SS_PIN = 10;

const unsigned long PC_TIMEOUT_MS = 6000;      // no PING for this long = PC gone
const unsigned long REPLY_TIMEOUT_MS = 1500;   // wait before repeating a card
const uint8_t SEND_ATTEMPTS = 2;
const unsigned long RESULT_SHOW_MS = 2500;
const unsigned long SAME_CARD_IGNORE_MS = 3000;
const unsigned long HEALTH_CHECK_MS = 1000;
// MFRC522 datasheet 8.8.2: after SoftReset the oscillator restarts; the library allows 50 ms.
const unsigned long RESET_SETTLE_MS = 50;
const unsigned long LCD_REDRAW_MS = 5000;
const unsigned long LCD_REINIT_MS = 60000;

// Written by configureReader(). The reset value is 0x00, so reading it back proves that
// the chip answers over SPI *and* still holds our settings (a brown-out clears them).
const uint8_t TIMER_PRESCALER = 0xA9;
const uint8_t POWER_DOWN_BIT = 0x10;           // CommandReg bit 4

LiquidCrystal lcd(2, 3, 4, 5, 6, 7);
// RST is wired to 3.3 V, not to a pin: UNUSED_PIN makes PCD_Init() use the SoftReset
// command instead of pulsing a reset pin that does not exist.
MFRC522 reader(RFID_SS_PIN, MFRC522::UNUSED_PIN);
LineReader input;

char idleLine1[17] = "Scan your card";
char idleLine2[17] = "";
char shownLine1[17] = "";
char shownLine2[17] = "";
unsigned long lastRedrawMs = 0;
unsigned long lastLcdInitMs = 0;
bool lcdInitDue = false;

bool pcConnected = false;
unsigned long lastPcMs = 0;

bool readerOk = false;
uint8_t readerChip = 0;
bool readerResetting = false;
unsigned long lastHealthMs = 0;
unsigned long resetStartedMs = 0;

uint16_t sequence = 0;
bool awaitingReply = false;
uint8_t attempts = 0;
unsigned long sentMs = 0;
char pendingUid[21] = "";

char lastUid[21] = "";
unsigned long lastUidMs = 0;

bool showingMessage = false;
unsigned long messageUntilMs = 0;

// ---------------------------------------------------------------- display
void writeRow(uint8_t row, const char* text) {
  lcd.setCursor(0, row);
  uint8_t i = 0;
  for (; text[i] && i < 16; i++) lcd.write(text[i]);
  for (; i < 16; i++) lcd.write(' ');
}

// Redraws only what changed, which avoids flicker.
void show(const char* line1, const char* line2) {
  if (strncmp(line1, shownLine1, 16) != 0) {
    strncpy(shownLine1, line1, 16);
    writeRow(0, shownLine1);
  }
  if (strncmp(line2, shownLine2, 16) != 0) {
    strncpy(shownLine2, line2, 16);
    writeRow(1, shownLine2);
  }
}

// 0x01 never occurs in displayed text, so the next show() rewrites both rows.
void forgetShownText() {
  strcpy(shownLine1, "\x01");
  strcpy(shownLine2, "\x01");
}

void startLcd(unsigned long now) {
  lcd.begin(16, 2);
  forgetShownText();
  lastLcdInitMs = lastRedrawMs = now;
  lcdInitDue = false;
}

// The LCD header is not soldered: a glitch on E or D4-D7 can corrupt the text or put the
// controller out of 4-bit step. A redraw repairs the first, a new initialisation the second.
void serviceLcd(unsigned long now) {
  if (lcdInitDue || now - lastLcdInitMs >= LCD_REINIT_MS) {
    startLcd(now);
  } else if (now - lastRedrawMs >= LCD_REDRAW_MS) {
    lastRedrawMs = now;
    forgetShownText();
  }
}

void showFor(const char* line1, const char* line2, unsigned long durationMs) {
  show(line1, line2);
  showingMessage = true;
  messageUntilMs = millis() + durationMs;
}

void showWaiting() {
  if (!readerOk) show("RFID reader", "not responding");
  else if (!pcConnected) show("Waiting for PC", "Open the app");
  else show(idleLine1, idleLine2);
}

// ----------------------------------------------------------------- reader
// 0x91/0x92 genuine NXP, 0x88 FM17522, 0xB2, 0x12 and 0x82 clones (0x82 was verified on this
// owner's module: write/read-back of all 8 bits passed at two speeds). A floating MISO line
// returns arbitrary bytes, so anything else means "not connected".
bool knownChip(uint8_t version) {
  return version == 0x91 || version == 0x92 || version == 0x88 || version == 0xB2 ||
         version == 0x12 || version == 0x82;
}

// The register values of MFRC522::PCD_Init(), without its reset, which waits with delay().
void configureReader() {
  reader.PCD_WriteRegister(MFRC522::TxModeReg, 0x00);
  reader.PCD_WriteRegister(MFRC522::RxModeReg, 0x00);
  reader.PCD_WriteRegister(MFRC522::ModWidthReg, 0x26);
  reader.PCD_WriteRegister(MFRC522::TModeReg, 0x80);
  reader.PCD_WriteRegister(MFRC522::TPrescalerReg, TIMER_PRESCALER);
  reader.PCD_WriteRegister(MFRC522::TReloadRegH, 0x03);
  reader.PCD_WriteRegister(MFRC522::TReloadRegL, 0xE8);
  reader.PCD_WriteRegister(MFRC522::TxASKReg, 0x40);
  reader.PCD_WriteRegister(MFRC522::ModeReg, 0x3D);
  reader.PCD_AntennaOn();
}

void setReaderOk(bool ok) {
  if (ok && !readerOk) lcdInitDue = true;  // whatever upset the reader may have hit the LCD
  readerOk = ok;
}

void checkReader(unsigned long now) {
  readerChip = reader.PCD_ReadRegister(MFRC522::VersionReg);
  if (!knownChip(readerChip)) {
    setReaderOk(false);
    return;
  }
  if (reader.PCD_ReadRegister(MFRC522::TPrescalerReg) == TIMER_PRESCALER) {
    setReaderOk(true);
    return;
  }
  // The chip answers but lost its settings: reset it, configure it on a later pass.
  setReaderOk(false);
  reader.PCD_WriteRegister(MFRC522::CommandReg, MFRC522::PCD_SoftReset);
  readerResetting = true;
  resetStartedMs = now;
}

void serviceReader(unsigned long now) {
  if (readerResetting) {
    if (now - resetStartedMs < RESET_SETTLE_MS) return;
    readerResetting = false;
    // Still asleep: leave it, the next health check starts over.
    if (reader.PCD_ReadRegister(MFRC522::CommandReg) & POWER_DOWN_BIT) return;
    configureReader();
    checkReader(now);
  } else if (now - lastHealthMs >= HEALTH_CHECK_MS) {
    lastHealthMs = now;
    checkReader(now);
  }
}

void sendCard() {
  char body[40];
  snprintf(body, sizeof(body), "CARD,%u,%s", sequence, pendingUid);
  sendMessage(body);
  sentMs = millis();
  attempts++;
}

void pollReader() {
  if (!reader.PICC_IsNewCardPresent() || !reader.PICC_ReadCardSerial()) return;

  char uid[21];
  uint8_t size = min(reader.uid.size, static_cast<byte>(10));
  for (uint8_t i = 0; i < size; i++) snprintf(uid + 2 * i, 3, "%02X", reader.uid.uidByte[i]);
  uid[2 * size] = '\0';
  reader.PICC_HaltA();
  reader.PCD_StopCrypto1();

  bool repeated = strcmp(uid, lastUid) == 0 && millis() - lastUidMs < SAME_CARD_IGNORE_MS;
  strcpy(lastUid, uid);
  lastUidMs = millis();
  if (repeated) return;

  if (!pcConnected) {
    showFor("PC not connected", "Not recorded", RESULT_SHOW_MS);
    lastUid[0] = '\0';  // allow an immediate retry
    return;
  }
  strcpy(pendingUid, uid);
  sequence++;
  attempts = 0;
  awaitingReply = true;
  show("Card read", "Please wait...");
  sendCard();
}

// ----------------------------------------------------------------- serial
void sendStatus(const char* kind) {
  char body[48];
  snprintf(body, sizeof(body), "%s,RFIDATT,%s,%d,%02X", kind, FIRMWARE_VERSION,
           readerOk ? 1 : 0, readerChip);
  sendMessage(body);
}

void handleLine(char* line) {
  char* fields[6];
  uint8_t count = parseMessage(line, fields, 6);
  if (count == 0) return;
  lastPcMs = millis();

  if (strcmp(fields[0], "BYE") == 0) {
    pcConnected = false;
    return;
  }
  pcConnected = true;

  if (strcmp(fields[0], "PING") == 0) {
    sendStatus("PONG");
  } else if (strcmp(fields[0], "IDLE") == 0 && count == 3) {
    strncpy(idleLine1, fields[1], 16);
    strncpy(idleLine2, fields[2], 16);
  } else if (strcmp(fields[0], "RESULT") == 0 && count == 5) {
    if (awaitingReply && static_cast<uint16_t>(strtoul(fields[1], nullptr, 10)) == sequence) {
      awaitingReply = false;
      showFor(fields[3], fields[4], RESULT_SHOW_MS);
    }
  }
}

void waitForReply(unsigned long now) {
  if (now - sentMs <= REPLY_TIMEOUT_MS) return;
  if (attempts < SEND_ATTEMPTS && pcConnected) {
    sendCard();  // same sequence number, so the PC cannot record it twice
  } else {
    awaitingReply = false;
    lastUid[0] = '\0';
    showFor("No reply from PC", "Check the app", RESULT_SHOW_MS);
  }
}

// ------------------------------------------------------------------- main
void setup() {
  Serial.begin(115200);
  SPI.begin();
  reader.PCD_Init();  // blocks up to 150 ms; acceptable once, before the loop starts
  checkReader(millis());
  startLcd(millis());
  sendStatus("HELLO");
}

void loop() {
  while (Serial.available() > 0) {
    if (input.feed(static_cast<char>(Serial.read()))) handleLine(input.text());
  }
  unsigned long now = millis();

  if (pcConnected && now - lastPcMs > PC_TIMEOUT_MS) pcConnected = false;

  if (awaitingReply) {
    waitForReply(now);
    return;
  }

  serviceReader(now);

  if (showingMessage && static_cast<long>(now - messageUntilMs) >= 0) showingMessage = false;

  if (!showingMessage) {
    serviceLcd(now);
    showWaiting();
    if (readerOk) pollReader();
  }
}
