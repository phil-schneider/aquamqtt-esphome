#pragma once
// Translates frames into values with the topics and payloads of AquaMQTT.
// Derived from AquaMQTT (src/task/MQTTTask), Apache License 2.0. Free of hardware dependencies.

#include <cmath>

#include "aqua_state.h"

namespace aqua {

/// Publisher::loop() has to be called in this interval.
static constexpr uint32_t PUBLISH_INTERVAL_MS = 50;

struct Value {
  const char *topic;  // without prefix, for example "main/waterTemp"
  const char *text;   // MQTT payload
  float number;       // NAN for texts
  bool retained;
  bool mqtt;  // false if the value does not exist in AquaMQTT and is only used by entities
};

class ValueSink {
 public:
  virtual ~ValueSink() = default;
  virtual void on_value(const Value &value) = 0;
};

/// Kalman filter for noisy temperatures, which starts with the first value.
class TemperatureFilter {
 public:
  /// Returns the estimate rounded to one decimal.
  float update(float measured);

 private:
  static constexpr float MEASUREMENT_ERROR = 0.1f;
  static constexpr float PROCESS_NOISE = 0.01f;
  float estimate_{NAN};
  float estimate_error_{MEASUREMENT_ERROR};
};

class Publisher {
 public:
  Publisher(const BusState &state, ValueSink &sink, uint32_t now)
      : state_(state), sink_(sink), filtered_at_(now), stats_at_(now), full_update_at_(now) {}

  /// Sends all values which changed since the last call and regularly the status.
  void loop(uint32_t now, const char *ip_address, int rssi, bool listener);
  /// The next loop() sends all known values, for example because the receiver was not connected.
  void republish() {
    this->full_update_ = true;
    this->error_ = {};
  }

 private:
  static constexpr uint32_t FILTER_INTERVAL_MS = 1000;
  static constexpr uint32_t STATS_INTERVAL_MS = 5000;
  static constexpr uint32_t FULL_UPDATE_INTERVAL_MS = 30 * 60 * 1000;
  static constexpr size_t FILTERS = 7;
  /// Returns true if the frame has to be published, previous is the one to compare with.
  bool fetch_(uint8_t frame_id, FrameCopy &known, FrameCopy &current, uint8_t *&previous) const;
  void publish_hmi_(FrameCopy &frame, uint8_t *previous);
  void publish_main_(FrameCopy &frame, uint8_t *previous);
  void publish_temperatures_(FrameCopy &frame, bool force);
  void publish_energy_(FrameCopy &frame, uint8_t *previous);
  void publish_extra_(FrameCopy &frame, uint8_t *previous);
  void publish_error_(FrameCopy &frame);
  void publish_stats_(const char *ip_address, int rssi, bool listener);

  template<typename Message, typename Row, size_t N>
  void table_(Message &message, const char *group, const Row (&rows)[N]);
  void send_(const char *group, const char *name, const char *text, float number = NAN, bool retained = false,
             bool mqtt = true);

  const BusState &state_;
  ValueSink &sink_;
  bool full_update_{false};
  FrameCopy hmi_, main_, energy_, extra_, error_;  // sent last
  TemperatureFilter filters_[FILTERS];
  float filtered_[FILTERS]{NAN, NAN, NAN, NAN, NAN, NAN, NAN};
  uint32_t filtered_at_;
  uint32_t stats_at_;
  uint32_t full_update_at_;
};

}  // namespace aqua
