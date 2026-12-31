#include "aqua_state.h"

#include <cstring>

namespace aqua {

using namespace message;

const char *pv_mode_to_string(PvMode mode) {
  switch (mode) {
    case PvMode::HEAT_PUMP:
      return mqtt::ENUM_AQUAMQTT_OVERRIDE_MODE_HP_ONLY;
    case PvMode::HEAT_ELEMENT:
      return mqtt::ENUM_AQUAMQTT_OVERRIDE_MODE_HE_ONLY;
    case PvMode::FULL:
      return mqtt::ENUM_AQUAMQTT_OVERRIDE_MODE_PV_FULL;
    default:
      return mqtt::ENUM_AQUAMQTT_OVERRIDE_MODE_DEFAULT;
  }
}

PvMode Overrides::pv_mode() const {
  if (this->pv_heat_pump)
    return this->pv_heat_element ? PvMode::FULL : PvMode::HEAT_PUMP;
  return this->pv_heat_element ? PvMode::HEAT_ELEMENT : PvMode::DEFAULT;
}

// The messages reject emergency mode while the heating element is disabled, and disabling the heating element while
// emergency mode is active. Therefore the order depends on the direction of the change.
static void set_heating_element(IHMIMessage &message, std::optional<bool> allowed, std::optional<bool> emergency) {
  if (emergency == false)
    message.setAttr(HMI_ATTR_BOOL::EMERGENCY_MODE_ENABLED, false);
  if (allowed.has_value())
    message.setAttr(HMI_ATTR_BOOL::HEATING_ELEMENT_ALLOWED, *allowed);
  if (emergency == true)
    message.setAttr(HMI_ATTR_BOOL::EMERGENCY_MODE_ENABLED, true);
}

static void apply_pv_mode(IHMIMessage &message, ProtocolVersion version, PvMode mode) {
  HMIOperationMode operation_mode = OM_ECO_INACTIVE;
  if (mode == PvMode::FULL) {
    operation_mode = OM_BOOST;
  } else if (mode == PvMode::HEAT_PUMP && version == PROTOCOL_ODYSSEE) {
    // Odyssee cannot disable the heating element, but ECO ACTIVE forbids its usage
    operation_mode = OM_ECO_ACTIVE;
  }
  message.setAttr(HMI_ATTR_U8::STATE_INSTALLATION_MODE, INST_HP_ONLY);
  message.setAttr(HMI_ATTR_U8::OPERATION_TYPE, OT_ALWAYS_ON);
  message.setAttr(HMI_ATTR_U8::OPERATION_MODE, operation_mode);
  message.setAttr(HMI_ATTR_FLOAT::WATER_TARGET_TEMPERATURE, MAX_WATER_TEMPERATURE);
  if (mode == PvMode::HEAT_PUMP)
    set_heating_element(message, false, false);
  if (mode == PvMode::HEAT_ELEMENT)
    set_heating_element(message, true, true);
}

static void apply_user_overrides(IHMIMessage &message, const Overrides &overrides) {
  if (overrides.target_temperature.has_value() && *overrides.target_temperature <= MAX_WATER_TEMPERATURE &&
      *overrides.target_temperature >= ABSENCE_WATER_TEMPERATURE)
    message.setAttr(HMI_ATTR_FLOAT::WATER_TARGET_TEMPERATURE, *overrides.target_temperature);
  if (overrides.installation.has_value())
    message.setAttr(HMI_ATTR_U8::STATE_INSTALLATION_MODE, *overrides.installation);
  if (overrides.fan_exhaust.has_value())
    message.setAttr(HMI_ATTR_U8::CONFIG_FAN_EXHAUST, *overrides.fan_exhaust);
  if (overrides.air_duct.has_value())
    message.setAttr(HMI_ATTR_U8::CONFIG_AIRDUCT, *overrides.air_duct);
  if (overrides.operation_mode.has_value()) {
    message.setAttr(HMI_ATTR_U8::OPERATION_MODE, *overrides.operation_mode);
    if (*overrides.operation_mode == OM_BOOST) {
      message.setAttr(HMI_ATTR_FLOAT::WATER_TARGET_TEMPERATURE, MAX_WATER_TEMPERATURE);
    } else if (*overrides.operation_mode == OM_ABSENCE) {
      message.setAttr(HMI_ATTR_FLOAT::WATER_TARGET_TEMPERATURE, ABSENCE_WATER_TEMPERATURE);
    }
  }
  if (overrides.operation_type.has_value())
    message.setAttr(HMI_ATTR_U8::OPERATION_TYPE, *overrides.operation_type);
  set_heating_element(message, overrides.heating_element, overrides.emergency_mode);
}

void apply_hmi_overrides(uint8_t *payload, ProtocolVersion version, const Overrides &overrides,
                         const std::optional<Clock> &clock) {
  const auto message = createHmiMessageFromBuffer(version, payload);
  const PvMode mode = overrides.pv_mode();
  if (mode == PvMode::DEFAULT) {
    apply_user_overrides(*message, overrides);
  } else {
    apply_pv_mode(*message, version, mode);
  }
  if (clock.has_value()) {
    message->setAttr(HMI_ATTR_U8::TIME_HOURS, clock->hour);
    message->setAttr(HMI_ATTR_U8::TIME_MINUTES, clock->minute);
    message->setAttr(HMI_ATTR_U8::TIME_SECONDS, clock->second);
    message->setAttr(HMI_ATTR_U8::DATE_DAY, clock->day);
    message->setDateMonthAndYear(clock->month, clock->year);
  }
}

void apply_main_overrides(uint8_t *payload, ProtocolVersion version, const Overrides &overrides) {
  if (!overrides.pv_heat_element && !overrides.pv_heat_pump)
    return;
  const auto message = createMainMessageFromBuffer(version, payload);
  if (overrides.pv_heat_element)
    message->setAttr(MAIN_ATTR_BOOL::STATE_PV, true);
  if (overrides.pv_heat_pump)
    message->setAttr(MAIN_ATTR_BOOL::STATE_SOLAR, true);
}

int BusState::index_(uint8_t frame_id) {
  switch (frame_id) {
    case HMI_MESSAGE_IDENTIFIER:
      return 0;
    case MAIN_MESSAGE_IDENTIFIER:
      return 1;
    case ENERGY_MESSAGE_IDENTIFIER:
      return 2;
    case ERROR_MESSAGE_IDENTIFIER:
      return 3;
    case EXTRA_MESSAGE_IDENTIFIER:
      return 4;
    default:
      return -1;
  }
}

void BusState::store_frame(const Frame &frame, uint32_t now) {
  const int index = index_(frame.id);
  if (index < 0 || frame.length > HEATPUMP_MAX_FRAME_LENGTH)
    return;
  std::lock_guard<std::mutex> guard(this->mutex_);
  if (this->version_ != frame.version) {
    // frames of another protocol cannot be interpreted anymore
    for (auto &slot : this->slots_)
      slot.received = false;
  }
  memcpy(this->slots_[index].payload, frame.payload, frame.length);
  this->slots_[index].received = true;
  this->version_ = frame.version;
  this->checksum_ = frame.checksum;
  const FrameSource source = frame.id == HMI_MESSAGE_IDENTIFIER ? FrameSource::HMI : FrameSource::MAIN;
  this->last_received_[static_cast<int>(source)] = now;
}

FrameCopy BusState::copy_(uint8_t frame_id) const {
  FrameCopy copy;
  const int index = index_(frame_id);
  copy.version = this->version_;
  copy.checksum = this->checksum_;
  if (index >= 0 && this->slots_[index].received) {
    copy.length = lengthByFrameIdAndProtocol(frame_id, this->version_);
    memcpy(copy.payload, this->slots_[index].payload, copy.length);
  }
  return copy;
}

FrameCopy BusState::get_received(uint8_t frame_id) const {
  std::lock_guard<std::mutex> guard(this->mutex_);
  return this->copy_(frame_id);
}

FrameCopy BusState::get_forwarded(uint8_t frame_id) const {
  std::lock_guard<std::mutex> guard(this->mutex_);
  FrameCopy copy = this->copy_(frame_id);
  if (copy.length > 0 && this->allow_overrides_) {
    if (frame_id == HMI_MESSAGE_IDENTIFIER)
      apply_hmi_overrides(copy.payload, copy.version, this->overrides_, this->clock_);
    if (frame_id == MAIN_MESSAGE_IDENTIFIER)
      apply_main_overrides(copy.payload, copy.version, this->overrides_);
  }
  return copy;
}

ProtocolVersion BusState::protocol() const {
  std::lock_guard<std::mutex> guard(this->mutex_);
  return this->version_;
}

bool BusState::is_alive(FrameSource source, uint32_t now) const {
  std::lock_guard<std::mutex> guard(this->mutex_);
  const auto &last = this->last_received_[static_cast<int>(source)];
  // the bus tasks may store a frame after "now" was read, hence the signed difference
  return last.has_value() && static_cast<int32_t>(now - *last) < static_cast<int32_t>(STALE_AFTER_MS);
}

Overrides BusState::overrides() const {
  std::lock_guard<std::mutex> guard(this->mutex_);
  return this->overrides_;
}

void BusState::set_clock(const Clock &clock) {
  std::lock_guard<std::mutex> guard(this->mutex_);
  this->clock_ = clock;
}

void BusState::clear_clock() {
  std::lock_guard<std::mutex> guard(this->mutex_);
  this->clock_.reset();
}

bool BusState::overrides_clock() const {
  std::lock_guard<std::mutex> guard(this->mutex_);
  return this->clock_.has_value();
}

void BusState::set_statistics(FrameSource source, const BufferStatistics &statistics) {
  std::lock_guard<std::mutex> guard(this->mutex_);
  this->statistics_[static_cast<int>(source)] = statistics;
}

BufferStatistics BusState::statistics(FrameSource source) const {
  std::lock_guard<std::mutex> guard(this->mutex_);
  return this->statistics_[static_cast<int>(source)];
}

}  // namespace aqua
