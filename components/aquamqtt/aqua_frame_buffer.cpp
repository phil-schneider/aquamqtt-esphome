#include "aqua_frame_buffer.h"

#include <cstring>

namespace aqua {

using namespace message;

uint16_t crc16_ccitt(const uint8_t *data, size_t length) {
  uint16_t crc = 0xFFFF;
  while (length--) {
    crc ^= static_cast<uint16_t>(*data++) << 8;
    for (int bit = 0; bit < 8; bit++)
      crc = (crc & 0x8000) ? (crc << 1) ^ 0x1021 : crc << 1;
  }
  return crc;
}

size_t append_checksum(uint8_t *data, size_t length, const uint8_t *payload, size_t payload_length,
                       ProtocolChecksum type) {
  if (type == CHECKSUM_TYPE_CRC16) {
    const uint16_t crc = crc16_ccitt(payload, payload_length);
    data[length] = crc >> 8;
    data[length + 1] = crc & 0xFF;
    return 2;
  }
  data[length] = generateXorChecksum(payload, payload_length);
  return 1;
}

void FrameBuffer::push(uint8_t value) {
  if (this->size_ == CAPACITY) {
    this->reject_(1);
    this->statistics_.dropped_bytes++;
  }
  this->data_[this->size_++] = value;
}

void FrameBuffer::drop_(size_t count) {
  this->size_ -= count;
  memmove(this->data_, this->data_ + count, this->size_);
}

void FrameBuffer::reject_(size_t count) {
  this->drop_(count);
  this->rejected_ += count;
  if (this->rejected_ >= UNLOCK_AFTER_BYTES) {
    this->rejected_ = 0;
    this->protocol_ = PROTOCOL_UNKNOWN;
    this->checksum_ = CHECKSUM_TYPE_UNKNOWN;
  }
}

void FrameBuffer::keep_last() {
  if (this->size_ > 1) {
    this->statistics_.dropped_bytes += this->size_ - 1;
    this->reject_(this->size_ - 1);
  }
}

bool FrameBuffer::is_receiving(uint8_t frame_id) const {
  return this->size_ >= 2 && this->data_[0] == frame_id && this->is_sync_();
}

bool FrameBuffer::is_sync_() const {
  const ProtocolVersion version = getVersionByIdentifier(this->data_[0], this->data_[1]);
  return version != PROTOCOL_UNKNOWN && (this->protocol_ == PROTOCOL_UNKNOWN || version == this->protocol_);
}

bool FrameBuffer::pop_frame(Frame &frame) {
  // Two bytes decide if this is the beginning of a frame. Bytes which are not will never become one, so there is no
  // need to keep them until the buffer is full as the original does.
  while (this->size_ >= 2 && !this->is_sync_()) {
    this->reject_(1);
    this->statistics_.dropped_bytes++;
  }
  if (this->size_ < 2)
    return false;

  const uint8_t id = this->data_[0];
  const uint8_t length = this->data_[1];
  const size_t header_and_payload = 1 + length;
  const size_t checksum_length = this->checksum_ == CHECKSUM_TYPE_XOR ? 1 : 2;
  if (this->size_ < header_and_payload + checksum_length)
    return false;

  memcpy(this->payload_, this->data_ + 1, length);
  const ProtocolVersion version = getVersionByIdentifier(id, length);
  const uint8_t first = this->data_[header_and_payload];
  const uint16_t received_crc = first << 8 | this->data_[header_and_payload + 1];  // only used if it was received

  // Only the legacy protocol knows both checksums. CRC16 is tried first: its high byte equals the XOR checksum by
  // chance in one of 256 frames, which would lock the wrong type until the next reboot.
  ProtocolChecksum matched = CHECKSUM_TYPE_UNKNOWN;
  if (version == PROTOCOL_LEGACY && this->checksum_ != CHECKSUM_TYPE_XOR &&
      received_crc == crc16_ccitt(this->payload_, length)) {
    matched = CHECKSUM_TYPE_CRC16;
  } else if (this->checksum_ != CHECKSUM_TYPE_CRC16 && first == generateXorChecksum(this->payload_, length)) {
    matched = CHECKSUM_TYPE_XOR;
  }

  if (matched == CHECKSUM_TYPE_UNKNOWN) {
    // legacy frames with an unknown checksum are dropped with both possible checksum bytes
    this->reject_(header_and_payload + (version == PROTOCOL_LEGACY ? checksum_length : 1));
    this->statistics_.crc_failed++;
    return false;
  }

  this->drop_(header_and_payload + (matched == CHECKSUM_TYPE_CRC16 ? 2 : 1));
  this->checksum_ = matched;
  this->protocol_ = version;
  this->rejected_ = 0;
  frame = Frame{id, length, this->payload_, version, matched};
  return true;
}

}  // namespace aqua
