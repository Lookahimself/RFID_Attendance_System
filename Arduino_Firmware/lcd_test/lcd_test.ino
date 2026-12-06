/*
  LCD-only test, used by Desktop_App/tools/bringup.py.
  RS=D2  E=D3  D4..D7=D4..D7  (RW to GND)

  Shows steady text with a counter. The display is initialised again on every cycle,
  so with a loose pin it recovers as soon as contact returns. Prints LCD,<cycle> so the
  PC knows the sketch is running. Nothing on pins D8-D13 is driven.
*/
#include <LiquidCrystal.h>

LiquidCrystal lcd(2, 3, 4, 5, 6, 7);
unsigned int cycle = 0;

void setup() {
  Serial.begin(115200);
}

void loop() {
  cycle++;
  lcd.begin(16, 2);
  lcd.print(F("LCD TEST OK"));
  lcd.setCursor(0, 1);
  lcd.print(F("0123456789 #"));
  lcd.print(cycle % 10000);
  Serial.print(F("LCD,"));
  Serial.println(cycle);
  delay(3000);
}
