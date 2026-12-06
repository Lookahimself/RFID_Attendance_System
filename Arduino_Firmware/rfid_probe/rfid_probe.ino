/*
  RC522 wiring probe. Bit-bangs SPI slowly (no library) to locate a fault.
  SS=D10  MOSI=D11  MISO=D12  SCK=D13  (CS_, MOSI, SCK through dividers)

  Once a second prints   P,<A>,<B>,<C>,<version hex>,<ok of 10 reads>
    A = MISO high-samples of 20, SS high, no pull-up   (floating line: random)
    B = MISO high-samples of 20, SS high, pull-up      (expect 20)
    C = MISO high-samples of 20, SS LOW,  pull-up
        0..few  -> the reader is driving MISO low: power, SS and MISO contacts are OK
        20      -> the reader is NOT answering: no power, or SS/MISO contact is open
*/
const uint8_t CS_ = 10, MOSI_ = 11, MISO_ = 12, SCK_ = 13;

uint8_t transfer(uint8_t out) {
  uint8_t in = 0;
  for (int8_t bit = 7; bit >= 0; bit--) {
    digitalWrite(MOSI_, (out >> bit) & 1);
    delayMicroseconds(20);
    digitalWrite(SCK_, HIGH);
    delayMicroseconds(20);
    in = (in << 1) | digitalRead(MISO_);
    digitalWrite(SCK_, LOW);
  }
  return in;
}

uint8_t readRegister(uint8_t reg) {
  digitalWrite(CS_, LOW);
  delayMicroseconds(50);
  transfer(((reg << 1) & 0x7E) | 0x80);
  uint8_t v = transfer(0x00);
  digitalWrite(CS_, HIGH);
  delayMicroseconds(50);
  return v;
}

uint8_t highSamples() {
  uint8_t n = 0;
  for (uint8_t i = 0; i < 20; i++) { n += digitalRead(MISO_); delayMicroseconds(50); }
  return n;
}

void setup() {
  Serial.begin(115200);
  pinMode(CS_, OUTPUT);   digitalWrite(CS_, HIGH);
  pinMode(MOSI_, OUTPUT); digitalWrite(MOSI_, LOW);
  pinMode(SCK_, OUTPUT);  digitalWrite(SCK_, LOW);
}

void loop() {
  digitalWrite(CS_, HIGH);
  pinMode(MISO_, INPUT);
  delay(5);
  uint8_t a = highSamples();
  pinMode(MISO_, INPUT_PULLUP);
  delay(5);
  uint8_t b = highSamples();
  digitalWrite(CS_, LOW);
  delayMicroseconds(200);
  uint8_t c = highSamples();
  digitalWrite(CS_, HIGH);

  pinMode(MISO_, INPUT);
  uint8_t version = 0, good = 0;
  for (uint8_t i = 0; i < 10; i++) {
    uint8_t v = readRegister(0x37);
    if (v == 0x91 || v == 0x92 || v == 0x88 || v == 0xB2 || v == 0x12 || v == 0x82) { good++; version = v; }
    else if (!good) version = v;
  }
  Serial.print(F("P,")); Serial.print(a);
  Serial.print(','); Serial.print(b);
  Serial.print(','); Serial.print(c);
  Serial.print(','); Serial.print(version, HEX);
  Serial.print(','); Serial.println(good);
  delay(700);
}

