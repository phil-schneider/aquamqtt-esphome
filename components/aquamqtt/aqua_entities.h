#pragma once
// Entities for Home Assistant and the web page. They show the values which are sent to the main controller and
// change them with the same commands as MQTT.

#include "esphome/core/application.h"
#include "esphome/core/component.h"
#include "esphome/core/defines.h"
#include "esphome/core/preferences.h"

#include "aquamqtt.h"

#ifdef USE_SENSOR
#include "esphome/components/sensor/sensor.h"
#endif
#ifdef USE_BINARY_SENSOR
#include "esphome/components/binary_sensor/binary_sensor.h"
#endif
#ifdef USE_TEXT_SENSOR
#include "esphome/components/text_sensor/text_sensor.h"
#endif
#ifdef USE_NUMBER
#include "esphome/components/number/number.h"
#endif
#ifdef USE_SELECT
#include "esphome/components/select/select.h"
#endif
#ifdef USE_SWITCH
#include "esphome/components/switch/switch.h"
#endif
#ifdef USE_TEXT
#include "esphome/components/text/text.h"
#endif
#ifdef USE_BUTTON
#include "esphome/components/button/button.h"
#endif
#ifdef USE_WATER_HEATER
#include "esphome/components/water_heater/water_heater.h"
#endif

namespace esphome::aquamqtt {

#ifdef USE_SENSOR
class AquaSensor final : public sensor::Sensor, public ValueListener {
 public:
  void on_value(const aqua::Value &value) override;
};
#endif

#ifdef USE_BINARY_SENSOR
class AquaBinarySensor final : public binary_sensor::BinarySensor, public ValueListener {
 public:
  void on_value(const aqua::Value &value) override { this->publish_state(value.number != 0.0f); }
};
#endif

#ifdef USE_TEXT_SENSOR
class AquaTextSensor final : public text_sensor::TextSensor, public ValueListener {
 public:
  void on_value(const aqua::Value &value) override;
};

/// Version of this firmware and when it was built.
class VersionTextSensor final : public text_sensor::TextSensor, public Component {
 public:
  explicit VersionTextSensor(const char *version) : version_(version) {}
  void setup() override;

 protected:
  const char *version_;
};
#endif

#ifdef USE_NUMBER
/// Sends its value as command.
class CommandNumber final : public number::Number, public ValueListener, public Parented<AquaMQTT> {
 public:
  explicit CommandNumber(const char *command) : command_(command) {}
  void on_value(const aqua::Value &value) override;

 protected:
  void control(float value) override;
  const char *command_;
};

/// Minutes after which the PV modes end, survives a restart.
class PvTimeoutNumber final : public number::Number, public Component, public Parented<AquaMQTT> {
 public:
  void setup() override;

 protected:
  void control(float value) override;
  void apply_(float value);
  ESPPreferenceObject preference_;
};
#endif

#ifdef USE_SELECT
class CommandSelect final : public select::Select, public ValueListener, public Parented<AquaMQTT> {
 public:
  explicit CommandSelect(const char *command) : command_(command) {}
  void on_value(const aqua::Value &value) override;

 protected:
  void control(size_t index) override;
  const char *command_;
};
#endif

#ifdef USE_SELECT
/// A choice which is stored in the flash, for settings which are otherwise part of the configuration. As with SettingText
/// index() stays the same until the next restart. The first option is the default.
class SettingSelect final : public select::Select, public Component {
 public:
  void setup() override;
  float get_setup_priority() const override { return setup_priority::BUS + 200.0f; }
  size_t index() const { return this->index_; }

 protected:
  void control(size_t index) override;
  uint8_t index_{0};
  ESPPreferenceObject preference_;
};
#endif

#ifdef USE_TEXT
/// A text which is stored in the flash, for settings which are otherwise part of the configuration. value() stays the
/// same until the next restart, so pointers to it are valid.
class SettingText final : public text::Text, public Component {
 public:
  static constexpr size_t MAX_LENGTH = 128;

  void setup() override;
  /// Before everything which uses the value
  float get_setup_priority() const override { return setup_priority::BUS + 200.0f; }

  void set_initial_value(const char *value) { this->value_ = value; }
  /// A secret value is replaced by asterisks everywhere outside of the device.
  void set_secret(bool secret) { this->secret_ = secret; }
  const std::string &value() const { return this->value_; }

 protected:
  void control(const std::string &value) override;
  void show_(const std::string &value);

  std::string value_;
  bool secret_{false};
  ESPPreferenceObject preference_;
};
#endif

#ifdef USE_SWITCH
class CommandSwitch final : public switch_::Switch, public ValueListener, public Parented<AquaMQTT> {
 public:
  explicit CommandSwitch(const char *command) : command_(command) {}
  void on_value(const aqua::Value &value) override { this->publish_state(value.number != 0.0f); }

 protected:
  void write_state(bool state) override;
  const char *command_;
};

#ifdef USE_MQTT
/// Connects to the MQTT broker, survives a restart.
class MqttSwitch final : public switch_::Switch, public Component, public Parented<AquaMQTT> {
 public:
  void setup() override;
  /// After the MQTT client
  float get_setup_priority() const override { return setup_priority::LATE; }

 protected:
  void write_state(bool state) override;
};
#endif
#endif

#ifdef USE_BUTTON
class ResetOverridesButton final : public button::Button, public Parented<AquaMQTT> {
 protected:
  void press_action() override;
};
#endif

#ifdef USE_WATER_HEATER
/// The operation modes are mapped to the ones of Home Assistant, ABSENCE is the away mode.
class AquaWaterHeater final : public water_heater::WaterHeater,
                              public Component,
                              public ValueListener,
                              public Parented<AquaMQTT> {
 public:
  void on_value(const aqua::Value &value) override;
  water_heater::WaterHeaterCallInternal make_call() override { return water_heater::WaterHeaterCallInternal(this); }

 protected:
  water_heater::WaterHeaterTraits traits() override;
  void control(const water_heater::WaterHeaterCall &call) override;
};
#endif

}  // namespace esphome::aquamqtt
