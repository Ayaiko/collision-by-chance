constexpr uint8_t obstaclePin = 3;
void setup() {
  Serial.begin(115200);
  pinMode(obstaclePin, INPUT);
}

void loop() {
  Serial.printf("KY-032 OUT=%d (compare clear path with nearby target)\n",
                digitalRead(obstaclePin));
  delay(200);
}
