// Runs the unmodified tasks of AquaMQTT in the simulated world.
#include <Arduino.h>

#include "config/Configuration.h"
#include "state/HMIStateProxy.h"
#include "task/ControllerTask.h"
#include "task/HMITask.h"
#include "task/ListenerTask.h"
#include "task/MQTTTask.h"

void world::firmware_start() {
  // same order as in main.cpp
  if (aquamqtt::config::OPERATION_MODE == aquamqtt::config::LISTENER) {
    (new aquamqtt::ListenerTask)->spawn();
  } else {
    (new aquamqtt::HMITask)->spawn();
    (new aquamqtt::ControllerTask)->spawn();
  }
  (new aquamqtt::MQTTTask)->spawn();
}

void world::firmware_set_clock(const ClockTime &time) {
  aquamqtt::HMIStateProxy::getInstance().updateTime(time.second, time.minute, time.hour, time.day, time.month,
                                                    time.year);
}
