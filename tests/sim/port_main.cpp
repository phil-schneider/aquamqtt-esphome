// Runs the core of the ESPHome component in the simulated world.
#include "aqua_control.h"
#include "aqua_links.h"
#include "aqua_publisher.h"
#include "world.h"

using namespace aqua;

namespace {

struct Port : UartPort {
  explicit Port(world::Uart &uart) : uart(uart) {}
  int read() override { return this->uart.read(); }
  void write(const uint8_t *data, size_t length) override {
    for (size_t i = 0; i < length; i++)
      this->uart.write(data[i]);
    this->uart.flush();
  }
  world::Uart &uart;
};

struct Sink : ValueSink {
  void on_value(const Value &value) override {
    if (!value.mqtt) {
      world::trace_entity(value.topic, value.text);
    } else if (world::broker_online) {
      world::trace_mqtt(std::string("aquamqtt/") + value.topic, value.text, value.retained);
    }
  }
};

uint32_t millis() { return world::now_ms() + world::options.millis_offset; }

BusState *state;

template<typename Link> void run_link(world::Uart &uart, uint32_t delay) {
  world::spawn([&uart, delay] {
    Port port(uart);
    Link link(port, *state);
    while (true) {
      link.loop(millis());
      world::delay_ticks(delay);
    }
  });
}

void run_main_loop() {
  OverrideControl control(*state);
  Sink sink;
  Publisher publisher(*state, sink, millis());
  bool connected = false;
  while (true) {
    if (world::broker_online && !connected)
      publisher.republish();
    connected = world::broker_online;
    while (connected && !world::commands.empty()) {
      const auto command = world::commands.front();
      world::commands.pop_front();
      if (command.name == "pvTimeout") {  // a setting of the component
        control.set_pv_timeout(std::stoul(command.payload));
      } else {
        control.execute(command.name, command.payload, millis());
      }
    }
    control.loop(millis());
    publisher.loop(millis(), "192.168.1.50", -60, world::options.listener);
    world::delay_ticks(PUBLISH_INTERVAL_MS);
  }
}

}  // namespace

void world::firmware_start() {
  state = new BusState(!options.listener);
  if (options.listener) {
    run_link<ListenerLink>(main_uart, LOOP_DELAY_MS);
  } else {
    run_link<HmiLink>(hmi_uart, LOOP_DELAY_MS);
    run_link<MainLink>(main_uart, LOOP_DELAY_MS);
  }
  spawn(run_main_loop);
}

void world::firmware_set_clock(const ClockTime &time) {
  state->set_clock({uint8_t(time.second), uint8_t(time.minute), uint8_t(time.hour), uint8_t(time.day),
                    uint8_t(time.month), uint16_t(time.year)});
}
