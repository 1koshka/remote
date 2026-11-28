/*
 * Wi-Fi → ИК мост для телевизора LG (32LV2500 и другие LG 2008–2016 гг.)
 *
 * Плата: Wemos D1 mini (ESP8266) или любая ESP32.
 * Библиотека: IRremoteESP8266 (Менеджер библиотек → «IRremoteESP8266» by David Conran).
 *
 * После прошивки плата:
 *   • подключается к вашему Wi-Fi;
 *   • доступна по адресу http://tv-ir.local (или по IP из монитора порта);
 *   • отдаёт тот же веб-пульт, что и приставка;
 *   • принимает команды: GET /api/tv/key?key=power
 *
 * Схема подключения — см. README.md (ИК-светодиод через транзистор на пин D2 / GPIO4).
 */

#include <Arduino.h>
#include <IRremoteESP8266.h>
#include <IRsend.h>

#if defined(ESP8266)
  #include <ESP8266WiFi.h>
  #include <ESP8266WebServer.h>
  #include <ESP8266mDNS.h>
  typedef ESP8266WebServer WebServerT;
#elif defined(ESP32)
  #include <WiFi.h>
  #include <WebServer.h>
  #include <ESPmDNS.h>
  typedef WebServer WebServerT;
#else
  #error "Нужна плата ESP8266 или ESP32"
#endif
#include <ArduinoOTA.h>

#include "web_ui.h"   // веб-пульт (генерируется tools/embed_ui.py из web/index.html)

// ======================= НАСТРОЙКИ =======================
const char* WIFI_SSID     = "ИМЯ_ВАШЕГО_WIFI";
const char* WIFI_PASSWORD = "ПАРОЛЬ_WIFI";
const char* HOSTNAME      = "tv-ir";       // → http://tv-ir.local

const uint16_t IR_LED_PIN = 4;             // D2 на Wemos D1 mini (GPIO4)
const int      STATUS_LED = LED_BUILTIN;   // мигает при отправке
const bool     STATUS_LED_INVERTED = true; // на D1 mini светодиод горит при LOW
// ==========================================================

IRsend irsend(IR_LED_PIN);
WebServerT server(80);

// Коды пульта LG (протокол NEC, 32 бита, адрес 0x04).
// Основные проверены на линейке LG LV/LK/LD 2010–2012.
struct IrKey { const char* name; uint32_t code; };
const IrKey LG_KEYS[] = {
  {"power",     0x20DF10EF},
  {"power_on",  0x20DF23DC},               // скрытый дискретный код «Вкл.»
  {"power_off", 0x20DFA35C},               // скрытый дискретный код «Выкл.»
  {"input",     0x20DFD02F},
  {"tv",        0x20DF0FF0},               // TV/RADIO
  {"hdmi1",     0x20DF738C},               // скрытые коды прямого выбора входа
  {"hdmi2",     0x20DF33CC},
  {"av1",       0x20DF5AA5},
  {"component", 0x20DFFD02},
  {"vol_up",    0x20DF40BF},
  {"vol_down",  0x20DFC03F},
  {"mute",      0x20DF906F},
  {"ch_up",     0x20DF00FF},
  {"ch_down",   0x20DF807F},
  {"up",        0x20DF02FD},
  {"down",      0x20DF827D},
  {"left",      0x20DFE01F},
  {"right",     0x20DF609F},
  {"ok",        0x20DF22DD},
  {"menu",      0x20DFC23D},
  {"q_menu",    0x20DFA25D},
  {"back",      0x20DF14EB},
  {"exit",      0x20DFDA25},
  {"info",      0x20DF55AA},
  {"guide",     0x20DFD52A},
  {"fav",       0x20DF7887},
  {"q_view",    0x20DF58A7},
  {"ratio",     0x20DF9E61},
  {"av_mode",   0x20DF0CF3},
  {"energy",    0x20DFA956},
  {"sleep",     0x20DF708F},
  {"subtitle",  0x20DF9C63},
  {"red",       0x20DF4EB1},
  {"green",     0x20DF8E71},
  {"yellow",    0x20DFC639},
  {"blue",      0x20DF8679},
  {"play",      0x20DF0DF2},
  {"pause",     0x20DF5DA2},
  {"stop",      0x20DF8D72},
  {"rew",       0x20DFF10E},
  {"ff",        0x20DF718E},
  {"0", 0x20DF08F7}, {"1", 0x20DF8877}, {"2", 0x20DF48B7}, {"3", 0x20DFC837},
  {"4", 0x20DF28D7}, {"5", 0x20DFA857}, {"6", 0x20DF6897}, {"7", 0x20DFE817},
  {"8", 0x20DF18E7}, {"9", 0x20DF9867},
};
const size_t LG_KEYS_COUNT = sizeof(LG_KEYS) / sizeof(LG_KEYS[0]);

void statusLed(bool on) {
  digitalWrite(STATUS_LED, (on ^ STATUS_LED_INVERTED) ? HIGH : LOW);
}

