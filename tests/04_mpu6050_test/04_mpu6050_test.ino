#include <Wire.h>
#include <Adafruit_MPU6050.h>

Adafruit_MPU6050 imu;
bool ready = false;
void setup() {
  Serial.begin(115200);
  Wire.begin(6, 7, 100000);
  Wire.setTimeOut(30);
}

void loop() {
  if (!ready) {
    uint8_t address = 0x68;
    if (!imu.begin(address, &Wire)) {
      address = 0x69;
      if (!imu.begin(address, &Wire)) {
        Serial.println("MPU6050 init failed at both addresses");
        delay(1500);
        return;
      }
    }
    Serial.printf("MPU6050 at 0x%02X\n", address);
    ready = true;
  }
  sensors_event_t a{}, g{}, temp{};
  if (imu.getEvent(&a, &g, &temp))
    Serial.printf("acc_mps2=%.2f,%.2f,%.2f gyro_rad_s=%.3f,%.3f,%.3f\n",
                  a.acceleration.x, a.acceleration.y, a.acceleration.z,
                  g.gyro.x, g.gyro.y, g.gyro.z);
  else {
    Serial.println("MPU6050 read failed");
    ready = false;
  }
  delay(200);
}
