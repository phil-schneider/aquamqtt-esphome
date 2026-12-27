#include "aqua_publisher.h"

#include <cinttypes>
#include <cstdio>
#include <type_traits>

namespace aqua {

using namespace message;

float TemperatureFilter::update(float measured) {
  if (std::isnan(this->estimate_))
    this->estimate_ = measured;
  const float gain = this->estimate_error_ / (this->estimate_error_ + MEASUREMENT_ERROR);
  const float previous = this->estimate_;
  this->estimate_ += gain * (measured - previous);
  this->estimate_error_ = (1.0f - gain) * this->estimate_error_ + std::fabs(previous - this->estimate_) * PROCESS_NOISE;
  return std::round(this->estimate_ * 10.0f) / 10.0f;
}

// One row per published attribute. Texts are used for enumerations, numbers for everything else.
template<typename Attribute> struct Row {
  Attribute attribute;
  const char *name;
  const char *(*to_text)(uint8_t) = nullptr;
  bool retained = false;
  uint8_t decimals = 1;  // only for floats
};

template<typename E, const char *(*TO_STRING)(E)> static const char *enum_text(uint8_t value) {
  return TO_STRING(static_cast<E>(value));
}

static const char *ascii_text(uint8_t value) {
  static char text[2];  // only used by the task which publishes
  text[0] = static_cast<char>(value);
  return text;
}

static constexpr char MAIN[] = "main/";
static constexpr char HMI[] = "hmi/";
static constexpr char ENERGY[] = "energy/";
static constexpr char STATS[] = "stats/";

static const Row<MAIN_ATTR_FLOAT> MAIN_TEMPERATURES[] = {
    {MAIN_ATTR_FLOAT::WATER_TEMPERATURE, mqtt::MAIN_HOT_WATER_TEMP},
    {MAIN_ATTR_FLOAT::AIR_TEMPERATURE, mqtt::MAIN_SUPPLY_AIR_TEMP},
    {MAIN_ATTR_FLOAT::EVAPORATOR_LOWER_TEMPERATURE, mqtt::MAIN_EVAPORATOR_AIR_TEMP_LOWER},
    {MAIN_ATTR_FLOAT::EVAPORATOR_UPPER_TEMPERATURE, mqtt::MAIN_EVAPORATOR_AIR_TEMP_UPPER},
    {MAIN_ATTR_FLOAT::COMPRESSOR_OUTLET_TEMPERATURE, mqtt::MAIN_COMPRESSOR_OUTLET_TEMP},
    {MAIN_ATTR_FLOAT::WATER_LOWER_TEMPERATURE, mqtt::MAIN_HOT_WATER_TEMP_LOWER},
    {MAIN_ATTR_FLOAT::WATER_UPPER_TEMPERATURE, mqtt::MAIN_HOT_WATER_TEMP_UPPER},
};
static const Row<MAIN_ATTR_FLOAT> MAIN_FLOATS[] = {
    {MAIN_ATTR_FLOAT::FAN_SPEED_PWM, mqtt::MAIN_FAN_PWM},
};
static const Row<MAIN_ATTR_BOOL> MAIN_BOOLS[] = {
    {MAIN_ATTR_BOOL::STATE_HEATING_ELEMENT, mqtt::MAIN_STATE_HEAT_ELEMENT},
    {MAIN_ATTR_BOOL::STATE_HEATPUMP, mqtt::MAIN_STATE_HEATPUMP},
    {MAIN_ATTR_BOOL::STATE_BOILER_BACKUP, mqtt::MAIN_STATE_EXT_BOILER},
    {MAIN_ATTR_BOOL::STATE_FAN, mqtt::MAIN_STATE_FAN},
    {MAIN_ATTR_BOOL::STATE_DEFROST, mqtt::MAIN_STATE_DEFROST},
    {MAIN_ATTR_BOOL::STATE_PV, mqtt::MAIN_STATE_PV},
    {MAIN_ATTR_BOOL::STATE_SOLAR, mqtt::MAIN_STATE_SOLAR},
    {MAIN_ATTR_BOOL::CAPABILITY_HAS_ANTI_DRY_HEATING, mqtt::MAIN_CAPABILITY_DRY_HEATING},
    {MAIN_ATTR_BOOL::CAPABILITY_HAS_CIRCULATION, mqtt::MAIN_CAPABILITY_CIRCULATION},
    {MAIN_ATTR_BOOL::CAPABILITY_HAS_PV_INPUT, mqtt::MAIN_CAPABILITY_PV_INPUT},
    {MAIN_ATTR_BOOL::CAPABILITY_HAS_COMMUNICATION, mqtt::MAIN_CAPABILITY_EXT_COMM},
    {MAIN_ATTR_BOOL::CAPABILITY_HAS_HEAT_EXCHANGER, mqtt::MAIN_CAPABILITY_HEAT_EXC},
};
static const Row<MAIN_ATTR_U8> MAIN_BYTES[] = {
    {MAIN_ATTR_U8::SETTING_FAN_PWM_FIRST, mqtt::MAIN_SETTING_PWM_01},
    {MAIN_ATTR_U8::SETTING_FAN_PWM_SECOND, mqtt::MAIN_SETTING_PWM_02},
    {MAIN_ATTR_U8::SETTING_FAN_PWM_THIRD, mqtt::MAIN_SETTING_PWM_03},
    {MAIN_ATTR_U8::SETTING_MIN_TARGET_WATER_TEMPERATURE, mqtt::MAIN_SETTING_MIN_TEMP_TARGET},
    {MAIN_ATTR_U8::SETTING_LEGIONELLA_TARGET_WATER_TEMPERATURE, mqtt::MAIN_SETTING_MIN_TEMP_LEGIONELLA},
    {MAIN_ATTR_U8::SETTING_BRAND, mqtt::MAIN_SETTING_BOILER_BRAND, enum_text<MAINBrands, brandStr>},
    {MAIN_ATTR_U8::VERSION_CONTROLLER_ASCII, mqtt::MAIN_VERSION, ascii_text},
    {MAIN_ATTR_U8::ERROR_CODE, mqtt::MAIN_ERROR_CODE},
};
static const Row<MAIN_ATTR_U16> MAIN_WORDS[] = {
    {MAIN_ATTR_U16::SETTING_HEAT_ELEMENT_WATTAGE, mqtt::MAIN_SETTING_PWR_HEATELEM},
    {MAIN_ATTR_U16::SETTING_BOILER_CAPACITY, mqtt::MAIN_SETTING_BOILER_CAP},
};

static const Row<HMI_ATTR_FLOAT> HMI_FLOATS[] = {
    {HMI_ATTR_FLOAT::WATER_TARGET_TEMPERATURE, mqtt::HMI_HOT_WATER_TEMP_TARGET},
};
static const Row<HMI_ATTR_U8> HMI_BYTES[] = {
    {HMI_ATTR_U8::OPERATION_MODE, mqtt::HMI_OPERATION_MODE, enum_text<HMIOperationMode, operationModeStr>},
    {HMI_ATTR_U8::OPERATION_TYPE, mqtt::HMI_OPERATION_TYPE, enum_text<HMIOperationType, operationTypeStr>},
    {HMI_ATTR_U8::VERSION_HMI_ASCII, mqtt::HMI_VERSION, ascii_text},
    {HMI_ATTR_U8::STATE_SETUP, mqtt::HMI_SETUP_STATE, enum_text<HMISetup, setupStr>},
    {HMI_ATTR_U8::ANTI_LEGIONELLA_CYCLES, mqtt::HMI_LEGIONELLA},
    {HMI_ATTR_U8::CONFIG_AIRDUCT, mqtt::HMI_AIR_DUCT_CONFIG, enum_text<HMIAirDuctConfig, airDuctConfigStr>},
    {HMI_ATTR_U8::STATE_TEST, mqtt::HMI_TEST_MODE, enum_text<HMITestMode, testModeStr>},
    {HMI_ATTR_U8::STATE_INSTALLATION_MODE, mqtt::HMI_INSTALLATION_CONFIG,
     enum_text<HMIInstallation, installationModeStr>},
    {HMI_ATTR_U8::CONFIG_FAN_EXHAUST, mqtt::HMI_FAN_EXHAUST_CONFIG, enum_text<HMIFanExhaust, exhaustModeStr>},
};
static const Row<HMI_ATTR_BOOL> HMI_BOOLS[] = {
    {HMI_ATTR_BOOL::EMERGENCY_MODE_ENABLED, mqtt::HMI_EMERGENCY_MODE},
    {HMI_ATTR_BOOL::HEATING_ELEMENT_ALLOWED, mqtt::HMI_HEATING_ELEMENT_ENABLED},
    {HMI_ATTR_BOOL::PV_INPUT_ALLOWED, mqtt::HMM_PV_INPUT_ACTIVATED},
};

static const Row<ENERGY_ATTR_U32> ENERGY_HOURS[] = {
    {ENERGY_ATTR_U32::TOTAL_HEATPUMP_HOURS, mqtt::ENERGY_TOTAL_HEATPUMP_HOURS, nullptr, true},
    {ENERGY_ATTR_U32::TOTAL_HEATING_ELEMENT_HOURS, mqtt::ENERGY_TOTAL_HEATING_ELEM_HOURS, nullptr, true},
    {ENERGY_ATTR_U32::TOTAL_HOURS, mqtt::ENERGY_TOTAL_HOURS, nullptr, true},
};
static const Row<ENERGY_ATTR_U64> ENERGY_TOTAL[] = {
    {ENERGY_ATTR_U64::TOTAL_ENERGY, mqtt::ENERGY_TOTAL_ENERGY_WH, nullptr, true},
};
static const Row<ENERGY_ATTR_U16> ENERGY_WORDS[] = {
    {ENERGY_ATTR_U16::POWER_HEATPUMP, mqtt::ENERGY_POWER_HEATPUMP},
    {ENERGY_ATTR_U16::POWER_HEATELEMENT, mqtt::ENERGY_POWER_HEAT_ELEMENT},
    {ENERGY_ATTR_U16::POWER_TOTAL, mqtt::ENERGY_POWER_TOTAL},
    {ENERGY_ATTR_U16::WATER_TOTAL, mqtt::ENERGY_TOTAL_WATER_PRODUCTION},
};
static const Row<ENERGY_ATTR_I8> ENERGY_DIAGNOSTICS[] = {
    {ENERGY_ATTR_I8::DIAG_AIR_TEMP_MAX, mqtt::ENERGY_DIAG_AIR_TEMP_MAX},
    {ENERGY_ATTR_I8::DIAG_AIR_TEMP_MIN, mqtt::ENERGY_DIAG_AIR_TEMP_MIN},
    {ENERGY_ATTR_I8::DIAG_EVA_UPPER_AIR_TEMP_MAX, mqtt::ENERGY_DIAG_EVA_UPPER_AIR_TEMP_MAX},
    {ENERGY_ATTR_I8::DIAG_EVA_UPPER_AIR_TEMP_MIN, mqtt::ENERGY_DIAG_EVA_UPPER_AIR_TEMP_MIN},
    {ENERGY_ATTR_I8::DIAG_EVA_LOWER_AIR_TEMP_MAX, mqtt::ENERGY_DIAG_EVA_LOWER_AIR_TEMP_MAX},
    {ENERGY_ATTR_I8::DIAG_EVA_LOWER_AIR_TEMP_MIN, mqtt::ENERGY_DIAG_EVA_LOWER_AIR_TEMP_MIN},
    {ENERGY_ATTR_I8::DIAG_COMPRESSOR_TEMP_MAX, mqtt::ENERGY_DIAG_COMPRESSOR_TEMP_MAX},
    {ENERGY_ATTR_I8::DIAG_COMPRESSOR_TEMP_MIN, mqtt::ENERGY_DIAG_COMPRESSOR_TEMP_MIN},
    {ENERGY_ATTR_I8::DIAG_WATER_TEMP_MAX, mqtt::ENERGY_DIAG_WATER_TEMP_MAX},
    {ENERGY_ATTR_I8::DIAG_WATER_TEMP_MIN, mqtt::ENERGY_DIAG_WATER_TEMP_MIN},
};

static const Row<EXTRA_ATTR_U16> EXTRA_WORDS[] = {
    {EXTRA_ATTR_U16::EXTRA_POWER_TOTAL, mqtt::ENERGY_POWER_TOTAL},
    {EXTRA_ATTR_U16::EXTRA_VOLTAGE_GRID, mqtt::ENERGY_VOLTAGE_GRID},
};
static const Row<EXTRA_ATTR_U32> EXTRA_ENERGY[] = {
    {EXTRA_ATTR_U32::EXTRA_TOTAL_ENERGY, mqtt::ENERGY_TOTAL_ENERGY_WH},
};
static const Row<EXTRA_ATTR_FLOAT> EXTRA_FLOATS[] = {
    {EXTRA_ATTR_FLOAT::EXTRA_AMPERAGE, mqtt::ENERGY_AMPERAGE, nullptr, false, 2},
};

static const Row<ERROR_ATTR_FLOAT> ERROR_FLOATS[] = {
    {ERROR_ATTR_FLOAT::ERROR_WATER_TEMPERATURE, mqtt::MAIN_HOT_WATER_TEMP},
    {ERROR_ATTR_FLOAT::ERROR_AIR_TEMPERATURE, mqtt::MAIN_SUPPLY_AIR_TEMP},
    {ERROR_ATTR_FLOAT::ERROR_EVAPORATOR_LOWER_TEMPERATURE, mqtt::MAIN_EVAPORATOR_AIR_TEMP_LOWER},
    {ERROR_ATTR_FLOAT::ERROR_EVAPORATOR_UPPER_TEMPERATURE, mqtt::MAIN_EVAPORATOR_AIR_TEMP_UPPER},
    {ERROR_ATTR_FLOAT::ERROR_FAN_SPEED_PWM, mqtt::MAIN_FAN_PWM},
};
static const Row<ERROR_ATTR_U16> ERROR_WORDS[] = {
    {ERROR_ATTR_U16::ERROR_TOTAL_HEATPUMP_HOURS, mqtt::ENERGY_TOTAL_HEATPUMP_HOURS},
    {ERROR_ATTR_U16::ERROR_TOTAL_HEATING_ELEMENT_HOURS, mqtt::ENERGY_TOTAL_HEATING_ELEM_HOURS},
};

void Publisher::send_(const char *group, const char *name, const char *text, float number, bool retained, bool mqtt) {
  char topic[64];
  snprintf(topic, sizeof(topic), "%s%s", group, name);
  this->sink_.on_value(Value{topic, text, number, retained, mqtt});
}

// Error messages are sent as a whole and do not know which attributes changed
template<typename Message, typename Attribute> static bool has_changed(const Message &message, Attribute attribute) {
  if constexpr (requires { message.hasChanged(attribute); }) {
    return message.hasChanged(attribute);
  } else {
    return true;
  }
}

template<typename Message, typename Row, size_t N>
void Publisher::table_(Message &message, const char *group, const Row (&rows)[N]) {
  for (const auto &row : rows) {
    if (!message.hasAttr(row.attribute) || !has_changed(message, row.attribute))
      continue;
    const auto value = message.getAttr(row.attribute);
    if (row.to_text != nullptr) {
      this->send_(group, row.name, row.to_text(static_cast<uint8_t>(value)));
      continue;
    }
    char text[24];
    if constexpr (std::is_same_v<decltype(value), const float>) {
      snprintf(text, sizeof(text), "%.*f", row.decimals, value);
    } else if constexpr (std::is_unsigned_v<std::remove_const_t<decltype(value)>>) {
      snprintf(text, sizeof(text), "%" PRIu64, static_cast<uint64_t>(value));
    } else {
      snprintf(text, sizeof(text), "%d", static_cast<int>(value));
    }
    this->send_(group, row.name, text, static_cast<float>(value), row.retained);
  }
}

bool Publisher::fetch_(uint8_t frame_id, FrameCopy &known, FrameCopy &current, uint8_t *&previous) const {
  current = this->state_.get_forwarded(frame_id);
  if (current.length == 0)
    return false;
  const bool comparable = known.length == current.length && known.version == current.version;
  const bool changed = !comparable || memcmp(known.payload, current.payload, current.length) != 0;
  previous = comparable && !this->full_update_ ? known.payload : nullptr;
  return changed || this->full_update_;
}

void Publisher::loop(uint32_t now, const char *ip_address, int rssi, bool listener) {
  if (now - this->stats_at_ >= STATS_INTERVAL_MS) {
    this->stats_at_ = now;
    this->publish_stats_(ip_address, rssi, listener);
  }
  if (now - this->full_update_at_ >= FULL_UPDATE_INTERVAL_MS) {
    this->full_update_at_ = now;
    this->full_update_ = true;
  }
  FrameCopy frame;
  uint8_t *previous;
  if (this->fetch_(HMI_MESSAGE_IDENTIFIER, this->hmi_, frame, previous)) {
    this->publish_hmi_(frame, previous);
    this->hmi_ = frame;
  }

  const bool main_changed = this->fetch_(MAIN_MESSAGE_IDENTIFIER, this->main_, frame, previous);
  // The filters only reach the actual temperature if they are also updated while the frame does not change
  if (frame.length > 0 && (main_changed || now - this->filtered_at_ >= FILTER_INTERVAL_MS)) {
    this->publish_temperatures_(frame, this->full_update_);
    this->filtered_at_ = now;
  }
  if (main_changed) {
    this->publish_main_(frame, previous);
    this->main_ = frame;
  }

  if (this->fetch_(ENERGY_MESSAGE_IDENTIFIER, this->energy_, frame, previous)) {
    this->publish_energy_(frame, previous);
    this->energy_ = frame;
  }
  if (this->fetch_(EXTRA_MESSAGE_IDENTIFIER, this->extra_, frame, previous)) {
    this->publish_extra_(frame, previous);
    this->extra_ = frame;
  }
  this->full_update_ = false;
  // Errors are only sent if they change, they are not part of a full update
  if (this->fetch_(ERROR_MESSAGE_IDENTIFIER, this->error_, frame, previous)) {
    this->publish_error_(frame);
    this->error_ = frame;
  }
}

void Publisher::publish_temperatures_(FrameCopy &frame, bool force) {
  const auto message = createMainMessageFromBuffer(frame.version, frame.payload);
  for (size_t i = 0; i < FILTERS; i++) {
    const auto &row = MAIN_TEMPERATURES[i];
    if (!message->hasAttr(row.attribute))
      continue;
    const float value = this->filters_[i].update(message->getAttr(row.attribute));
    if (value == this->filtered_[i] && !force)
      continue;
    this->filtered_[i] = value;
    char text[16];
    snprintf(text, sizeof(text), "%.1f", value);
    this->send_(MAIN, row.name, text, value);
  }
}

void Publisher::publish_main_(FrameCopy &frame, uint8_t *previous) {
  const auto message = createMainMessageFromBuffer(frame.version, frame.payload, previous);
  this->table_(*message, MAIN, MAIN_FLOATS);
  this->table_(*message, MAIN, MAIN_BOOLS);
  this->table_(*message, MAIN, MAIN_BYTES);
  this->table_(*message, MAIN, MAIN_WORDS);
}

void Publisher::publish_hmi_(FrameCopy &frame, uint8_t *previous) {
  const auto message = createHmiMessageFromBuffer(frame.version, frame.payload, previous);
  this->table_(*message, HMI, HMI_FLOATS);
  this->table_(*message, HMI, HMI_BYTES);
  this->table_(*message, HMI, HMI_BOOLS);

  char text[32];
  for (const auto &[attribute, name] : {std::pair{HMI_ATTR_STR::TIMER_WINDOW_A, mqtt::HMI_TIMER_WINDOW_A},
                                        std::pair{HMI_ATTR_STR::TIMER_WINDOW_B, mqtt::HMI_TIMER_WINDOW_B}}) {
    if (message->hasAttr(attribute) && message->hasChanged(attribute)) {
      message->getAttr(attribute, text);
      this->send_(HMI, name, text);
    }
  }
  if (message->hasAttr(HMI_ATTR_U8::TIME_HOURS) &&
      (message->hasChanged(HMI_ATTR_U8::TIME_HOURS) || message->hasChanged(HMI_ATTR_U8::TIME_MINUTES))) {
    snprintf(text, sizeof(text), "%02u:%02u", message->getAttr(HMI_ATTR_U8::TIME_HOURS),
             message->getAttr(HMI_ATTR_U8::TIME_MINUTES));
    this->send_(HMI, mqtt::HMI_TIME, text, NAN, false, false);
  }
  if (message->hasAttr(HMI_ATTR_U16::DATE_YEAR) &&
      (message->hasChanged(HMI_ATTR_U16::DATE_YEAR) || message->hasChanged(HMI_ATTR_U8::DATE_MONTH) ||
       message->hasChanged(HMI_ATTR_U8::DATE_DAY))) {
    snprintf(text, sizeof(text), "%u.%u.%u", message->getAttr(HMI_ATTR_U8::DATE_DAY),
             message->getAttr(HMI_ATTR_U8::DATE_MONTH), message->getAttr(HMI_ATTR_U16::DATE_YEAR));
    this->send_(HMI, mqtt::HMI_DATE, text, NAN, false, false);
  }

  if (message->hasAttr(HMI_ATTR_U8::HMI_ERROR_ID_REQUESTED) && message->hasAttr(HMI_ATTR_U8::HMI_ERROR_NO_REQUESTED) &&
      message->hasChanged(HMI_ATTR_U8::HMI_ERROR_ID_REQUESTED)) {
    const uint8_t request = message->getAttr(HMI_ATTR_U8::HMI_ERROR_ID_REQUESTED);
    if (request != 0) {
      char group[16];
      snprintf(group, sizeof(group), "error/%u/", request);
      const uint8_t number = message->getAttr(HMI_ATTR_U8::HMI_ERROR_NO_REQUESTED);
      snprintf(text, sizeof(text), "%u", number);
      this->send_(group, mqtt::ERROR_ERROR_NUMBER, text, number);
    }
  }
}

void Publisher::publish_energy_(FrameCopy &frame, uint8_t *previous) {
  const auto message = createEnergyMessageFromBuffer(frame.version, frame.payload, previous);
  this->table_(*message, ENERGY, ENERGY_HOURS);
  this->table_(*message, ENERGY, ENERGY_TOTAL);
  this->table_(*message, ENERGY, ENERGY_DIAGNOSTICS);
  if (frame.version != PROTOCOL_NEXT) {
    this->table_(*message, ENERGY, ENERGY_WORDS);
  } else if (message->hasChanged(ENERGY_ATTR_U16::POWER_HEATPUMP)) {
    // The library announces POWER_TOTAL for this protocol, but reads the value (byte 21 and 22) as POWER_HEATPUMP
    const uint16_t power = message->getAttr(ENERGY_ATTR_U16::POWER_HEATPUMP);
    char text[8];
    snprintf(text, sizeof(text), "%u", power);
    this->send_(ENERGY, mqtt::ENERGY_POWER_TOTAL, text, power);
  }
}

void Publisher::publish_extra_(FrameCopy &frame, uint8_t *previous) {
  const auto message = createExtraMessageFromBuffer(frame.version, frame.payload, previous);
  this->table_(*message, ENERGY, EXTRA_WORDS);
  this->table_(*message, ENERGY, EXTRA_ENERGY);
  this->table_(*message, ENERGY, EXTRA_FLOATS);
}

void Publisher::publish_error_(FrameCopy &frame) {
  const auto message = createErrorMessageFromBuffer(frame.version, frame.payload);
  if (message->isEmpty() || !message->hasAttr(ERROR_ATTR_U8::ERROR_REQUEST_ID))
    return;
  const uint8_t request = message->getAttr(ERROR_ATTR_U8::ERROR_REQUEST_ID);
  const uint8_t code = message->getAttr(ERROR_ATTR_U8::ERROR_ERROR_CODE);
  char group[16], text[16], date[16] = "", time[8] = "", summary[64];
  snprintf(group, sizeof(group), "error/%u/", request);
  if (message->hasAttr(ERROR_ATTR_U8::ERROR_ERROR_CODE)) {
    snprintf(text, sizeof(text), "%u", code);
    this->send_(group, mqtt::MAIN_ERROR_CODE, text, code);
  }
  if (message->hasAttr(ERROR_ATTR_U16::ERROR_DATE_YEAR)) {
    snprintf(date, sizeof(date), "%u.%u.%u", message->getAttr(ERROR_ATTR_U8::ERROR_DATE_DAY),
             message->getAttr(ERROR_ATTR_U8::ERROR_DATE_MONTH), message->getAttr(ERROR_ATTR_U16::ERROR_DATE_YEAR));
    this->send_(group, mqtt::HMI_DATE, date);
  }
  if (message->hasAttr(ERROR_ATTR_U8::ERROR_TIME_HOURS)) {
    snprintf(time, sizeof(time), "%02u:%02u", message->getAttr(ERROR_ATTR_U8::ERROR_TIME_HOURS),
             message->getAttr(ERROR_ATTR_U8::ERROR_TIME_MINUTES));
    this->send_(group, mqtt::HMI_TIME, time);
  }
  this->table_(*message, group, ERROR_FLOATS);
  this->table_(*message, group, ERROR_WORDS);

  snprintf(summary, sizeof(summary), "#%u: code %u %s %s", request, code, date, time);
  this->send_("error/", "last", summary, NAN, false, false);
}

void Publisher::publish_stats_(const char *ip_address, int rssi, bool listener) {
  char text[320];
  this->send_(STATS, mqtt::STATS_AQUAMQTT_MODE,
              listener ? mqtt::ENUM_AQUAMQTT_MODE_LISTENER : mqtt::ENUM_AQUAMQTT_MODE_MITM);
  this->send_(STATS, mqtt::STATS_AQUAMQTT_ADDR, ip_address);
  snprintf(text, sizeof(text), "%d", rssi);
  this->send_(STATS, mqtt::STATS_AQUAMQTT_RSSI, text, rssi);
  this->send_(STATS, mqtt::STATS_AQUAMQTT_PROTOCOL, protocolVersionStr(this->state_.protocol()));
  if (listener)
    return;

  const Overrides overrides = this->state_.overrides();
  const PvMode mode = overrides.pv_mode();
  const bool pv = mode != PvMode::DEFAULT;
  const bool pv_element = pv && mode != PvMode::FULL;
  const struct {
    const char *name;
    bool active;
  } active[] = {
      {mqtt::HMI_OPERATION_MODE, pv || overrides.operation_mode.has_value()},
      {mqtt::HMI_OPERATION_TYPE, pv || overrides.operation_type.has_value()},
      {mqtt::HMI_HOT_WATER_TEMP_TARGET, pv || overrides.target_temperature.has_value()},
      {mqtt::HMI_HEATING_ELEMENT_ENABLED, pv ? pv_element : overrides.heating_element.has_value()},
      {mqtt::HMI_EMERGENCY_MODE, pv ? pv_element : overrides.emergency_mode.has_value()},
      {mqtt::HMI_INSTALLATION_CONFIG, pv || overrides.installation.has_value()},
      {mqtt::HMI_FAN_EXHAUST_CONFIG, !pv && overrides.fan_exhaust.has_value()},
      {mqtt::HMI_AIR_DUCT_CONFIG, !pv && overrides.air_duct.has_value()},
      {mqtt::HMI_TIME_AND_DATE, true},
  };
  char names[256] = "";
  size_t length = 0, names_length = 0;
  for (const auto &entry : active) {
    length += snprintf(text + length, sizeof(text) - length, "%s\"%s\":\"%d\"", length == 0 ? "{" : ",", entry.name,
                       entry.active);
    if (entry.active)
      names_length += snprintf(names + names_length, sizeof(names) - names_length, "%s%s",
                               names_length == 0 ? "" : ", ", entry.name);
  }
  snprintf(text + length, sizeof(text) - length, "}");
  this->send_(STATS, mqtt::STATS_ACTIVE_OVERRIDES, text);
  this->send_(STATS, "overrides", names, NAN, false, false);

  snprintf(text, sizeof(text), "{\"%s\":\"%d\",\"%s\":\"%d\"}", mqtt::MAIN_STATE_PV, overrides.pv_heat_element,
           mqtt::MAIN_STATE_SOLAR, overrides.pv_heat_pump);
  this->send_(STATS, mqtt::STATS_ACTIVE_OVERRIDES_MAIN, text);
  this->send_(STATS, mqtt::STATS_AQUAMQTT_OVERRIDE_MODE, pv_mode_to_string(mode));
  this->send_(STATS, mqtt::STATS_ENABLE_FLAG_PV_HEATPUMP, overrides.pv_heat_pump ? "1" : "0", overrides.pv_heat_pump);
  this->send_(STATS, mqtt::STATS_ENABLE_FLAG_PV_HEATELEMENT, overrides.pv_heat_element ? "1" : "0",
              overrides.pv_heat_element);
}

}  // namespace aqua