void addCors() {
  server.sendHeader("Access-Control-Allow-Origin", "*");
  server.sendHeader("Cache-Control", "no-store");
}

void sendJson(int code, const String& body) {
  addCors();
  server.send(code, "application/json; charset=utf-8", body);
}

void sendNec(uint32_t code, uint16_t repeats) {
  statusLed(true);
  irsend.sendNEC(code, 32, repeats);
  statusLed(false);
}

// GET /api/tv/key?key=power[&repeat=N]
void handleTvKey() {
  String name = server.arg("key");
  name.toLowerCase();
  uint16_t repeats = server.hasArg("repeat") ? server.arg("repeat").toInt() : 0;
  if (repeats > 20) repeats = 20;
  for (size_t i = 0; i < LG_KEYS_COUNT; i++) {
    if (name == LG_KEYS[i].name) {
      sendNec(LG_KEYS[i].code, repeats);
      sendJson(200, "{\"ok\":true,\"key\":\"" + name + "\"}");
      return;
    }
  }
  sendJson(400, "{\"ok\":false,\"error\":\"Неизвестная кнопка: " + name + "\"}");
}

// GET /api/ir/nec?code=0x20DF10EF[&bits=32][&repeat=N] — отправка произвольного NEC-кода
void handleRawNec() {
  String c = server.arg("code");
  if (c.length() == 0) { sendJson(400, "{\"ok\":false,\"error\":\"code?\"}"); return; }
  uint32_t code = strtoul(c.c_str(), nullptr, 0);
  uint16_t bits = server.hasArg("bits") ? server.arg("bits").toInt() : 32;
  uint16_t repeats = server.hasArg("repeat") ? server.arg("repeat").toInt() : 0;
  if (repeats > 20) repeats = 20;
  statusLed(true);
  irsend.sendNEC(code, bits, repeats);
  statusLed(false);
  sendJson(200, "{\"ok\":true}");
}

void handleKeysList() {
  String out = "{\"ok\":true,\"keys\":[";
  for (size_t i = 0; i < LG_KEYS_COUNT; i++) {
    if (i) out += ",";
    out += "\""; out += LG_KEYS[i].name; out += "\"";
  }
  out += "]}";
  sendJson(200, out);
}

void handleInfo() {
  String ip = WiFi.localIP().toString();
  sendJson(200, String("{\"role\":\"ir\",\"ready\":true,\"tv\":\"LG\",\"ip\":\"") + ip +
                "\",\"rssi\":" + WiFi.RSSI() + "}");
}

void handleRoot() {
  addCors();
  server.sendHeader("Content-Encoding", "gzip");
  server.send_P(200, "text/html; charset=utf-8", (PGM_P)INDEX_HTML_GZ, INDEX_HTML_GZ_LEN);
}

void handleNotFound() {
  if (server.method() == HTTP_OPTIONS) {
    addCors();
    server.sendHeader("Access-Control-Allow-Methods", "GET, POST, OPTIONS");
    server.sendHeader("Access-Control-Allow-Headers", "Content-Type");
    server.send(204);
    return;
  }
  sendJson(404, "{\"ok\":false,\"error\":\"not found\"}");
}

void connectWifi() {
  WiFi.mode(WIFI_STA);
#if defined(ESP8266)
  WiFi.hostname(HOSTNAME);
#else
  WiFi.setHostname(HOSTNAME);
#endif
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.print("Подключаюсь к Wi-Fi");
  uint32_t start = millis();
  while (WiFi.status() != WL_CONNECTED) {
    delay(300);
    Serial.print(".");
    statusLed((millis() / 300) % 2);
    if (millis() - start > 30000) {
      Serial.println("\nНе удалось подключиться, перезагрузка...");
      ESP.restart();
    }
  }
  statusLed(false);
  Serial.printf("\nWi-Fi OK. Адрес пульта: http://%s  или  http://%s.local\n",
                WiFi.localIP().toString().c_str(), HOSTNAME);
}

void setup() {
  Serial.begin(115200);
  pinMode(STATUS_LED, OUTPUT);
  statusLed(false);
  irsend.begin();

  connectWifi();
  WiFi.setAutoReconnect(true);

  if (MDNS.begin(HOSTNAME)) MDNS.addService("http", "tcp", 80);

  ArduinoOTA.setHostname(HOSTNAME);   // прошивка по Wi-Fi из Arduino IDE
  ArduinoOTA.begin();

  server.on("/", handleRoot);
  server.on("/index.html", handleRoot);
  server.on("/api/info", handleInfo);
  server.on("/api/tv/key", handleTvKey);
  server.on("/api/tv/keys", handleKeysList);
  server.on("/api/ir/nec", handleRawNec);
  server.onNotFound(handleNotFound);
  server.begin();
}

void loop() {
  server.handleClient();
  ArduinoOTA.handle();
#if defined(ESP8266)
  MDNS.update();
#endif
  static uint32_t lastOnline = millis();
  if (WiFi.status() == WL_CONNECTED) lastOnline = millis();
  else if (millis() - lastOnline > 60000) ESP.restart();   // Wi-Fi пропал надолго
}
