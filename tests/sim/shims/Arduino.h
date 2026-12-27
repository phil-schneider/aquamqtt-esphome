#pragma once
// The part of Arduino and FreeRTOS which is used by AquaMQTT, on top of the simulated world.
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <string>

#include "world.h"

#define PROGMEM
#define F(text) text
#define strstr_P strstr
#define HIGH 1
#define LOW 0
#define OUTPUT 1
#define SERIAL_8N2 0
#define SERIAL_8N1 1
#define noInterrupts()
#define interrupts()
static constexpr uint8_t A4 = 11, A5 = 12;

class String : public std::string {
 public:
  using std::string::string;
  String() = default;
  String(const std::string &text) : std::string(text) {}
  bool isEmpty() const { return this->empty(); }
};

inline unsigned long millis() { return world::now_ms(); }
inline void digitalWrite(int, int) {}
inline void pinMode(int, int) {}
inline char *print_number(char *buffer, const char *format, auto... values) {
  sprintf(buffer, format, values...);
  return buffer;
}
inline char *dtostrf(double value, int width, int precision, char *buffer) {
  return print_number(buffer, "%*.*f", width, precision, value);
}
inline char *itoa(int value, char *buffer, int) { return print_number(buffer, "%d", value); }
inline char *ultoa(unsigned long value, char *buffer, int) { return print_number(buffer, "%lu", value); }

struct Console {
  template<typename... T> void print(const T &...) {}
  template<typename... T> void println(const T &...) {}
  template<typename... T> void printf(const T &...) {}
};
inline Console Serial;

struct SerialPort {
  world::Uart &uart;
  void begin(unsigned long, int, int, int) {}
  int available() { return this->uart.available(); }
  int read() { return this->uart.read(); }
  void write(uint8_t value) { this->uart.write(value); }
  void write(const uint8_t *data, size_t length) {
    for (size_t i = 0; i < length; i++)
      this->uart.write(data[i]);
  }
  void flush() { this->uart.flush(); }
};
inline SerialPort Serial1{world::hmi_uart}, Serial2{world::main_uart};

struct Esp {
  uint64_t getEfuseMac() { return 0x112233445566; }
};
inline Esp ESP;

// ---- FreeRTOS ----
using TaskHandle_t = world::Task *;
using SemaphoreHandle_t = int;
#define portMAX_DELAY 0xFFFFFFFF
#define pdTRUE 1
#define pdMS_TO_TICKS(ms) (ms)
#define eSetBits 1
inline SemaphoreHandle_t xSemaphoreCreateMutex() { return 1; }
inline int xSemaphoreTake(SemaphoreHandle_t, uint32_t) { return 1; }  // tasks are never interrupted
inline void xSemaphoreGive(SemaphoreHandle_t) {}
inline void vTaskDelay(uint32_t ticks) { world::delay_ticks(ticks); }
inline void xTaskNotifyIndexed(TaskHandle_t task, int, uint32_t bits, int) { world::notify_bits(task, bits); }
inline uint32_t ulTaskNotifyTake(int, uint32_t ticks) { return world::notify_take(ticks); }
inline void xTaskCreatePinnedToCore(void (*code)(void *), const char *, int, void *argument, int, TaskHandle_t *handle,
                                    int) {
  *handle = world::spawn([=] { code(argument); });
}
inline int uxTaskGetStackHighWaterMark(void *) { return 0; }
inline int xPortGetMinimumEverFreeHeapSize() { return 0; }
