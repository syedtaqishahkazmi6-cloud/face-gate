/*
  esp32_relay.ino — Face Gate Access relay firmware
  Board: ESP32 Dev Module
  Relay: GPIO 26 (active-LOW — relay energizes on LOW)

  Endpoints:
    POST /unlock  { "token": "...", "seconds": 3 }
    GET  /status
    GET  /health
*/

#include <WiFi.h>
#include <WebServer.h>
#include <HTTPClient.h>
#include <WiFiClientSecure.h>
#include <ArduinoJson.h>
#include "config.h"  // WiFi creds + token — copy from config.example.h

#define RELAY_PIN 26
#define LED_PIN   2

WebServer server(80);
bool relayState = false;
unsigned long relayOffAt = 0;
unsigned long lastFirebasePoll = 0;

void setRelay(bool on) {
  relayState = on;
  digitalWrite(RELAY_PIN, on ? LOW : HIGH);  // active-LOW relay
  digitalWrite(LED_PIN, on ? HIGH : LOW);
}

void handleUnlock() {
  if (!server.hasArg("plain")) { server.send(400, "application/json", "{\"error\":\"No body\"}"); return; }
  StaticJsonDocument<256> doc;
  DeserializationError err = deserializeJson(doc, server.arg("plain"));
  if (err) { server.send(400, "application/json", "{\"error\":\"Bad JSON\"}"); return; }

  const char* token = doc["token"];
  if (!token || strcmp(token, RELAY_TOKEN) != 0) {
    server.send(401, "application/json", "{\"error\":\"Unauthorized\"}");
    return;
  }

  int secs = doc["seconds"] | 3;
  secs = constrain(secs, 1, 30);

  setRelay(true);
  relayOffAt = millis() + (secs * 1000UL);

  String resp = "{\"status\":\"unlocked\",\"seconds\":" + String(secs) + "}";
  server.send(200, "application/json", resp);
  Serial.printf("Unlocked for %d seconds\n", secs);
}

void handleLock() {
  if (!server.hasArg("plain")) { server.send(400, "application/json", "{\"error\":\"No body\"}"); return; }
  StaticJsonDocument<256> doc;
  DeserializationError err = deserializeJson(doc, server.arg("plain"));
  if (err) { server.send(400, "application/json", "{\"error\":\"Bad JSON\"}"); return; }

  const char* token = doc["token"];
  if (!token || strcmp(token, RELAY_TOKEN) != 0) {
    server.send(401, "application/json", "{\"error\":\"Unauthorized\"}");
    return;
  }

  setRelay(false);
  relayOffAt = 0;
  server.send(200, "application/json", "{\"status\":\"locked\"}");
  Serial.println("Relay locked");
}

void handleStatus() {
  String resp = "{\"relay\":" + String(relayState ? "true" : "false") +
                ",\"ip\":\"" + WiFi.localIP().toString() + "\"}";
  server.send(200, "application/json", resp);
}

void handleHealth() {
  server.send(200, "application/json", "{\"status\":\"ok\"}");
}

void pollFirebaseState() {
#if FIREBASE_ENABLED
  if (millis() - lastFirebasePoll < FIREBASE_POLL_MS) return;
  lastFirebasePoll = millis();

  WiFiClientSecure client;
  client.setInsecure();

  HTTPClient http;
  String url = "https://firestore.googleapis.com/v1/projects/" + String(FIREBASE_PROJECT_ID) +
               "/databases/(default)/documents/relay_state/gate?key=" + String(FIREBASE_WEB_API_KEY);

  if (!http.begin(client, url)) return;
  int code = http.GET();
  if (code == 200) {
    StaticJsonDocument<2048> doc;
    DeserializationError err = deserializeJson(doc, http.getString());
    if (!err && doc["fields"]["relay_on"]["booleanValue"].is<bool>()) {
      bool desired = doc["fields"]["relay_on"]["booleanValue"].as<bool>();
      if (desired != relayState) {
        setRelay(desired);
        relayOffAt = 0;
        Serial.printf("Firebase relay state: %s\n", desired ? "open" : "closed");
      }
    }
  } else {
    Serial.printf("Firebase poll failed: HTTP %d\n", code);
  }
  http.end();
#endif
}

void setup() {
  Serial.begin(115200);
  pinMode(RELAY_PIN, OUTPUT);
  pinMode(LED_PIN, OUTPUT);
  setRelay(false);  // Start locked

  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.print("Connecting to WiFi");
  while (WiFi.status() != WL_CONNECTED) { delay(500); Serial.print("."); }
  Serial.println();
  Serial.printf("IP address: %s\n", WiFi.localIP().toString().c_str());

  server.on("/unlock", HTTP_POST, handleUnlock);
  server.on("/lock", HTTP_POST, handleLock);
  server.on("/status", HTTP_GET, handleStatus);
  server.on("/health", HTTP_GET, handleHealth);
  server.begin();
  Serial.println("HTTP server started");
}

void loop() {
  server.handleClient();
  pollFirebaseState();
  // Auto-lock after timeout
  if (relayState && millis() >= relayOffAt) {
    setRelay(false);
    Serial.println("Relay auto-locked");
  }
}
