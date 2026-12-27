#include "aqua_control.h"

#include <cstdlib>

namespace aqua {

using namespace message;

template<typename E>
static bool parse_enum(const std::string &text, const char *(*to_string)(E), int first, int last,
                       std::optional<E> &result) {
  result.reset();
  if (text.empty())
    return true;
  for (int i = first; i <= last; i++) {
    if (text == to_string(static_cast<E>(i))) {
      result = static_cast<E>(i);
      return true;
    }
  }
  return false;
}

static bool parse_temperature(const std::string &text, std::optional<float> &result) {
  result.reset();
  if (text.empty())
    return true;
  char *end = nullptr;
  const float value = strtof(text.c_str(), &end);
  if (*end != '\0' || !(value >= ABSENCE_WATER_TEMPERATURE && value <= MAX_WATER_TEMPERATURE))
    return false;
  result = value;
  return true;
}

// As in the original everything except "1" disables, which is the safe choice for heating element and PV modes.
static std::optional<bool> parse_bool(const std::string &text) {
  if (text.empty())
    return {};
  return text == "1";
}

CommandResult OverrideControl::execute(const std::string &name, const std::string &value, uint32_t now) {
  const auto finish = [this](bool valid, auto &&change) {
    if (valid)
      this->state_.change_overrides(change);
    return valid ? CommandResult::OK : CommandResult::INVALID_VALUE;
  };

  if (name == mqtt::HMI_OPERATION_MODE) {
    std::optional<HMIOperationMode> mode;
    return finish(parse_enum(value, operationModeStr, OM_ABSENCE, OM_AUTO, mode),
                  [&](Overrides &o) { o.operation_mode = mode; });
  }
  if (name == mqtt::HMI_OPERATION_TYPE) {
    std::optional<HMIOperationType> type;
    return finish(parse_enum(value, operationTypeStr, OT_OFF_PEAK_HOURS, OT_TIMER, type),
                  [&](Overrides &o) { o.operation_type = type; });
  }
  if (name == mqtt::HMI_INSTALLATION_CONFIG) {
    std::optional<HMIInstallation> installation;
    return finish(parse_enum(value, installationModeStr, INST_HP_ONLY, INST_HP_AND_SOLAR, installation),
                  [&](Overrides &o) { o.installation = installation; });
  }
  if (name == mqtt::HMI_FAN_EXHAUST_CONFIG) {
    std::optional<HMIFanExhaust> exhaust;
    return finish(parse_enum(value, exhaustModeStr, EXHAUST_STOP, EXHAUST_HIGH_SPEED, exhaust),
                  [&](Overrides &o) { o.fan_exhaust = exhaust; });
  }
  if (name == mqtt::HMI_AIR_DUCT_CONFIG) {
    std::optional<HMIAirDuctConfig> air_duct;
    return finish(parse_enum(value, airDuctConfigStr, AD_INT_INT, AD_EXT_EXT, air_duct),
                  [&](Overrides &o) { o.air_duct = air_duct; });
  }
  if (name == mqtt::HMI_HOT_WATER_TEMP_TARGET) {
    std::optional<float> temperature;
    return finish(parse_temperature(value, temperature), [&](Overrides &o) { o.target_temperature = temperature; });
  }
  if (name == mqtt::HMI_EMERGENCY_MODE)
    return finish(true, [&](Overrides &o) { o.emergency_mode = parse_bool(value); });
  if (name == mqtt::HMI_HEATING_ELEMENT_ENABLED)
    return finish(true, [&](Overrides &o) { o.heating_element = parse_bool(value); });
  if (name == mqtt::STATS_ENABLE_FLAG_PV_HEATPUMP) {
    this->set_pv_heat_pump(value == "1", now);
    return CommandResult::OK;
  }
  if (name == mqtt::STATS_ENABLE_FLAG_PV_HEATELEMENT) {
    this->set_pv_heat_element(value == "1", now);
    return CommandResult::OK;
  }
  if (name == mqtt::AQUAMQTT_RESET_OVERRIDES) {
    this->reset();
    return CommandResult::OK;
  }
  return CommandResult::UNKNOWN_COMMAND;
}

void OverrideControl::set_pv_heat_pump(bool enabled, uint32_t now) {
  this->pv_heat_pump_since_ = now;
  this->state_.change_overrides([&](Overrides &o) { o.pv_heat_pump = enabled; });
}

void OverrideControl::set_pv_heat_element(bool enabled, uint32_t now) {
  this->pv_heat_element_since_ = now;
  this->state_.change_overrides([&](Overrides &o) { o.pv_heat_element = enabled; });
}

void OverrideControl::reset() {
  this->state_.change_overrides([](Overrides &o) { o = Overrides{}; });
}

bool OverrideControl::loop(uint32_t now) {
  if (this->pv_timeout_ == 0)
    return false;
  const Overrides overrides = this->state_.overrides();
  const bool pump_expired = overrides.pv_heat_pump && now - this->pv_heat_pump_since_ >= this->pv_timeout_;
  const bool element_expired = overrides.pv_heat_element && now - this->pv_heat_element_since_ >= this->pv_timeout_;
  if (pump_expired)
    this->set_pv_heat_pump(false, now);
  if (element_expired)
    this->set_pv_heat_element(false, now);
  return pump_expired || element_expired;
}

}  // namespace aqua
