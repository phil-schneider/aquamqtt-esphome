#pragma once
// Commands which change the overrides, received by MQTT or by the entities.
// Derived from AquaMQTT (MQTTTask::messageReceived), Apache License 2.0. Free of hardware dependencies.

#include <string>

#include "aqua_state.h"

namespace aqua {

enum class CommandResult : uint8_t { OK, UNKNOWN_COMMAND, INVALID_VALUE };

class OverrideControl {
 public:
  explicit OverrideControl(BusState &state) : state_(state) {}

  /// Executes a command, the names and values are the ones of aquamqtt/ctrl/<name>. An empty value removes the
  /// override, an invalid value changes nothing.
  CommandResult execute(const std::string &name, const std::string &value, uint32_t now);

  void set_pv_heat_pump(bool enabled, uint32_t now);
  void set_pv_heat_element(bool enabled, uint32_t now);
  /// Removes all overrides including the PV modes.
  void reset();

  /// PV modes end after this time unless they are enabled again. 0 disables the timeout.
  void set_pv_timeout(uint32_t timeout_ms) { this->pv_timeout_ = timeout_ms; }
  /// Has to be called regularly for the timeout. Returns true if a PV mode was ended.
  bool loop(uint32_t now);

 private:
  BusState &state_;
  uint32_t pv_timeout_{0};
  uint32_t pv_heat_pump_since_{0};
  uint32_t pv_heat_element_since_{0};
};

}  // namespace aqua
