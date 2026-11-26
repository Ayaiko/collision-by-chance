#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <RoverConfig.h>
#include <esp_system.h>
#include <time.h>

WiFiClient transport;
PubSubClient mqtt(transport);
constexpr char commandTopic[] = "rover/control/command";
constexpr char statusTopic[] = "rover/control/status";
char clientId[24], bootId[12], willMessage[128];
uint32_t sequence = 0;
uint32_t nextWifi = 0;
bool timeRequested = false;

bool publishJson(const char *topic, JsonDocument &message, bool retain = false) {
  message["node"] = clientId;
  message["boot"] = bootId;
  message["seq"] = ++sequence;
  message["uptime_ms"] = millis();
  char payload[500];
  if (measureJson(message) >= sizeof(payload)) return false;
  size_t length = serializeJson(message, payload, sizeof(payload));
  return mqtt.publish(topic, reinterpret_cast<const uint8_t *>(payload), length, retain);
}

void commandReceived(char *topic, byte *payload, unsigned int length) {
  if (strcmp(topic, commandTopic)) return;
  JsonDocument cmd, reply;
  const char *result = "malformed";
  if (length <= 400 && !deserializeJson(cmd, static_cast<const byte *>(payload), length)
      && cmd["id"].is<const char *>() && cmd["action"].is<const char *>()
      && strlen(cmd["id"].as<const char *>()) <= 64 && cmd["id"].as<const char *>()[0]
      && cmd["issued_at"].is<int64_t>() && cmd["expires_at"].is<int64_t>()) {
    reply["command_id"] = cmd["id"];
    int64_t now = time(nullptr);
    int64_t issued = cmd["issued_at"], expires = cmd["expires_at"];
    const char *action = cmd["action"];
    if (now < 1704067200) result = "clock_unavailable";
    else if (expires <= now) result = "expired";
    else if (issued > now || expires <= issued || issued < now - 60 || expires > now + 60
             || expires - issued > 60) result = "invalid_window";
    else if (strcmp(action, "ping") == 0 || strcmp(action, "stop") == 0) result = "ack_bench_only";
    else result = "unsupported";
  }
  reply["event"] = "command";
  reply["result"] = result;
  reply["motor_enabled"] = false;
  if (!publishJson(statusTopic, reply)) Serial.println("Command response publish failed");
}

bool publishBenchSnapshot() {
  JsonDocument beat;
  beat["connected"] = true;
  beat["rssi_dbm"] = WiFi.RSSI();
  beat["motor_enabled"] = false;
  if (!publishJson("rover/device/heartbeat", beat)) return false;
  const char *topics[] = {"rover/node/distance","rover/node/motion",
                          "rover/node/environment","rover/node/obstacle"};
  for (const char *topic : topics) {
    JsonDocument sample;
    sample["valid"] = false;
    sample["reason"] = "sensor_not_sampled_in_network_test";
    sample["value"] = nullptr;
    if (!publishJson(topic, sample)) return false;
  }
  return true;
}

// Only this task owns mqtt and its underlying socket. A connection handshake
// may wait for the broker, while the Arduino loop continues to service Wi-Fi.
void networkWorker(void *) {
  uint32_t nextDial = 0, nextBeat = 0;
  for (;;) {
    uint32_t now = millis();
    if (WiFi.status() != WL_CONNECTED) {
      transport.stop();
    } else if (!mqtt.connected() && int32_t(now - nextDial) >= 0) {
      nextDial = now + 5000;
      if (transport.connect(rover::mqttHost, rover::mqttPort, 1200) &&
          mqtt.connect(clientId, rover::mqttUser[0] ? rover::mqttUser : nullptr,
                       rover::mqttUser[0] ? rover::mqttPassword : nullptr,
                       statusTopic, 1, true, willMessage)) {
        JsonDocument online;
        online["event"] = "connection";
        online["connected"] = true;
        online["motor_enabled"] = false;
        if (!mqtt.subscribe(commandTopic, 1) || !publishJson(statusTopic, online, true))
          transport.stop();
        nextBeat = millis();
      } else {
        Serial.printf("Broker unavailable (state=%d)\n", mqtt.state());
        transport.stop();
      }
    } else if (mqtt.connected() && mqtt.loop() && int32_t(now - nextBeat) >= 0) {
      nextBeat = now + 5000;
      if (!publishBenchSnapshot()) transport.stop();
    }
    vTaskDelay(pdMS_TO_TICKS(10));
  }
}

void setup() {
  Serial.begin(115200);
  WiFi.mode(WIFI_STA);
  snprintf(clientId, sizeof(clientId), "rover-%012llX",
           static_cast<unsigned long long>(ESP.getEfuseMac() & 0xFFFFFFFFFFFFULL));
  snprintf(bootId, sizeof(bootId), "%08lX", static_cast<unsigned long>(esp_random()));
  snprintf(willMessage, sizeof(willMessage),
           "{\"event\":\"connection\",\"connected\":false,\"node\":\"%s\",\"boot\":\"%s\"}",
           clientId, bootId);
  if (!rover::ssid[0] || !rover::mqttHost[0]) {
    Serial.println("Bench Wi-Fi or local broker not configured");
    return;
  }
  mqtt.setServer(rover::mqttHost, rover::mqttPort);
  mqtt.setCallback(commandReceived);
  mqtt.setSocketTimeout(2);
  if (!mqtt.setBufferSize(768) ||
      xTaskCreate(networkWorker, "mqtt-bench", 6144, nullptr, 1, nullptr) != pdPASS)
    Serial.println("Failed to initialize MQTT worker");
}

void loop() {
  if (rover::ssid[0] && rover::mqttHost[0] && WiFi.status() != WL_CONNECTED &&
      int32_t(millis() - nextWifi) >= 0) {
    nextWifi = millis() + 15000;
    WiFi.begin(rover::ssid, rover::wifiPassword);
  }
  if (!timeRequested && WiFi.status() == WL_CONNECTED && rover::ntpHost[0]) {
    configTime(0, 0, rover::ntpHost);
    timeRequested = true;
  }
  delay(5);
}
