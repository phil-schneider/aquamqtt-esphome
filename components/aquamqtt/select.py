from typing import NamedTuple

import esphome.codegen as cg
from esphome.components import select
from esphome.const import CONF_TYPE, ENTITY_CATEGORY_CONFIG
from esphome.types import ConfigType

from . import add_listener, aquamqtt_ns, requires_mitm, typed_schema

CommandSelect = aquamqtt_ns.class_("CommandSelect", select.Select)


class Definition(NamedTuple):
    name: str
    command: str
    options: list[str]
    schema: dict


DEFINITIONS = {
    "operation_mode": Definition(
        "Operation mode",
        "operationMode",
        ["AUTO", "MAN ECO ON", "MAN ECO OFF", "BOOST", "ABSENCE"],
        {"icon": "mdi:water-boiler"},
    ),
    "operation_type": Definition(
        "Operation type",
        "operationType",
        ["ALWAYS ON", "TIME WINDOW", "OFF-PEAK HOURS"],
        {"icon": "mdi:calendar-clock"},
    ),
    "installation": Definition(
        "Installation",
        "configInstallation",
        [
            "HEAT PUMP ONLY",
            "BOILER BACKUP / HEAT PUMP PRIORITY",
            "BOILER BACKUP / HEAT PUMP OPTIMIZED",
            "BOILER BACKUP / BOILER OPTIMIZED",
            "BOILER BACKUP / BOILER PRIORITY",
            "HEAT PUMP AND SOLAR BACKUP",
        ],
        {"icon": "mdi:cog-outline", "entity_category": ENTITY_CATEGORY_CONFIG},
    ),
    "fan_exhaust": Definition(
        "Fan exhaust",
        "configFanExhaust",
        ["STOP", "LOW SPEED", "HIGH SPEED"],
        {"icon": "mdi:fan", "entity_category": ENTITY_CATEGORY_CONFIG},
    ),
    "air_duct": Definition(
        "Air duct",
        "configAirduct",
        ["INT/INT", "INT/EXT", "EXT/EXT"],
        {"icon": "mdi:air-filter", "entity_category": ENTITY_CATEGORY_CONFIG},
    ),
}

CONFIG_SCHEMA = typed_schema(
    {key: (entry.name, select.select_schema(CommandSelect, **entry.schema)) for key, entry in DEFINITIONS.items()}
)

FINAL_VALIDATE_SCHEMA = requires_mitm


async def to_code(config: ConfigType) -> None:
    entry = DEFINITIONS[config[CONF_TYPE]]
    var = await select.new_select(config, entry.command, options=entry.options, fixed_options=True)
    cg.add(var.set_parent(await add_listener(var, config, f"hmi/{entry.command}")))
