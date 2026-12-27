#include "aqua_links.h"

#include <cstring>

namespace aqua {

using namespace message;

static constexpr size_t MAX_WIRE_LENGTH = HEATPUMP_MAX_FRAME_LENGTH + 3;  // identifier and crc16

void MainLink::loop(uint32_t now) {
  bool received = false;
  for (int value = this->port_.read(); value >= 0; value = this->port_.read()) {
    received = true;
    if (this->is_hmi_request_(value, now)) {
      this->send_hmi_frame_();
      // in rev 1.0 of the board we receive what we send
      this->port_.flush_input();
      memset(this->previous_frames_, 0, sizeof(this->previous_frames_));
      this->last_byte_at_ = now;
      continue;
    }
    this->last_byte_at_ = now;
    this->buffer_.push(value);
    Frame frame;
    while (this->buffer_.pop_frame(frame)) {
      this->previous_frames_[0] = this->previous_frames_[1];
      this->previous_frames_[1] = frame.id;
      if (frame.id == HMI_MESSAGE_IDENTIFIER) {
        this->buffer_.statistics().unhandled++;
      } else {
        this->buffer_.statistics().handled++;
        this->state_.store_frame(frame, now);
      }
    }
  }
  if (received)
    this->state_.set_statistics(FrameSource::MAIN, this->buffer_.statistics());
}

bool MainLink::is_hmi_request_(uint8_t value, uint32_t now) const {
  if (value != HMI_MESSAGE_IDENTIFIER)
    return false;
  const uint8_t first = this->previous_frames_[0], second = this->previous_frames_[1];
  // legacy and next: 67, 193, optional 74, request
  // odyssee:         67, 217, 193, request, optional 74
  const bool expected = (first == ENERGY_MESSAGE_IDENTIFIER && second == MAIN_MESSAGE_IDENTIFIER) ||
                        (first == MAIN_MESSAGE_IDENTIFIER && second == ERROR_MESSAGE_IDENTIFIER) ||
                        (first == EXTRA_MESSAGE_IDENTIFIER && second == MAIN_MESSAGE_IDENTIFIER);
  const bool after_gap = now - this->last_byte_at_ >= REQUEST_GAP_MS;
  // An error frame may contain the same value, answering there would destroy it
  if (expected)
    return after_gap || !this->buffer_.is_receiving(ERROR_MESSAGE_IDENTIFIER);
  // Other sequences are caused by lost bytes, then only a single byte is a request
  return after_gap && first != 0 && this->buffer_.size() == 0;
}

void MainLink::send_hmi_frame_() {
  FrameCopy frame = this->state_.get_forwarded(HMI_MESSAGE_IDENTIFIER);
  if (frame.length == 0)
    return;
  // the identifier was already sent by the main controller
  const size_t length =
      frame.length + append_checksum(frame.payload, frame.length, frame.payload, frame.length, frame.checksum);
  this->port_.write(frame.payload, length);
  this->buffer_.statistics().sent++;
}

void HmiLink::receive_(uint8_t value, uint32_t now) {
  this->buffer_.push(value);
  Frame frame;
  while (this->buffer_.pop_frame(frame)) {
    if (frame.id == HMI_MESSAGE_IDENTIFIER) {
      this->buffer_.statistics().handled++;
      this->state_.store_frame(frame, now);
    } else {
      this->buffer_.statistics().unhandled++;
    }
  }
}

void HmiLink::loop(uint32_t now) {
  for (int value = this->port_.read(); value >= 0; value = this->port_.read())
    this->receive_(value, now);

  if (this->slot_ != 0 && now - this->slot_started_at_ < MESSAGE_PERIOD_MS)
    return;
  const uint8_t next = this->next_slot_();
  this->previous_slot_ = this->slot_;
  this->slot_ = next;
  this->slot_started_at_ = now;
  switch (this->slot_) {
    case HMI_MESSAGE_IDENTIFIER:
      this->request_hmi_frame_(now);
      break;
    case ERROR_MESSAGE_IDENTIFIER:
      this->send_error_frame_();
      this->port_.flush_input();
      break;
    default:
      this->send_frame_(this->slot_);
      this->port_.flush_input();
      break;
  }
  this->state_.set_statistics(FrameSource::HMI, this->buffer_.statistics());
}

uint8_t HmiLink::next_slot_() const {
  const bool odyssee = this->state_.protocol() == PROTOCOL_ODYSSEE;
  switch (this->slot_) {
    case HMI_MESSAGE_IDENTIFIER:
      return odyssee ? ERROR_MESSAGE_IDENTIFIER : ENERGY_MESSAGE_IDENTIFIER;
    case ENERGY_MESSAGE_IDENTIFIER:
      return odyssee ? EXTRA_MESSAGE_IDENTIFIER : MAIN_MESSAGE_IDENTIFIER;
    case EXTRA_MESSAGE_IDENTIFIER:
      return MAIN_MESSAGE_IDENTIFIER;
    case MAIN_MESSAGE_IDENTIFIER:
      return odyssee ? HMI_MESSAGE_IDENTIFIER : ERROR_MESSAGE_IDENTIFIER;
    case ERROR_MESSAGE_IDENTIFIER:
      // the protocol may just have been detected, therefore it does not tell where this slot belongs to
      return this->previous_slot_ == HMI_MESSAGE_IDENTIFIER ? ENERGY_MESSAGE_IDENTIFIER : HMI_MESSAGE_IDENTIFIER;
    default:
      return HMI_MESSAGE_IDENTIFIER;
  }
}

void HmiLink::request_hmi_frame_(uint32_t now) {
  const uint8_t request = HMI_MESSAGE_IDENTIFIER;
  this->port_.write(&request, 1);
  // in rev 1.0 of the board we receive what we send
  this->port_.flush_input();
  // The HMI answers without the identifier. This byte may also complete the previous frame, because two checksum
  // bytes are awaited as long as the checksum type is unknown.
  this->receive_(HMI_MESSAGE_IDENTIFIER, now);
  this->buffer_.keep_last();
}

void HmiLink::send_frame_(uint8_t frame_id) {
  const FrameCopy frame = this->state_.get_forwarded(frame_id);
  if (frame.length == 0)
    return;
  uint8_t data[MAX_WIRE_LENGTH];
  data[0] = frame_id;
  memcpy(data + 1, frame.payload, frame.length);
  const size_t length =
      1 + frame.length + append_checksum(data, 1 + frame.length, frame.payload, frame.length, frame.checksum);
  this->port_.write(data, length);
  this->buffer_.statistics().sent++;
}

void HmiLink::send_error_frame_() {
  FrameCopy hmi = this->state_.get_received(HMI_MESSAGE_IDENTIFIER);
  FrameCopy error = this->state_.get_received(ERROR_MESSAGE_IDENTIFIER);
  if (hmi.length == 0 || error.length == 0)
    return;
  const uint8_t requested =
      createHmiMessageFromBuffer(hmi.version, hmi.payload)->getAttr(HMI_ATTR_U8::HMI_ERROR_ID_REQUESTED);
  const uint8_t available =
      createErrorMessageFromBuffer(error.version, error.payload)->getAttr(ERROR_ATTR_U8::ERROR_REQUEST_ID);
  // every requested error is sent once
  if (requested == this->last_error_request_ || requested != available)
    return;
  this->send_frame_(ERROR_MESSAGE_IDENTIFIER);
  this->last_error_request_ = requested;
}

void ListenerLink::loop(uint32_t now) {
  bool received = false;
  for (int value = this->port_.read(); value >= 0; value = this->port_.read()) {
    received = true;
    this->buffer_.push(value);
    Frame frame;
    while (this->buffer_.pop_frame(frame)) {
      this->buffer_.statistics().handled++;
      this->state_.store_frame(frame, now);
    }
  }
  if (received)
    this->state_.set_statistics(FrameSource::MAIN, this->buffer_.statistics());
}

}  // namespace aqua
