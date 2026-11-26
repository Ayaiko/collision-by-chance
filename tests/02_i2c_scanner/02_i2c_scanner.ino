#include <Wire.h>

void setup() {
  Serial.begin(115200);
  Wire.begin(6, 7, 100000);
  Wire.setTimeOut(30);
}

void loop() {
  unsigned found = 0, errors = 0;
  for (uint8_t address = 1; address <= 126; ++address) {
    Wire.beginTransmission(address);
    uint8_t status = Wire.endTransmission();
    if (status == 0) {
      Serial.printf("ACK 0x%02X\n", address);
      ++found;
    } else if (status != 2) {
      Serial.printf("Bus error %u at 0x%02X\n", status, address);
      ++errors;
    }
  }
  Serial.printf("Scan complete: %u ACK, %u bus errors\n", found, errors);
  delay(2500);
}
