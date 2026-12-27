#pragma once
// Splits the byte stream of the heat pump bus into validated frames.
// Derived from AquaMQTT (src/buffer/FrameBuffer), Apache License 2.0. Free of hardware dependencies.

#include <cstddef>
#include <cstdint>

#include "aqua_protocol.h"

namespace aqua {

uint16_t crc16_ccitt(const uint8_t *data, size_t length);

/// Appends the checksum to data[0..length) and returns the number of bytes added.
size_t append_checksum(uint8_t *data, size_t length, const uint8_t *payload, size_t payload_length,
                       message::ProtocolChecksum type);

struct BufferStatistics {
  uint32_t handled{0};
  uint32_t unhandled{0};
  uint32_t crc_failed{0};
  uint32_t dropped_bytes{0};
  uint32_t sent{0};
};

struct Frame {
  uint8_t id;
  uint8_t length;
  const uint8_t *payload;  // valid until the next call on the buffer
  message::ProtocolVersion version;
  message::ProtocolChecksum checksum;
};

class FrameBuffer {
 public:
  void push(uint8_t value);
  /// Returns true if a complete and valid frame was taken out of the buffer. Call until it returns false.
  bool pop_frame(Frame &frame);
  /// Drops everything except the byte which was pushed last.
  void keep_last();
  /// True while a frame with this identifier is partly received.
  bool is_receiving(uint8_t frame_id) const;

  size_t size() const { return this->size_; }
  message::ProtocolVersion protocol() const { return this->protocol_; }
  message::ProtocolChecksum checksum() const { return this->checksum_; }
  BufferStatistics &statistics() { return this->statistics_; }

 private:
  static constexpr size_t CAPACITY = message::HEATPUMP_MAX_FRAME_LENGTH + 3;  // identifier and crc16
  /// Rejected bytes without a valid frame in between, after which the detected protocol is considered wrong.
  static constexpr uint32_t UNLOCK_AFTER_BYTES = 1000;
  bool is_sync_() const;
  void drop_(size_t count);
  void reject_(size_t count);

  uint8_t data_[CAPACITY]{};
  size_t size_{0};
  uint8_t payload_[message::HEATPUMP_MAX_FRAME_LENGTH]{};
  message::ProtocolVersion protocol_{message::PROTOCOL_UNKNOWN};
  message::ProtocolChecksum checksum_{message::CHECKSUM_TYPE_UNKNOWN};
  uint32_t rejected_{0};
  BufferStatistics statistics_{};
};

}  // namespace aqua
