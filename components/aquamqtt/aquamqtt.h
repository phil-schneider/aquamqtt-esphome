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
  void set_pv_timeout(uint32_t timeout_ms) { this->control_.set_pv_timeout(timeout_ms); }

#ifdef USE_TIME
  void set_time(time::RealTimeClock *time) { this->time_ = time; }
#endif
#ifdef USE_MQTT
  void set_mqtt(mqtt::MQTTClientComponent *mqtt, const std::string &prefix) {
    this->mqtt_ = mqtt;
    this->topic_prefix_ = prefix;
  }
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
#endif
#ifdef USE_MQTT
  mqtt::MQTTClientComponent *mqtt_{nullptr};
  std::string topic_prefix_;
  bool mqtt_connected_{false};
#endif
};

}  // namespace esphome::aquamqtt
