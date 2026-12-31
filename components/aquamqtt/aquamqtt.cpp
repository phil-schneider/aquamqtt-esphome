#include "aquamqtt.h"

#include <cinttypes>
#include <cstring>

#ifdef USE_TIME
#include <esp_sntp.h>
#endif
#include <esp_task_wdt.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>

#include "esphome/components/network/util.h"
#include "esphome/core/hal.h"
#include "esphome/core/helpers.h"
#include "esphome/core/log.h"
#ifdef USE_WIFI
#include "esphome/components/wifi/wifi_component.h"
#endif

namespace esphome::aquamqtt {

static const char *const TAG = "aquamqtt";

static constexpr uint32_t STATISTICS_INTERVAL_MS = 30000;
static constexpr uint32_t TASK_STACK_SIZE = 4096;
/// Above the main loop of ESPHome, which may be busy with the network.
static constexpr UBaseType_t TASK_PRIORITY = 4;
static constexpr BaseType_t TASK_CORE = 1;
static_assert(configTICK_RATE_HZ == 1000, "The timing of the bus needs ticks of one millisecond");

#ifdef USE_MQTT
static constexpr char CONTROL_TOPIC[] = "ctrl/";
static constexpr char STATUS_TOPIC[] = "stats/lwlState";
/// Time to deliver the last message before the connection is closed.
static constexpr uint32_t DISCONNECT_DELAY_MS = 500;
#endif

AquaMQTT::AquaMQTT(bool listener, UartConfig hmi, UartConfig main)
    : listener_(listener),
      state_(!listener),
      hmi_{this, "aquamqtt_hmi", aqua::FrameSource::HMI, UartPort(hmi)},
      main_{this, "aquamqtt_main", aqua::FrameSource::MAIN, UartPort(main)} {}

void AquaMQTT::setup() {
  bool ok = this->hmi_.port.disable_transmitter() && this->main_.port.disable_transmitter();
  // With the passthrough jumpers both ports see the same bus, then one of them is enough
  ok = ok && (this->listener_ || this->start_task_(this->hmi_)) && this->start_task_(this->main_);
  if (!ok)
    this->mark_failed(LOG_STR("The bus could not be started"));
#ifdef USE_MQTT
  if (this->mqtt_ != nullptr) {
    this->mqtt_->subscribe(this->topic_prefix_ + CONTROL_TOPIC + "+", [this](StringRef topic, StringRef payload) {
      const std::string name(topic.c_str() + this->topic_prefix_.size() + strlen(CONTROL_TOPIC));
      this->execute(name, std::string(payload.c_str(), payload.size()));
    });
    for (const auto &link : this->command_links_) {
      this->mqtt_->subscribe(link.topic, [this, name = link.name](StringRef, StringRef payload) {
        this->execute(name, std::string(payload.c_str(), payload.size()));
      });
    }
  }
#endif
}

bool AquaMQTT::start_task_(Bus &bus) {
  return xTaskCreatePinnedToCore(AquaMQTT::task_, bus.name, TASK_STACK_SIZE, &bus, TASK_PRIORITY, nullptr,
                                 TASK_CORE) == pdPASS;
}

void AquaMQTT::task_(void *argument) {
  auto &bus = *static_cast<Bus *>(argument);
  bus.parent->run_(bus);
}

void AquaMQTT::run_(Bus &bus) {
  if (!bus.port.begin()) {
    bus.failed = true;
    vTaskDelete(nullptr);
  }
  // A blocked bus restarts the device, as in AquaMQTT
  esp_task_wdt_add(nullptr);
  if (this->listener_) {
    this->run_link_<aqua::ListenerLink>(bus.port);
  } else if (bus.source == aqua::FrameSource::HMI) {
    this->run_link_<aqua::HmiLink>(bus.port);
  } else {
    this->run_link_<aqua::MainLink>(bus.port);
  }
}

template<typename Link> void AquaMQTT::run_link_(UartPort &port) {
  Link link(port, this->state_);
  while (true) {
    esp_task_wdt_reset();
    link.loop(millis());
    vTaskDelay(pdMS_TO_TICKS(aqua::LOOP_DELAY_MS));
  }
}

void AquaMQTT::loop() {
  const uint32_t now = millis();
  if (now - this->updated_at_ < aqua::PUBLISH_INTERVAL_MS)
    return;
  this->updated_at_ = now;
  if (this->hmi_.failed || this->main_.failed) {
    this->mark_failed(LOG_STR("The UART could not be started"));
    return;
  }

  if (now - this->second_at_ >= 1000) {
    this->second_at_ = now;
    this->update_clock_();
    this->update_connection_(now);
  }
  if (now - this->statistics_at_ >= STATISTICS_INTERVAL_MS) {
    this->statistics_at_ = now;
    this->update_statistics_();
  }
#ifdef USE_MQTT
  this->update_mqtt_();
#endif
  if (this->control_.loop(now))
    ESP_LOGI(TAG, "PV mode ended by the timeout");

  char address[network::IP_ADDRESS_BUFFER_SIZE] = "";
  for (const auto &ip : network::get_ip_addresses()) {
    if (ip.is_set()) {
      ip.str_to(address);
      break;
    }
  }
  int rssi = 0;
#ifdef USE_WIFI
  if (wifi::global_wifi_component != nullptr && wifi::global_wifi_component->is_connected())
    rssi = wifi::global_wifi_component->wifi_rssi();
#endif
  this->publisher_.loop(now, address, rssi, this->listener_);
}

void AquaMQTT::update_clock_() {
#ifdef USE_TIME
  if (this->time_ == nullptr || !this->clock_enabled_)
    return;
  // Without a valid time the clock of the HMI is used
  const auto time = this->time_->now();
  if (time.is_valid())
    this->state_.set_clock({time.second, time.minute, time.hour, time.day_of_month, time.month, time.year});
#endif
}

void AquaMQTT::set_clock_enabled(bool enabled) {
#ifdef USE_TIME
  this->clock_enabled_ = enabled;
  if (!enabled)
    this->state_.clear_clock();
#endif
}

void AquaMQTT::set_time_server(const char *server) {
#ifdef USE_TIME
  if (*server == '\0')
    return;
  ESP_LOGCONFIG(TAG, "Time server: %s", server);
  esp_sntp_setservername(0, server);
#endif
}

void AquaMQTT::update_connection_(uint32_t now) {
  const struct {
    aqua::FrameSource source;
    const char *topic;
  } sources[] = {{aqua::FrameSource::HMI, "hmi/connected"}, {aqua::FrameSource::MAIN, "main/connected"}};
  for (size_t i = 0; i < 2; i++) {
    const bool alive = this->state_.is_alive(sources[i].source, now);
    // Wait for the first frames before a missing connection is reported
    if (alive == this->alive_[i] || (!alive && now < aqua::STALE_AFTER_MS))
      continue;
    if (!alive) {
      ESP_LOGW(TAG, "No data: %s", sources[i].topic);
    }
    this->alive_[i] = alive;
    this->send_entity_(sources[i].topic, alive, alive ? "1" : "0");
  }
}

void AquaMQTT::update_statistics_() {
  const auto send = [this](const char *topic, uint32_t value) {
    char text[12];
    snprintf(text, sizeof(text), "%" PRIu32, value);
    this->send_entity_(topic, value, text);
  };
  const auto hmi = this->state_.statistics(aqua::FrameSource::HMI);
  send("stats/hmi/msgHandled", hmi.handled);
  send("stats/hmi/msgCRCNOK", hmi.crc_failed);
  send("stats/hmi/droppedBytes", hmi.dropped_bytes);
  const auto main = this->state_.statistics(aqua::FrameSource::MAIN);
  send("stats/main/msgHandled", main.handled);
  send("stats/main/msgCRCNOK", main.crc_failed);
  send("stats/main/droppedBytes", main.dropped_bytes);
}

void AquaMQTT::send_entity_(const char *topic, float number, const char *text) {
  this->on_value(aqua::Value{topic, text, number, false, false});
}

void AquaMQTT::on_value(const aqua::Value &value) {
  for (const auto &registration : this->listeners_) {
    if (strcmp(registration.topic, value.topic) == 0)
      registration.listener->on_value(value);
  }
#ifdef USE_MQTT
  if (!value.mqtt || !this->mqtt_connected_)
    return;
  this->mqtt_->publish(this->topic_prefix_ + value.topic, value.text, strlen(value.text), 0, value.retained);
  // With the protocol NEXT the power of the heat pump is only known as the total power
  const bool next = this->state_.protocol() == aqua::message::PROTOCOL_NEXT;
  const char *const name = next && strcmp(value.topic, "energy/powerTotal") == 0 ? "energy/powerHeatpump" : value.topic;
  for (const auto &link : this->value_links_) {
    if (strcmp(link.name, name) == 0)
      this->mqtt_->publish(link.topic, value.text, strlen(value.text), 0, false);
  }
#endif
}

void AquaMQTT::execute(const std::string &name, const std::string &value) {
  if (this->listener_) {
    ESP_LOGW(TAG, "Command %s ignored, settings can not be changed in listener mode", name.c_str());
    return;
  }
  switch (this->control_.execute(name, value, millis())) {
    case aqua::CommandResult::OK:
      ESP_LOGI(TAG, "Command %s: '%s'", name.c_str(), value.c_str());
      break;
    case aqua::CommandResult::UNKNOWN_COMMAND:
      ESP_LOGW(TAG, "Unknown command %s", name.c_str());
      break;
    case aqua::CommandResult::INVALID_VALUE:
      ESP_LOGW(TAG, "Invalid value for command %s: '%s'", name.c_str(), value.c_str());
      break;
  }
}

#ifdef USE_MQTT
void AquaMQTT::update_mqtt_() {
  if (this->mqtt_ == nullptr)
    return;
  const bool connected = this->mqtt_->is_connected();
  if (connected && !this->mqtt_connected_)
    this->publisher_.republish();
  this->mqtt_connected_ = connected;
}

static std::string trim(const std::string &text) {
  const size_t first = text.find_first_not_of(' ');
  return first == std::string::npos ? "" : text.substr(first, text.find_last_not_of(' ') - first + 1);
}

void AquaMQTT::set_mqtt_broker(const std::string &broker) {
  if (this->mqtt_ == nullptr)
    return;
  std::string address = trim(broker);
  const size_t colon = address.find(':');
  // More than one colon is an IPv6 address
  if (colon != std::string::npos && colon == address.rfind(':')) {
    const auto port = parse_number<uint16_t>(address.substr(colon + 1));
    if (!port.has_value() || *port == 0) {
      ESP_LOGE(TAG, "The MQTT broker '%s' has an invalid port", broker.c_str());
      address.clear();
    } else {
      address.resize(colon);
      this->mqtt_->set_broker_port(*port);
    }
  }
  this->has_broker_ = !address.empty();
  this->mqtt_->set_broker_address(address);
}

/// Values can not be sent to a topic with a wildcard.
static bool has_wildcard(const std::string &topic) {
  if (topic.find_first_of("+#") == std::string::npos)
    return false;
  ESP_LOGE(TAG, "The MQTT topic '%s' is ignored, + and # are not possible", topic.c_str());
  return true;
}

void AquaMQTT::set_mqtt_topic(const std::string &topic) {
  std::string prefix = trim(topic);
  prefix.resize(prefix.find_last_not_of('/') + 1);
  if (this->mqtt_ == nullptr || prefix.empty() || has_wildcard(prefix))
    return;
  this->topic_prefix_ = prefix + "/";
  const std::string status = this->topic_prefix_ + STATUS_TOPIC;
  this->mqtt_->set_birth_message({.topic = status, .payload = "ONLINE", .qos = 1, .retain = true});
  this->mqtt_->set_last_will({.topic = status, .payload = "OFFLINE", .qos = 1, .retain = true});
  this->mqtt_->set_shutdown_message({.topic = status, .payload = "OFFLINE", .qos = 1, .retain = true});
}

void AquaMQTT::link_command(const char *command, const std::string &topic) {
  const std::string name = trim(topic);
  if (!name.empty() && !has_wildcard(name))
    this->command_links_.push_back({command, name});
}

void AquaMQTT::link_value(const char *value_topic, const std::string &topic) {
  const std::string name = trim(topic);
  if (!name.empty() && !has_wildcard(name))
    this->value_links_.push_back({value_topic, name});
}

void AquaMQTT::enable_mqtt(bool enabled) {
  if (this->mqtt_ == nullptr || !this->has_broker_)
    return;
  if (enabled) {
    this->cancel_timeout("mqtt");
    this->mqtt_->enable();
    return;
  }
  // The broker only sends the last will if the connection is lost
  if (this->mqtt_->is_connected())
    this->mqtt_->publish(this->topic_prefix_ + STATUS_TOPIC, std::string("OFFLINE"), 1, true);
  this->set_timeout("mqtt", DISCONNECT_DELAY_MS, [this]() { this->mqtt_->disable(); });
}
#endif

void AquaMQTT::dump_config() {
  ESP_LOGCONFIG(TAG,
                "AquaMQTT:\n"
                "  Mode: %s",
                this->listener_ ? "listener" : "man in the middle");
  for (const auto *bus : {&this->hmi_, &this->main_}) {
    const auto &config = bus->port.config();
    ESP_LOGCONFIG(TAG, "  %s: UART%d, RX GPIO%d, TX GPIO%d, enable GPIO%d, stop bits %d", bus->name, config.number,
                  config.rx_pin, config.tx_pin, config.enable_pin, config.stop_bits);
  }
}

}  // namespace esphome::aquamqtt
