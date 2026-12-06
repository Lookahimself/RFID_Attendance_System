// Serial protocol shared with the PC application (see attendance/protocol.py).
// One message per line:  $FIELD,FIELD,...*HH\n   HH = XOR of the bytes between $ and *
#pragma once
#include <Arduino.h>

const uint8_t LINE_CAPACITY = 84;

// Collects bytes into one line without ever blocking.
class LineReader {
 public:
  // Returns true when a complete line is available in text().
  bool feed(char c) {
    if (c == '\n') {
      bool complete = !overflow_ && length_ > 0;
      buffer_[length_] = '\0';
      length_ = 0;
      overflow_ = false;
      return complete;
    }
    if (c == '\r') return false;
    if (length_ >= LINE_CAPACITY - 1) {
      overflow_ = true;  // drop the whole oversized line
      return false;
    }
    buffer_[length_++] = c;
    return false;
  }
  char* text() { return buffer_; }

 private:
  char buffer_[LINE_CAPACITY];
  uint8_t length_ = 0;
  bool overflow_ = false;
};

inline int8_t hexValue(char c) {
  if (c >= '0' && c <= '9') return c - '0';
  if (c >= 'A' && c <= 'F') return c - 'A' + 10;
  if (c >= 'a' && c <= 'f') return c - 'a' + 10;
  return -1;
}

// Verifies the checksum and splits the line in place, keeping empty fields.
// Returns the number of fields, or 0 if the line is not valid.
inline uint8_t parseMessage(char* line, char* fields[], uint8_t maxFields) {
  char* start = strrchr(line, '$');
  if (!start) return 0;
  start++;
  char* star = strrchr(start, '*');
  if (!star || strlen(star) != 3) return 0;
  int8_t high = hexValue(star[1]);
  int8_t low = hexValue(star[2]);
  if (high < 0 || low < 0) return 0;
  uint8_t sum = 0;
  for (char* p = start; p < star; p++) sum ^= static_cast<uint8_t>(*p);
  if (sum != static_cast<uint8_t>((high << 4) | low)) return 0;
  *star = '\0';

  uint8_t count = 0;
  fields[count++] = start;
  for (char* p = start; *p; p++) {
    if (*p == ',') {
      *p = '\0';
      if (count == maxFields) return 0;
      fields[count++] = p + 1;
    }
  }
  return count;
}

// Sends "$body*HH\n".
inline void sendMessage(const char* body) {
  uint8_t sum = 0;
  for (const char* p = body; *p; p++) sum ^= static_cast<uint8_t>(*p);
  Serial.print('$');
  Serial.print(body);
  Serial.print('*');
  if (sum < 16) Serial.print('0');
  Serial.println(sum, HEX);
}
