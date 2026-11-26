#include <Wire.h>
#include <Adafruit_BMP280.h>
#include <math.h>

Adafruit_BMP280 bmp(&Wire);
bool ready = false;
void setup() {
  Serial.begin(115200);
  Wire.begin(6, 7, 100000);
  Wire.setTimeOut(30);
}

void loop() {
  if (!ready) {
    uint8_t address = 0x76;
    if (!bmp.begin(address)) {
      address = 0x77;
      if (!bmp.begin(address)) {
        Serial.println("BMP280 init failed at both addresses");
        delay(1500);
        return;
      }
    }
    Serial.printf("BMP280 at 0x%02X\n", address);
    ready = true;
  }
  float pa = bmp.readPressure(), c = bmp.readTemperature();
  if (isfinite(pa) && pa >= 30000 && pa <= 110000 && isfinite(c) && c >= -40 && c <= 85)
    Serial.printf("pressure_pa=%.1f temperature_c=%.2f\n", pa, c);
  else {
    Serial.println("Invalid BMP280 sample");
    ready = false;
  }
  delay(500);
}
