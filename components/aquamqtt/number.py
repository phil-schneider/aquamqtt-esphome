import esphome.codegen as cg
from esphome.components import number
import esphome.config_validation as cv
from esphome.const import (
    CONF_TYPE,
    DEVICE_CLASS_TEMPERATURE,
    ENTITY_CATEGORY_CONFIG,
    UNIT_CELSIUS,
    UNIT_MINUTE,
)
from esphome.types import ConfigType

from . import CONF_AQUAMQTT_ID, add_listener, aquamqtt_ns, requires_mitm, typed_schema

CommandNumber = aquamqtt_ns.class_("CommandNumber", number.Number)
PvTimeoutNumber = aquamqtt_ns.class_("PvTimeoutNumber", number.Number, cg.Component)

TYPE_PV_TIMEOUT = "pv_timeout"
TYPE_TARGET_TEMPERATURE = "target_temperature"

CONFIG_SCHEMA = typed_schema(
    {
        TYPE_TARGET_TEMPERATURE: (
            "Target temperature",
            number.number_schema(
                CommandNumber, device_class=DEVICE_CLASS_TEMPERATURE, unit_of_measurement=UNIT_CELSIUS
            ),
        ),
        # 0 disables the timeout
        TYPE_PV_TIMEOUT: (
            "PV mode timeout",
            number.number_schema(
                PvTimeoutNumber,
                icon="mdi:timer-outline",
                entity_category=ENTITY_CATEGORY_CONFIG,
                unit_of_measurement=UNIT_MINUTE,
            ).extend(cv.COMPONENT_SCHEMA),
        ),
    }
)

FINAL_VALIDATE_SCHEMA = requires_mitm


async def to_code(config: ConfigType) -> None:
    if config[CONF_TYPE] == TYPE_PV_TIMEOUT:
        var = await number.new_number(config, min_value=0, max_value=1440, step=1)
        await cg.register_component(var, config)
        parent = await cg.get_variable(config[CONF_AQUAMQTT_ID])
    else:
        # ABSENCE_WATER_TEMPERATURE and MAX_WATER_TEMPERATURE
        var = await number.new_number(config, "waterTempTarget", min_value=20, max_value=62, step=1)
        parent = await add_listener(var, config, "hmi/waterTempTarget")
    cg.add(var.set_parent(parent))
