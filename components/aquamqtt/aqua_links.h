#pragma once
// Both halves of the man in the middle. AquaMQTT acts as HMI towards the main controller and as main controller
// towards the HMI. Derived from AquaMQTT (src/task), Apache License 2.0. Free of hardware dependencies.

#include "aqua_state.h"

namespace aqua {

/// Pause between two calls of loop().
static constexpr uint32_t LOOP_DELAY_MS = 5;

class UartPort {
 public:
  virtual ~UartPort() = default;
  /// Returns the next received byte or -1.
  virtual int read() = 0;
  /// Sends the data and returns after the last bit left the wire.
  virtual void write(const uint8_t *data, size_t length) = 0;

  void flush_input() {
    while (this->read() >= 0) {
    }
  }
};

/// Reads the main controller and answers its requests for the HMI frame (194).
class MainLink {
 public:
  MainLink(UartPort &port, BusState &state) : port_(port), state_(state) {}
  void loop(uint32_t now);

 private:
  /// Bytes of a frame follow each other without a gap, a request is sent in its own time slot.
  static constexpr uint32_t REQUEST_GAP_MS = 20;
  bool is_hmi_request_(uint8_t value, uint32_t now) const;
  void send_hmi_frame_();

  UartPort &port_;
  BusState &state_;
  FrameBuffer buffer_;
  uint8_t previous_frames_[2]{};  // identifiers, oldest first
  uint32_t last_byte_at_{0};
};

/// Requests the HMI frame (194) and sends the frames of the main controller to the HMI, one per time slot.
class HmiLink {
 public:
  HmiLink(UartPort &port, BusState &state) : port_(port), state_(state) {}
  void loop(uint32_t now);

 private:
  void receive_(uint8_t value, uint32_t now);
  void request_hmi_frame_(uint32_t now);
  void send_frame_(uint8_t frame_id);
  void send_error_frame_();
  uint8_t next_slot_() const;

  UartPort &port_;
  BusState &state_;
  FrameBuffer buffer_;
  uint8_t slot_{0};  // frame identifier of the current time slot, 0 before the first one
  uint8_t previous_slot_{0};
  uint32_t slot_started_at_{0};
  uint8_t last_error_request_{UINT8_MAX};
};

/// Only reads the bus. Used if the HMI and the main controller are still connected with each other.
class ListenerLink {
 public:
  ListenerLink(UartPort &port, BusState &state) : port_(port), state_(state) {}
  void loop(uint32_t now);

 private:
  UartPort &port_;
  BusState &state_;
  FrameBuffer buffer_;
};

}  // namespace aqua
