#pragma once
// Last known frames of both controllers and the overrides which are applied to them.
// Derived from AquaMQTT (src/state), Apache License 2.0. Free of hardware dependencies, thread safe.

#include <mutex>
#include <optional>

#include "aqua_frame_buffer.h"

namespace aqua {

static constexpr float MAX_WATER_TEMPERATURE = 62.0f;
static constexpr float ABSENCE_WATER_TEMPERATURE = 20.0f;
/// A controller which was not heard for this long is reported as disconnected.
static constexpr uint32_t STALE_AFTER_MS = 30000;

enum class PvMode : uint8_t { DEFAULT, HEAT_PUMP, HEAT_ELEMENT, FULL };
const char *pv_mode_to_string(PvMode mode);

struct Clock {
  uint8_t second, minute, hour, day, month;
  uint16_t year;
};

struct Overrides {
  std::optional<message::HMIOperationMode> operation_mode;
  std::optional<message::HMIOperationType> operation_type;
  std::optional<float> target_temperature;
  std::optional<bool> heating_element;
  std::optional<bool> emergency_mode;
  std::optional<message::HMIInstallation> installation;
  std::optional<message::HMIFanExhaust> fan_exhaust;
  std::optional<message::HMIAirDuctConfig> air_duct;
  bool pv_heat_pump{false};
  bool pv_heat_element{false};

  PvMode pv_mode() const;
};

/// Applies the overrides to a HMI frame (194) before it is sent to the main controller.
void apply_hmi_overrides(uint8_t *payload, message::ProtocolVersion version, const Overrides &overrides,
                         const std::optional<Clock> &clock);
/// Lets the HMI show the PV and solar icon by changing the main frame (193).
void apply_main_overrides(uint8_t *payload, message::ProtocolVersion version, const Overrides &overrides);

enum class FrameSource : uint8_t { HMI, MAIN };

struct FrameCopy {
  uint8_t payload[message::HEATPUMP_MAX_FRAME_LENGTH + 3];
  size_t length{0};
  message::ProtocolVersion version{message::PROTOCOL_UNKNOWN};
  message::ProtocolChecksum checksum{message::CHECKSUM_TYPE_UNKNOWN};
};

class BusState {
 public:
  /// In listener mode frames are never changed.
  explicit BusState(bool allow_overrides = true) : allow_overrides_(allow_overrides) {}

  void store_frame(const Frame &frame, uint32_t now);

  /// The frame as it was received.
  FrameCopy get_received(uint8_t frame_id) const;
  /// The frame as it is forwarded to the other controller.
  FrameCopy get_forwarded(uint8_t frame_id) const;

  message::ProtocolVersion protocol() const;
  /// True if a frame of this controller was received recently.
  bool is_alive(FrameSource source, uint32_t now) const;

  Overrides overrides() const;
  template<typename F> void change_overrides(F &&change) {
    std::lock_guard<std::mutex> guard(this->mutex_);
    change(this->overrides_);
  }
  void set_clock(const Clock &clock);
  /// The clock of the HMI is used again.
  void clear_clock();
  bool overrides_clock() const;

  void set_statistics(FrameSource source, const BufferStatistics &statistics);
  BufferStatistics statistics(FrameSource source) const;

 private:
  static constexpr size_t FRAMES = 5;
  static int index_(uint8_t frame_id);

  struct Slot {
    uint8_t payload[message::HEATPUMP_MAX_FRAME_LENGTH]{};
    bool received{false};
  };
  FrameCopy copy_(uint8_t frame_id) const;

  mutable std::mutex mutex_;
  const bool allow_overrides_;
  Slot slots_[FRAMES];
  message::ProtocolVersion version_{message::PROTOCOL_UNKNOWN};
  message::ProtocolChecksum checksum_{message::CHECKSUM_TYPE_UNKNOWN};
  Overrides overrides_{};
  std::optional<Clock> clock_;
  std::optional<uint32_t> last_received_[2];
  BufferStatistics statistics_[2];
};

}  // namespace aqua
