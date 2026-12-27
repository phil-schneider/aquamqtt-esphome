from typing import NamedTuple

import esphome.codegen as cg
from esphome.components import text_sensor
import esphome.config_validation as cv
from esphome.const import CONF_TYPE, ENTITY_CATEGORY_DIAGNOSTIC
from esphome.types import ConfigType

from . import add_listener, aquamqtt_ns, firmware_version, typed_schema

AquaTextSensor = aquamqtt_ns.class_("AquaTextSensor", text_sensor.TextSensor)
VersionTextSensor = aquamqtt_ns.class_("VersionTextSensor", text_sensor.TextSensor, cg.Component)

TYPE_FIRMWARE_VERSION = "firmware_version"


class Definition(NamedTuple):
    name: str
    topic: str
    icon: str


DEFINITIONS = {
    "timer_window_a": Definition("Timer window A", "hmi/timerWindowA", "mdi:clock-outline"),
    "timer_window_b": Definition("Timer window B", "hmi/timerWindowB", "mdi:clock-outline"),
    "time": Definition("Heat pump time", "hmi/time", "mdi:clock-outline"),
    "date": Definition("Heat pump date", "hmi/date", "mdi:calendar"),
    "setup_state": Definition("Setup state", "hmi/setupState", "mdi:cog-outline"),
    "test_mode": Definition("Test mode", "hmi/testModeStatus", "mdi:test-tube"),
    "last_error": Definition("Last error shown by the HMI", "error/last", "mdi:alert-circle-outline"),
    "boiler_brand": Definition("Boiler brand", "main/settingBoilerBrand", "mdi:factory"),
    "hmi_version": Definition("HMI software version", "hmi/versionHMI", "mdi:information-outline"),
    "main_version": Definition("Main controller software version", "main/versionMain", "mdi:information-outline"),
    "protocol": Definition("Protocol", "stats/protocolVersion", "mdi:serial-port"),
    "override_mode": Definition("Override mode", "stats/overrideMode", "mdi:debug-step-over"),
    "active_overrides": Definition("Active overrides", "stats/overrides", "mdi:debug-step-over"),
}


def _schema(class_, icon: str) -> cv.Schema:
    return text_sensor.text_sensor_schema(class_, icon=icon, entity_category=ENTITY_CATEGORY_DIAGNOSTIC)


CONFIG_SCHEMA = typed_schema(
    {
        **{key: (entry.name, _schema(AquaTextSensor, entry.icon)) for key, entry in DEFINITIONS.items()},
        TYPE_FIRMWARE_VERSION: (
            "Firmware version",
            _schema(VersionTextSensor, "mdi:new-box").extend(cv.COMPONENT_SCHEMA),
        ),
    }
)


async def to_code(config: ConfigType) -> None:
    if config[CONF_TYPE] == TYPE_FIRMWARE_VERSION:
        var = await text_sensor.new_text_sensor(config, firmware_version())
        await cg.register_component(var, config)
        return
    var = await text_sensor.new_text_sensor(config)
    await add_listener(var, config, DEFINITIONS[config[CONF_TYPE]].topic)
