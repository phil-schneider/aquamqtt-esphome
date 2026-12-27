#pragma once
#include <Arduino.h>
#include <WiFiClient.h>
class MQTTClient {
 public:
  explicit MQTTClient(int) {}
  void begin(const char *, int, WiFiClient &) {}
  void setWill(const char *, const char *, bool, int) {}
  void onMessage(void (*callback)(const String &, const String &)) { this->callback_ = callback; }
  bool connected() {
    this->connected_ = this->connected_ && world::broker_online;
    return this->connected_;
  }
  bool connect(const char *, const char *, const char *) { return this->connected_ = world::broker_online; }
  void subscribe(const char *) {}
  bool publish(const char *topic, const char *payload, bool retained = false, int = 0) {
    if (this->connected())
      world::trace_mqtt(topic, payload, retained);
    return this->connected_;
  }
  bool loop() {
    while (this->connected() && !world::commands.empty()) {
      const auto command = world::commands.front();
      world::commands.pop_front();
      this->callback_("aquamqtt/ctrl/" + command.name, command.payload);
    }
    return this->connected_;
  }

 private:
  void (*callback_)(const String &, const String &){nullptr};
  bool connected_{false};
};
