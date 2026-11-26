#include <Wire.h>
#include <Adafruit_VL53L0X.h>

Adafruit_VL53L0X tof;
bool ready = false;
void setup() {
  Serial.begin(115200);
  Wire.begin(6, 7, 100000);
  Wire.setTimeOut(30);
}

void loop() {
  if (!ready) {
    ready = tof.begin(0x29, false, &Wire);
    if (!ready) {
      Serial.println("VL53L0X init failed at 0x29");
      delay(1500);
      return;
    }
  }
  VL53L0X_RangingMeasurementData_t reading{};
  auto result = tof.rangingTest(&reading, false);
  if (result == 0 && reading.RangeStatus == 0)
    Serial.printf("valid=true distance_mm=%u\n", reading.RangeMilliMeter);
  else
    Serial.printf("valid=false driver=%d range_status=%u\n", int(result), reading.RangeStatus);
  if (result != 0) ready = false;
  delay(200);
}
