from typing import NamedTuple

from esphome.components import binary_sensor
from esphome.const import (
    CONF_TYPE,
    DEVICE_CLASS_CONNECTIVITY,
    DEVICE_CLASS_RUNNING,
    ENTITY_CATEGORY_DIAGNOSTIC,
)
from esphome.types import ConfigType

from . import add_listener, aquamqtt_ns, typed_schema

AquaBinarySensor = aquamqtt_ns.class_("AquaBinarySensor", binary_sensor.BinarySensor)


class Definition(NamedTuple):
    name: str
    topic: str
    options: dict


def _running(name: str, topic: str) -> Definition:
    return Definition(name, topic, {"device_class": DEVICE_CLASS_RUNNING})


def _connection(name: str, topic: str) -> Definition:
    options = {"device_class": DEVICE_CLASS_CONNECTIVITY, "entity_category": ENTITY_CATEGORY_DIAGNOSTIC}
    return Definition(name, topic, options)


def _capability(name: str, topic: str) -> Definition:
    return Definition(name, topic, {"entity_category": ENTITY_CATEGORY_DIAGNOSTIC})


DEFINITIONS = {
    "heat_pump": _running("Heat pump", "main/stateHeatpump"),
    "heating_element": _running("Heating element", "main/stateElement"),
    "external_boiler": _running("External boiler", "main/stateExtBoiler"),
    "fan": _running("Fan", "main/stateFan"),
    "defrost": _running("Defrost", "main/stateDefrost"),
    "pv": Definition("PV input", "main/statePV", {"icon": "mdi:solar-power"}),
    "solar": Definition("Solar input", "main/stateSolar", {"icon": "mdi:solar-power-variant"}),
    "hmi_connected": _connection("HMI connected", "hmi/connected"),
    "main_connected": _connection("Main controller connected", "main/connected"),
    "pv_input_allowed": _capability("PV input allowed", "hmi/pvInputActivated"),
    "capability_anti_dry_heating": _capability("Capability anti dry heating", "main/capabilityAntiDryHeating"),
    "capability_circulation": _capability("Capability circulation", "main/capabilityCirculation"),
    "capability_pv_input": _capability("Capability PV input", "main/capabilityPVInput"),
    "capability_communication": _capability("Capability external communication", "main/capabilityCommunication"),
    "capability_heat_exchanger": _capability("Capability heat exchanger", "main/capabilityHeatExchanger"),
}

CONFIG_SCHEMA = typed_schema(
    {
        key: (entry.name, binary_sensor.binary_sensor_schema(AquaBinarySensor, **entry.options))
        for key, entry in DEFINITIONS.items()
    }
)


async def to_code(config: ConfigType) -> None:
    var = await binary_sensor.new_binary_sensor(config)
    await add_listener(var, config, DEFINITIONS[config[CONF_TYPE]].topic)
