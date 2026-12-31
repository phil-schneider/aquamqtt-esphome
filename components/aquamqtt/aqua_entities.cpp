#include "aqua_entities.h"

#include <cmath>
#include <cstring>

#include "esphome/core/log.h"

namespace esphome::aquamqtt {

static const char *const TAG = "aquamqtt.entity";

namespace message = ::aqua::message;
namespace mqtt_names = ::aqua::mqtt;

#ifdef USE_SENSOR
void AquaSensor::on_value(const aqua::Value &value) {
  // The status is sent every few seconds, Home Assistant only needs the changes
  if (!this->has_state() || this->get_raw_state() != value.number)
    this->publish_state(value.number);
}
#endif

#ifdef USE_TEXT_SENSOR
void AquaTextSensor::on_value(const aqua::Value &value) {
  // Versions are raw bytes of the controllers, Home Assistant closes the connection if a text is not valid UTF-8
  std::string text(value.text);
  for (char &c : text) {
    if (c < 0x20 || c > 0x7E)
      c = '?';
  }
  if (!this->has_state() || this->get_raw_state() != text)
    this->publish_state(text);
}

void VersionTextSensor::setup() {
  char build_time[Application::BUILD_TIME_STR_SIZE];
  App.get_build_time_string(build_time);
  std::string text(this->version_);
  text += ", built ";
  text += build_time;
  this->publish_state(text);
}
#endif

#ifdef USE_NUMBER
void CommandNumber::on_value(const aqua::Value &value) { this->publish_state(value.number); }

void CommandNumber::control(float value) {
  char text[16];
  snprintf(text, sizeof(text), "%.1f", value);
  this->parent_->execute(this->command_, text);
}

void PvTimeoutNumber::setup() {
  this->preference_ = this->make_entity_preference<float>();
  float value;
  if (!this->preference_.load(&value) || !(value >= this->traits.get_min_value() && value <= this->traits.get_max_value()))
    value = 0;
  this->apply_(value);
}

void PvTimeoutNumber::control(float value) {
  this->preference_.save(&value);
  this->apply_(value);
}

void PvTimeoutNumber::apply_(float value) {
  this->parent_->set_pv_timeout(static_cast<uint32_t>(value) * 60000);
  this->publish_state(value);
}
#endif

#ifdef USE_SELECT
void CommandSelect::on_value(const aqua::Value &value) {
  const auto index = this->index_of(value.text);
  if (!index.has_value()) {
    ESP_LOGW(TAG, "%s has the unknown value '%s'", value.topic, value.text);
    return;
  }
  this->publish_state(*index);
}

void CommandSelect::control(size_t index) { this->parent_->execute(this->command_, this->option_at(index)); }
#endif

#ifdef USE_SELECT
void SettingSelect::setup() {
  this->preference_ = this->make_entity_preference<uint8_t>();
  uint8_t index;
  if (this->preference_.load(&index) && index < this->size())
    this->index_ = index;
  this->publish_state(static_cast<size_t>(this->index_));
}

void SettingSelect::control(size_t index) {
  const uint8_t value = index;
  this->preference_.save(&value);
  global_preferences->sync();
  this->publish_state(index);
}
#endif

#ifdef USE_TEXT
static constexpr char HIDDEN[] = "********";

struct SavedText {
  char text[SettingText::MAX_LENGTH + 1];
};

void SettingText::setup() {
  this->preference_ = this->make_entity_preference<SavedText>();
  SavedText saved;
  if (this->preference_.load(&saved)) {
    saved.text[SettingText::MAX_LENGTH] = '\0';
    this->value_ = saved.text;
  }
  this->show_(this->value_);
}

void SettingText::control(const std::string &value) {
  // The web page sends the asterisks back if the field was not changed
  if (this->secret_ && value == HIDDEN)
    return;
  for (const char c : value) {
    if (c < ' ' || c > '~') {
      ESP_LOGW(TAG, "%s: only ASCII characters are possible", LOG_STR_ARG(this->get_log_name()));
      this->publish_state(std::string(this->state));
      return;
    }
  }
  SavedText saved{};
  value.copy(saved.text, SettingText::MAX_LENGTH);
  this->preference_.save(&saved);
  global_preferences->sync();
  this->show_(value);
  ESP_LOGI(TAG, "%s was changed, active after a restart", LOG_STR_ARG(this->get_log_name()));
}

void SettingText::show_(const std::string &value) {
  this->publish_state(this->secret_ && !value.empty() ? std::string(HIDDEN) : value);
}
#endif

#ifdef USE_SWITCH
void CommandSwitch::write_state(bool state) {
  // The state follows with the next value
  this->parent_->execute(this->command_, state ? "1" : "0");
}

#ifdef USE_MQTT
void MqttSwitch::setup() {
  if (const auto state = this->get_initial_state_with_restore_mode(); state.has_value())
    this->control(*state);
}

void MqttSwitch::write_state(bool state) {
  this->parent_->enable_mqtt(state);
  this->publish_state(state);
}
#endif
#endif

#ifdef USE_BUTTON
void ResetOverridesButton::press_action() { this->parent_->execute(mqtt_names::AQUAMQTT_RESET_OVERRIDES, ""); }
#endif

#ifdef USE_WATER_HEATER
struct ModeMapping {
  water_heater::WaterHeaterMode mode;
  message::HMIOperationMode operation_mode;
};
static constexpr ModeMapping MODES[] = {
    {water_heater::WATER_HEATER_MODE_HEAT_PUMP, message::OM_AUTO},
    {water_heater::WATER_HEATER_MODE_ECO, message::OM_ECO_ACTIVE},
    {water_heater::WATER_HEATER_MODE_PERFORMANCE, message::OM_ECO_INACTIVE},
    {water_heater::WATER_HEATER_MODE_HIGH_DEMAND, message::OM_BOOST},
};

water_heater::WaterHeaterTraits AquaWaterHeater::traits() {
  water_heater::WaterHeaterTraits traits;
  water_heater::WaterHeaterModeMask modes;
  for (const auto &mapping : MODES)
    modes.insert(mapping.mode);
  traits.set_supported_modes(modes);
  traits.add_feature_flags(water_heater::WATER_HEATER_SUPPORTS_OPERATION_MODE |
                           water_heater::WATER_HEATER_SUPPORTS_TARGET_TEMPERATURE);
  traits.set_supports_current_temperature(true);
  traits.set_supports_away_mode(true);
  traits.set_min_temperature(aqua::ABSENCE_WATER_TEMPERATURE);
  traits.set_max_temperature(aqua::MAX_WATER_TEMPERATURE);
  traits.set_target_temperature_step(1.0f);
  return traits;
}

void AquaWaterHeater::on_value(const aqua::Value &value) {
  const char *name = strchr(value.topic, '/') + 1;
  if (strcmp(name, mqtt_names::MAIN_HOT_WATER_TEMP) == 0) {
    this->current_temperature_ = value.number;
  } else if (strcmp(name, mqtt_names::HMI_HOT_WATER_TEMP_TARGET) == 0) {
    this->target_temperature_ = value.number;
  } else {
    // In the away mode the mode from before is kept
    this->set_state_flag_(water_heater::WATER_HEATER_STATE_AWAY,
                          strcmp(value.text, message::operationModeStr(message::OM_ABSENCE)) == 0);
    for (const auto &mapping : MODES) {
      if (strcmp(value.text, message::operationModeStr(mapping.operation_mode)) == 0)
        this->mode_ = mapping.mode;
    }
  }
  // OFF does not exist, it means that nothing was received yet
  if (this->mode_ != water_heater::WATER_HEATER_MODE_OFF || this->is_away())
    this->publish_state();
}

void AquaWaterHeater::control(const water_heater::WaterHeaterCall &call) {
  if (!std::isnan(call.get_target_temperature())) {
    char text[16];
    snprintf(text, sizeof(text), "%.1f", call.get_target_temperature());
    this->parent_->execute(mqtt_names::HMI_HOT_WATER_TEMP_TARGET, text);
  }
  const bool away = call.get_away().value_or(this->is_away() && !call.get_mode().has_value());
  if (!call.get_mode().has_value() && !call.get_away().has_value())
    return;
  message::HMIOperationMode operation_mode = message::OM_AUTO;
  if (away) {
    operation_mode = message::OM_ABSENCE;
  } else {
    const auto mode = call.get_mode().value_or(this->mode_);
    for (const auto &mapping : MODES) {
      if (mapping.mode == mode)
        operation_mode = mapping.operation_mode;
    }
  }
  this->parent_->execute(mqtt_names::HMI_OPERATION_MODE, message::operationModeStr(operation_mode));
}
#endif

}  // namespace esphome::aquamqtt
