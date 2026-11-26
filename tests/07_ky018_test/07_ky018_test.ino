constexpr uint8_t lightPin = 0;
void setup() {
  Serial.begin(115200);
  analogReadResolution(12);
}

void loop() {
  Serial.printf("KY-018 adc_raw=%d\n", analogRead(lightPin));
  delay(250);
}
