// config.example.h — Copy to config.h and fill in your values
// config.h is in .gitignore — never commit real credentials.

#pragma once

#define WIFI_SSID     "YourWiFiSSID"
#define WIFI_PASSWORD "YourWiFiPassword"
#define RELAY_TOKEN   "change-this-relay-token"   // Must match ESP32_TOKEN in .env

// Optional Firebase polling mode. Leave disabled if you use ESP32 HTTP mode.
// When enabled, the ESP32 polls Firestore document relay_state/gate and follows
// its relay_on boolean field.
#define FIREBASE_ENABLED 0
#define FIREBASE_PROJECT_ID "your-project-id"
#define FIREBASE_WEB_API_KEY "your-web-api-key"
#define FIREBASE_POLL_MS 1500
