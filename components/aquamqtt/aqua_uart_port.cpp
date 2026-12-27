#include "aqua_uart_port.h"

namespace esphome::aquamqtt {

static constexpr int BAUD_RATE = 9550;
static constexpr int RX_BUFFER_SIZE = 256;
/// The longest frame takes about 80 ms.
static constexpr TickType_t TX_TIMEOUT = pdMS_TO_TICKS(200);

bool UartPort::disable_transmitter() {
  const gpio_config_t pin{
      .pin_bit_mask = 1ULL << this->config_.enable_pin,
      .mode = GPIO_MODE_OUTPUT,
      .pull_up_en = GPIO_PULLUP_DISABLE,
      .pull_down_en = GPIO_PULLDOWN_DISABLE,
      .intr_type = GPIO_INTR_DISABLE,
  };
  // The level is set first, so that the output never starts with the wrong one
  return gpio_set_level(this->enable_pin_(), 0) == ESP_OK && gpio_config(&pin) == ESP_OK;
}

bool UartPort::begin() {
  uart_config_t config{};
  config.baud_rate = BAUD_RATE;
  config.data_bits = UART_DATA_8_BITS;
  config.parity = UART_PARITY_DISABLE;
  config.stop_bits = this->config_.stop_bits == 1 ? UART_STOP_BITS_1 : UART_STOP_BITS_2;
  config.flow_ctrl = UART_HW_FLOWCTRL_DISABLE;
  config.source_clk = UART_SCLK_DEFAULT;

  const uart_port_t number = this->number_();
  // Without a transmit buffer uart_write_bytes() copies into the hardware fifo. The threshold of one byte delivers
  // each byte at once, the answer to a request must not wait.
  return uart_driver_install(number, RX_BUFFER_SIZE, 0, 0, nullptr, 0) == ESP_OK &&
         uart_param_config(number, &config) == ESP_OK &&
         uart_set_pin(number, this->config_.tx_pin, this->config_.rx_pin, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE) ==
             ESP_OK &&
         uart_set_rx_full_threshold(number, 1) == ESP_OK && uart_flush_input(number) == ESP_OK;
}

int UartPort::read() {
  uint8_t value;
  return uart_read_bytes(this->number_(), &value, 1, 0) == 1 ? value : -1;
}

void UartPort::write(const uint8_t *data, size_t length) {
  gpio_set_level(this->enable_pin_(), 1);
  uart_write_bytes(this->number_(), data, length);
  uart_wait_tx_done(this->number_(), TX_TIMEOUT);
  gpio_set_level(this->enable_pin_(), 0);
}

}  // namespace esphome::aquamqtt
