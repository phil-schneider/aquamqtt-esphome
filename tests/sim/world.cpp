// Reads a scenario from stdin and writes a trace to stdout, see tests/simulation.py for the commands.
#include "world.h"

#include <ucontext.h>

#include <cstdio>
#include <cstdlib>
#include <ctime>
#include <iostream>
#include <memory>
#include <optional>
#include <sstream>

namespace world {

static constexpr Micros BYTE_US = 1152;  // 11 bits with 9550 baud
static constexpr Micros FOREVER = ~0ULL;

static Micros time_us = 0;
Micros now_us() { return time_us; }

// ---- tasks ----
struct Task {
  std::function<void()> body;
  ucontext_t context;
  std::unique_ptr<char[]> stack;
  Micros wake{0};
  uint32_t bits{0};
  bool waits_for_bits{false};
};
static std::vector<std::unique_ptr<Task>> tasks;
static ucontext_t scheduler;
static Task *running = nullptr;

static void task_entry() {
  running->body();
  running->wake = FOREVER;
  swapcontext(&running->context, &scheduler);
}

Task *spawn(std::function<void()> body) {
  static constexpr size_t STACK = 512 * 1024;
  auto task = std::make_unique<Task>();
  task->body = std::move(body);
  task->stack = std::make_unique<char[]>(STACK);
  task->wake = time_us;
  getcontext(&task->context);
  task->context.uc_stack.ss_sp = task->stack.get();
  task->context.uc_stack.ss_size = STACK;
  task->context.uc_link = nullptr;
  makecontext(&task->context, task_entry, 0);
  tasks.push_back(std::move(task));
  return tasks.back().get();
}

Task *current_task() { return running; }

void sleep_until(Micros time) {
  running->wake = time;
  swapcontext(&running->context, &scheduler);
}

void delay_ticks(uint32_t ticks) { sleep_until((time_us / 1000 + ticks) * 1000); }

void notify_bits(Task *task, uint32_t bits) {
  task->bits |= bits;
  if (task->waits_for_bits)
    task->wake = time_us;
}

uint32_t notify_take(uint32_t ticks) {
  if (running->bits == 0) {
    running->waits_for_bits = true;
    delay_ticks(ticks);
    running->waits_for_bits = false;
  }
  const uint32_t bits = running->bits;
  running->bits = 0;
  return bits;
}

// ---- events ----
static std::multimap<Micros, std::function<void()>> events;
static void at(Micros time, std::function<void()> action) { events.emplace(time, std::move(action)); }

// ---- wires ----
enum Bus { HMI_BUS, MAIN_BUS };
enum Sender { AQUA, HMI, MAIN };
static const char *const BUS_NAMES[] = {"hmi", "main"};
static const char *const SENDER_NAMES[] = {"aqua", "hmi", "main"};

Options options;
Uart hmi_uart(HMI_BUS), main_uart(MAIN_BUS);
static bool loopback = false;
static void hmi_receive(uint8_t value);
static void main_receive(uint8_t value);

struct Burst {
  Micros start{0}, end{0};
  std::string bytes;
};
struct Wire {
  Burst bursts[3];  // by sender
  uint32_t drop{0};
  uint32_t flip{0};
};
static Wire wires[2];

static void finish_burst(int bus, int sender) {
  Burst &burst = wires[bus].bursts[sender];
  if (burst.bytes.empty())
    return;
  printf("tx %s %s %llu %llu ", BUS_NAMES[bus], SENDER_NAMES[sender], (unsigned long long) burst.start,
         (unsigned long long) burst.end);
  for (uint8_t value : burst.bytes)
    printf("%02x", value);
  printf("\n");
  burst.bytes.clear();
}

/// Has to be called when the transmission starts.
static void transmit(int bus, Sender sender, uint8_t value) {
  Wire &wire = wires[bus];
  bool collision = false;
  for (int other : {AQUA, HMI, MAIN}) {
    if (other == sender || time_us >= wire.bursts[other].end)
      continue;
    printf("collision %s %llu %s %s\n", BUS_NAMES[bus], (unsigned long long) time_us, SENDER_NAMES[other],
           SENDER_NAMES[sender]);
    collision = true;
  }
  Burst &burst = wire.bursts[sender];
  if (time_us != burst.end)
    finish_burst(bus, sender);
  if (burst.bytes.empty())
    burst.start = time_us;
  burst.bytes.push_back(value);
  burst.end = time_us + BYTE_US;

  if (wire.drop > 0) {
    wire.drop--;
    return;
  }
  if (collision)
    value ^= 0x5A;
  if (wire.flip > 0) {
    wire.flip--;
    value ^= 0x10;
  }
  at(time_us + BYTE_US, [=] {
    // The listener is connected to the common wire
    Uart &aqua = bus == HMI_BUS ? hmi_uart : main_uart;
    if (sender != AQUA || loopback)
      aqua.receive(value);
    if (sender != HMI && (bus == HMI_BUS || options.listener))
      hmi_receive(value);
    if (sender != MAIN && bus == MAIN_BUS)
      main_receive(value);
  });
}

static void transmit_all(int bus, Sender sender, const std::string &bytes) {
  for (size_t i = 0; i < bytes.size(); i++) {
    const uint8_t value = bytes[i];
    if (i == 0) {
      transmit(bus, sender, value);
    } else {
      at(time_us + i * BYTE_US, [=] { transmit(bus, sender, value); });
    }
  }
}

int Uart::read() {
  if (this->rx_.empty())
    return -1;
  const uint8_t value = this->rx_.front();
  this->rx_.pop_front();
  return value;
}

void Uart::write(uint8_t value) {
  const Micros start = std::max(time_us, this->tx_end_);
  this->tx_end_ = start + BYTE_US;
  const int bus = this->bus_;
  if (start == time_us) {
    transmit(bus, AQUA, value);
  } else {
    at(start, [=] { transmit(bus, AQUA, value); });
  }
}

void Uart::flush() {
  if (this->tx_end_ > time_us)
    sleep_until(this->tx_end_);
}

// ---- checksums, independent of the code under test ----
static bool use_crc16 = false;
static std::string with_checksum(const std::string &payload) {
  uint16_t crc = 0xFFFF;
  uint8_t exclusive_or = 0;
  for (uint8_t value : payload) {
    exclusive_or ^= value;
    crc ^= value << 8;
    for (int bit = 0; bit < 8; bit++)
      crc = crc & 0x8000 ? (crc << 1) ^ 0x1021 : crc << 1;
  }
  std::string result = payload;
  if (use_crc16) {
    result.push_back(crc >> 8);
    result.push_back(crc & 0xFF);
  } else {
    result.push_back(exclusive_or);
  }
  return result;
}

// ---- HMI: answers a request with its settings ----
static std::string hmi_payload;
static bool hmi_powered = true;
static Micros hmi_delay = 5000;
static Micros hmi_last_byte = 0;

static void hmi_receive(uint8_t value) {
  const bool request = value == 194 && (hmi_last_byte == 0 || time_us - hmi_last_byte > 20000);
  hmi_last_byte = time_us;
  if (request && hmi_powered && !hmi_payload.empty())
    at(time_us + hmi_delay, [] {
      transmit_all(options.listener ? MAIN_BUS : HMI_BUS, HMI, with_checksum(hmi_payload));
    });
}

// ---- main controller: sends one frame per slot and requests the settings ----
static std::map<int, std::string> main_payloads;
static bool main_powered = true;
static bool odyssee = false;
static Micros slot_us = 100000;

static void main_receive(uint8_t) {}

static void main_slot(size_t index) {
  static const std::vector<int> ORDER = {67, 193, 74, 194};
  static const std::vector<int> ORDER_ODYSSEE = {67, 217, 193, 194, 74};
  const auto &order = odyssee ? ORDER_ODYSSEE : ORDER;
  // slots of missing frames are skipped
  while (order[index] != 194 && main_payloads[order[index]].empty())
    index = (index + 1) % order.size();
  if (main_powered) {
    const char id = order[index];
    transmit_all(MAIN_BUS, MAIN, order[index] == 194 ? std::string(1, id)
                                                     : id + with_checksum(main_payloads[order[index]]));
  }
  index = (index + 1) % order.size();
  at(time_us + slot_us, [=] { main_slot(index); });
}

// ---- network ----
bool broker_online = true;
std::deque<Command> commands;
static std::string one_line(std::string text) {
  for (char &value : text)
    value = value == '\n' ? '?' : value;
  return text;
}
void trace_mqtt(const std::string &topic, const std::string &payload, bool retained) {
  printf("mqtt %llu %d %s\t%s\n", (unsigned long long) time_us, retained, topic.c_str(), one_line(payload).c_str());
}
void trace_entity(const std::string &topic, const std::string &payload) {
  printf("entity %llu 0 %s\t%s\n", (unsigned long long) time_us, topic.c_str(), one_line(payload).c_str());
}

static std::optional<time_t> clock_base;
static void clock_tick() {
  if (clock_base) {
    const time_t seconds = *clock_base + time_us / 1000000;
    tm parts;
    gmtime_r(&seconds, &parts);
    firmware_set_clock({parts.tm_sec, parts.tm_min, parts.tm_hour, parts.tm_mday, parts.tm_mon + 1,
                        parts.tm_year + 1900});
  }
  at(time_us + 1000000, clock_tick);
}

// ---- scenario ----
static std::string from_hex(const std::string &text) {
  std::string result;
  for (size_t i = 0; i + 1 < text.size(); i += 2)
    result.push_back(strtoul(text.substr(i, 2).c_str(), nullptr, 16));
  return result;
}

static int bus_by_name(const std::string &name) { return name == "hmi" ? HMI_BUS : MAIN_BUS; }

static void run_command(const std::string &line) {
  std::istringstream in(line);
  std::string command, name, value;
  in >> command >> name;
  if (command == "main") {
    in >> value;
    main_payloads[std::stoi(name)] = from_hex(value);
  } else if (command == "hmi") {
    hmi_payload = from_hex(name);
  } else if (command == "power") {
    in >> value;
    (name == "hmi" ? hmi_powered : main_powered) = value == "1";
  } else if (command == "command") {
    std::getline(in >> std::ws, value);
    commands.push_back({name, value});
  } else if (command == "noise") {
    in >> value;
    transmit_all(bus_by_name(name), name == "hmi" ? HMI : MAIN, from_hex(value));
  } else if (command == "drop") {
    in >> wires[bus_by_name(name)].drop;
  } else if (command == "flip") {
    in >> wires[bus_by_name(name)].flip;
  } else if (command == "broker") {
    broker_online = name == "1";
  } else if (command == "clock") {
    clock_base = std::stoll(name) - time_us / 1000000;
  } else {
    fprintf(stderr, "unknown command: %s\n", line.c_str());
    exit(2);
  }
}

static int run() {
  Micros duration = 10000000, boot = 0, main_start = 0;
  std::string line, word;
  while (std::getline(std::cin, line)) {
    std::istringstream in(line);
    if (!(in >> word))
      continue;
    uint64_t number = 0;
    if (word == "at") {
      in >> number;
      std::getline(in >> std::ws, line);
      at(number * 1000, [line] { run_command(line); });
      continue;
    }
    in >> number;
    if (word == "duration_ms") {
      duration = number * 1000;
    } else if (word == "boot_ms") {
      boot = number * 1000;
    } else if (word == "main_start_us") {
      main_start = number;
    } else if (word == "crc16") {
      use_crc16 = number;
    } else if (word == "loopback") {
      loopback = number;
    } else if (word == "odyssee") {
      odyssee = number;
    } else if (word == "listener") {
      options.listener = number;
    } else if (word == "millis_offset") {
      options.millis_offset = number;
    } else if (word == "hmi_delay_us") {
      hmi_delay = number;
    } else if (word == "slot_ms") {
      slot_us = number * 1000;
    } else {
      fprintf(stderr, "unknown option: %s\n", line.c_str());
      return 2;
    }
  }
  at(main_start, [] { main_slot(0); });
  at(boot, firmware_start);
  at(boot, clock_tick);

  while (true) {
    Task *next = nullptr;
    for (auto &task : tasks) {
      if (next == nullptr || task->wake < next->wake)
        next = task.get();
    }
    const Micros task_time = next != nullptr ? next->wake : FOREVER;
    const Micros event_time = events.empty() ? FOREVER : events.begin()->first;
    if (std::min(task_time, event_time) > duration)
      break;
    if (event_time <= task_time) {
      time_us = event_time;
      auto action = std::move(events.begin()->second);
      events.erase(events.begin());
      action();
    } else {
      time_us = std::max(time_us, task_time);
      running = next;
      swapcontext(&scheduler, &next->context);
      running = nullptr;
    }
  }
  for (int bus : {HMI_BUS, MAIN_BUS}) {
    for (int sender : {AQUA, HMI, MAIN}) {
      // the last one may be incomplete
      if (wires[bus].bursts[sender].end < duration - 5000)
        finish_burst(bus, sender);
    }
  }
  return 0;
}

}  // namespace world

int main() {
  const int result = world::run();
  fflush(stdout);
  _Exit(result);  // the tasks never end
}
