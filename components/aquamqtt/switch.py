from typing import NamedTuple

import esphome.codegen as cg
from esphome.components import switch
import esphome.config_validation as cv
from esphome.const import CONF_TYPE, ENTITY_CATEGORY_CONFIG
from esphome.types import ConfigType

from . import CONF_AQUAMQTT_ID, add_listener, aquamqtt_ns, requires_mitm, typed_schema

CommandSwitch = aquamqtt_ns.class_("CommandSwitch", switch.Switch)
MqttSwitch = aquamqtt_ns.class_("MqttSwitch", switch.Switch, cg.Component)

TYPE_MQTT = "mqtt"


class Definition(NamedTuple):
    name: str
    command: str
    group: str
    icon: str


DEFINITIONS = {
    "heating_element": Definition("Allow heating element", "heatingElementEnabled", "hmi", "mdi:heating-coil"),
    "emergency_mode": Definition("Emergency mode", "emergencyModeEnabled", "hmi", "mdi:alert-outline"),
    "pv_heat_pump": Definition("PV mode heat pump", "flagPVModeHeatPump", "stats", "mdi:solar-power"),
    "pv_heating_element": Definition(
        "PV mode heating element", "flagPVModeHeatElement", "stats", "mdi:solar-power-variant"
    ),
}


def _mqtt_schema() -> cv.Schema:
    return (
        switch.switch_schema(
            MqttSwitch,
            icon="mdi:cloud-sync-outline",
            entity_category=ENTITY_CATEGORY_CONFIG,
            default_restore_mode="RESTORE_DEFAULT_ON",
        )
        .extend(cv.COMPONENT_SCHEMA)
        .add_extra(cv.requires_component("mqtt"))
    )


CONFIG_SCHEMA = typed_schema(
    {
        **{
            key: (
                entry.name,
                switch.switch_schema(CommandSwitch, icon=entry.icon, default_restore_mode="DISABLED"),
            )
            for key, entry in DEFINITIONS.items()
        },
        TYPE_MQTT: ("MQTT", _mqtt_schema()),
    }
)


def _final_validate(config: ConfigType) -> None:
    if config[CONF_TYPE] != TYPE_MQTT:
        requires_mitm(config)


FINAL_VALIDATE_SCHEMA = _final_validate


async def to_code(config: ConfigType) -> None:
    if config[CONF_TYPE] == TYPE_MQTT:
        var = await switch.new_switch(config)
        await cg.register_component(var, config)
        parent = await cg.get_variable(config[CONF_AQUAMQTT_ID])
    else:
        entry = DEFINITIONS[config[CONF_TYPE]]
        var = await switch.new_switch(config, entry.command)
        parent = await add_listener(var, config, f"{entry.group}/{entry.command}")
    cg.add(var.set_parent(parent))
