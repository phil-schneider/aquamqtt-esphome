#pragma once
// Half duplex UART on one wire with a separate pin which enables the transmitter.

#include <driver/gpio.h>
#include <driver/uart.h>

#include "aqua_links.h"

namespace esphome::aquamqtt {

struct UartConfig {
  int number;
  int rx_pin;
  int tx_pin;
  int enable_pin;
  int stop_bits;
};

class UartPort final : public aqua::UartPort {
 public:
  explicit UartPort(const UartConfig &config) : config_(config) {}

  /// Releases the wire. Called as early as possible.
  bool disable_transmitter();
  /// Has to be called by the task which uses the port, it also handles the interrupts on this core.
  bool begin();

  int read() override;
  void write(const uint8_t *data, size_t length) override;

  const UartConfig &config() const { return this->config_; }
  /// Has to be called before begin().
  void set_stop_bits(int stop_bits) { this->config_.stop_bits = stop_bits; }

 private:
  uart_port_t number_() const { return static_cast<uart_port_t>(this->config_.number); }
  gpio_num_t enable_pin_() const { return static_cast<gpio_num_t>(this->config_.enable_pin); }

  UartConfig config_;
};

}  // namespace esphome::aquamqtt
