#include <IRremote.hpp>
constexpr uint8_t irPin = 4;

void setup() {
  Serial.begin(115200);
  IrReceiver.begin(irPin, DISABLE_LED_FEEDBACK);
}

void loop() {
  if (IrReceiver.decode()) {
    IrReceiver.printIRResultShort(&Serial);
    Serial.println();
    IrReceiver.resume();
  }
  delay(1);
}
