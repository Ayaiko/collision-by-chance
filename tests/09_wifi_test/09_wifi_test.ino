#include <WiFi.h>
#include <RoverConfig.h>

uint32_t nextAttempt = 0;
bool previouslyConnected = false;

void setup() {
  Serial.begin(115200);
  WiFi.mode(WIFI_STA);
  if (!rover::ssid[0]) Serial.println("Wi-Fi not configured; no connection attempted");
}

void loop() {
  bool connected = WiFi.status() == WL_CONNECTED;
  if (connected && !previouslyConnected)
    Serial.printf("Connected; IP=%s RSSI=%d dBm\n", WiFi.localIP().toString().c_str(), WiFi.RSSI());
  if (!connected && previouslyConnected) Serial.println("Wi-Fi disconnected");
  previouslyConnected = connected;
  if (rover::ssid[0] && !connected && int32_t(millis()-nextAttempt) >= 0) {
    nextAttempt = millis()+15000;
    WiFi.begin(rover::ssid, rover::wifiPassword);
  }
  delay(10);
}
