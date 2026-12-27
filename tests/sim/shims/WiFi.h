#pragma once
#include <Arduino.h>
struct Address {
  String toString() const { return "192.168.1.50"; }
};
struct Network {
  Address localIP() const { return {}; }
  int RSSI() const { return -60; }
};
inline Network WiFi;
