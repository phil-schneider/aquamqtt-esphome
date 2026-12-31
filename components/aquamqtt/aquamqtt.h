#pragma once
// Connects the protocol core with ESPHome: UARTs, tasks, MQTT and the values for the entities.

#include <atomic>
#include <string>
#include <vector>

#include "esphome/core/component.h"
#include "esphome/core/defines.h"
#ifdef USE_MQTT
#include "esphome/components/mqtt/mqtt_client.h"
#endif
#ifdef USE_TIME
#include "esphome/components/time/real_time_clock.h"
#endif

#include "aqua_control.h"
#include "aqua_links.h"
#include "aqua_publisher.h"
#include "aqua_uart_port.h"

namespace esphome::aquamqtt {

/// Receives the values of the topics it is registered for.
class ValueListener {
 public:
  virtual void on_value(const aqua::Value &value) = 0;
};

class AquaMQTT : public Component, public aqua::ValueSink {
 public:
  AquaMQTT(bool listener, UartConfig hmi, UartConfig main);

  void setup() override;
  void loop() override;
  void dump_config() override;
  /// The bus has to work as early as possible and must not depend on the network.
  float get_setup_priority() const override { return setup_priority::BUS; }

  void add_listener(const char *topic, ValueListener *listener) { this->listeners_.push_back({topic, listener}); }

  /// Executes a command of aquamqtt/ctrl/<name>.
  void execute(const std::string &name, const std::string &value);
  /// Has to be called before setup().
  void set_stop_bits(int stop_bits) {
    this->hmi_.port.set_stop_bits(stop_bits);
    this->main_.port.set_stop_bits(stop_bits);
  }
  /// Whether the heat pump gets the time of this device instead of the one of its HMI.
  void set_clock_enabled(bool enabled);
  /// Has to be called after the setup of the time component, the pointer has to stay valid.
  void set_time_server(const char *server);
  void set_pv_timeout(uint32_t timeout_ms) { this->control_.set_pv_timeout(timeout_ms); }

#ifdef USE_TIME
  void set_time(time::RealTimeClock *time) { this->time_ = time; }
#endif
#ifdef USE_MQTT
  void set_mqtt(mqtt::MQTTClientComponent *mqtt, const std::string &prefix) {
    this->mqtt_ = mqtt;
    this->topic_prefix_ = prefix;
  }
  /// Host name or address, optionally followed by :port. Without a broker MQTT stays off. Has to be called before setup().
  void set_mqtt_broker(const std::string &broker);
  /// Replaces the prefix of all topics, also of the online status. Has to be called before setup().
  void set_mqtt_topic(const std::string &topic);
  /// Additional topic which executes a command, for example a PV surplus signal. Has to be called before setup().
  void link_command(const char *command, const std::string &topic);
  /// Additional topic to which a value is sent, for example the power for an energy manager.
  void link_value(const char *value_topic, const std::string &topic);
  void enable_mqtt(bool enabled);
#endif

  void on_value(const aqua::Value &value) override;

 protected:
  struct Registration {
    const char *topic;
    ValueListener *listener;
  };
  /// One end of the bus with the task which serves it.
  struct Bus {
    AquaMQTT *parent;
    const char *name;
    aqua::FrameSource source;
    UartPort port;
    std::atomic<bool> failed{false};
  };

  bool start_task_(Bus &bus);
  static void task_(void *argument);
  void run_(Bus &bus);
  template<typename Link> [[noreturn]] void run_link_(UartPort &port);

  void update_clock_();
  void update_connection_(uint32_t now);
  void update_statistics_();
  void send_entity_(const char *topic, float number, const char *text);
#ifdef USE_MQTT
  void update_mqtt_();
#endif

  const bool listener_;
  aqua::BusState state_;
  Bus hmi_;
  Bus main_;
  aqua::OverrideControl control_{state_};
  aqua::Publisher publisher_{state_, *this, 0};
  std::vector<Registration> listeners_;

  uint32_t updated_at_{0};
  uint32_t second_at_{0};
  uint32_t statistics_at_{0};
  int8_t alive_[2]{-1, -1};  // last sent state, -1 before the first one

#ifdef USE_TIME
  time::RealTimeClock *time_{nullptr};
  bool clock_enabled_{true};
#endif
#ifdef USE_MQTT
  mqtt::MQTTClientComponent *mqtt_{nullptr};
  std::string topic_prefix_;
  bool mqtt_connected_{false};
  bool has_broker_{true};
  struct Link {
    const char *name;
    std::string topic;
  };
  std::vector<Link> command_links_;
  std::vector<Link> value_links_;
#endif
};

}  // namespace esphome::aquamqtt
