/*
  RC522-only test and contact stability meter, used by Desktop_App/tools/bringup.py.

  SDA=D10, SCK=D13, MOSI=D11 each THROUGH A DIVIDER;  MISO=D12;  RST tied to 3.3 V.

  Prints  READY,RFIDTEST          once after start
          V,<chip hex>,<good>     once a second; <good> = write/read-back cycles that
                                  succeeded out of 100 (100 = solid connection)
          C,<uid hex>             for a card in the field, every 300 ms while it stays
*/
#include <MFRC522.h>
#include <SPI.h>

const unsigned long REPORT_MS = 1000;
const unsigned long CARD_REPEAT_MS = 300;

// RST is wired to 3.3 V: UNUSED_PIN makes PCD_Init() use the SoftReset command.
MFRC522 reader(10, MFRC522::UNUSED_PIN);
unsigned long lastReport = 0;
unsigned long lastCard = 0;

uint8_t stability() {
  uint8_t good = 0;
  for (uint8_t i = 0; i < 100; i++) {
    uint8_t pattern = i * 37 + 11;
    reader.PCD_WriteRegister(MFRC522::TReloadRegL, pattern);
    if (reader.PCD_ReadRegister(MFRC522::TReloadRegL) == pattern) good++;
  }
  reader.PCD_WriteRegister(MFRC522::TReloadRegL, 0xE8);  // library default
  return good;
}

// WUPA also wakes a card that was halted after its last read, so a card held
// still is read again and the PC can check that its UID does not change.
bool cardInField() {
  byte atqa[2];
  byte size = sizeof(atqa);
  MFRC522::StatusCode status = reader.PICC_WakeupA(atqa, &size);
  return status == MFRC522::STATUS_OK || status == MFRC522::STATUS_COLLISION;
}

void printCard() {
  Serial.print(F("C,"));
  for (byte i = 0; i < reader.uid.size; i++) {
    if (reader.uid.uidByte[i] < 16) Serial.print('0');
    Serial.print(reader.uid.uidByte[i], HEX);
  }
  Serial.println();
}

void setup() {
  Serial.begin(115200);
  SPI.begin();
  reader.PCD_Init();
  Serial.println(F("READY,RFIDTEST"));
}

void loop() {
  if (millis() - lastReport >= REPORT_MS) {
    lastReport = millis();
    uint8_t chip = reader.PCD_ReadRegister(MFRC522::VersionReg);
    uint8_t good = stability();
    Serial.print(F("V,"));
    if (chip < 16) Serial.print('0');
    Serial.print(chip, HEX);
    Serial.print(',');
    Serial.println(good);
    if (good < 100) reader.PCD_Init();  // recover after a contact drop
  }

  if (millis() - lastCard >= CARD_REPEAT_MS && cardInField() && reader.PICC_ReadCardSerial()) {
    lastCard = millis();
    printCard();
    reader.PICC_HaltA();
    reader.PCD_StopCrypto1();
  }
}
