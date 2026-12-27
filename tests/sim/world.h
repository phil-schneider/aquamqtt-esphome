#pragma once
// Deterministic simulation in virtual time: tasks, the two one-wire busses, the HMI and the main controller.
// The original AquaMQTT and the ESPHome port run in the same world, only the code between the busses differs.

#include <cstdint>
#include <deque>
#include <functional>
#include <map>
#include <string>
#include <vector>

namespace world {

using Micros = uint64_t;

Micros now_us();
inline uint32_t now_ms() { return now_us() / 1000; }

// ---- cooperative tasks, computing takes no time ----
struct Task;
Task *spawn(std::function<void()> body);
Task *current_task();
void sleep_until(Micros time);
/// Same rounding as FreeRTOS with a tick of 1 ms.
void delay_ticks(uint32_t ticks);
void notify_bits(Task *task, uint32_t bits);
uint32_t notify_take(uint32_t ticks);

// ---- serial port of AquaMQTT ----
class Uart {
 public:
  explicit Uart(int bus) : bus_(bus) {}
  size_t available() const { return this->rx_.size(); }
  int read();
  void write(uint8_t value);  // queues the byte
  void flush();               // waits until everything is sent
  void receive(uint8_t value) { this->rx_.push_back(value); }

 private:
  int bus_;
  Micros tx_end_{0};
  std::deque<uint8_t> rx_;
};
extern Uart hmi_uart, main_uart;

// ---- network ----
struct Command {
  std::string name, payload;
};
extern bool broker_online;
extern std::deque<Command> commands;
void trace_mqtt(const std::string &topic, const std::string &payload, bool retained);
void trace_entity(const std::string &topic, const std::string &payload);

struct ClockTime {
  int second, minute, hour, day, month, year;
};

struct Options {
  bool listener{false};
  uint32_t millis_offset{0};
};
extern Options options;

/// Implemented by the firmware under test.
void firmware_start();
void firmware_set_clock(const ClockTime &time);

}  // namespace world
