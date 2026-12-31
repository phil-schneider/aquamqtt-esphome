from typing import NamedTuple

import esphome.codegen as cg
from esphome.components import select
import esphome.config_validation as cv
from esphome.const import CONF_OPTIONS, CONF_TYPE, ENTITY_CATEGORY_CONFIG
from esphome.types import ConfigType

from . import add_listener, aquamqtt_ns, requires_mitm, typed_schema

CommandSelect = aquamqtt_ns.class_("CommandSelect", select.Select)
SettingSelect = aquamqtt_ns.class_("SettingSelect", select.Select, cg.Component)

TYPE_SETTING = "setting"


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
    {
        **{key: (entry.name, select.select_schema(CommandSelect, **entry.schema)) for key, entry in DEFINITIONS.items()},
        TYPE_SETTING: (
            "Setting",
            select.select_schema(SettingSelect, entity_category=ENTITY_CATEGORY_CONFIG)
            .extend({cv.Required(CONF_OPTIONS): cv.All(cv.ensure_list(cv.string_strict), cv.Length(min=2, max=100))})
            .extend(cv.COMPONENT_SCHEMA),
        ),
    }
)

FINAL_VALIDATE_SCHEMA = requires_mitm


async def to_code(config: ConfigType) -> None:
    if config[CONF_TYPE] == TYPE_SETTING:
        var = await select.new_select(config, options=config[CONF_OPTIONS])
        await cg.register_component(var, config)
        return
    entry = DEFINITIONS[config[CONF_TYPE]]
    var = await select.new_select(config, entry.command, options=entry.options, fixed_options=True)
    cg.add(var.set_parent(await add_listener(var, config, f"hmi/{entry.command}")))
