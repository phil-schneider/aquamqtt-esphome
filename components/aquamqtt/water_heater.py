import esphome.codegen as cg
from esphome.components import water_heater
import esphome.config_validation as cv
from esphome.types import ConfigType

from . import PARENT_SCHEMA, add_listener, aquamqtt_ns, requires_mitm

AquaWaterHeater = aquamqtt_ns.class_("AquaWaterHeater", water_heater.WaterHeater, cg.Component)

CONFIG_SCHEMA = (
    water_heater.water_heater_schema(AquaWaterHeater).extend(PARENT_SCHEMA).extend(cv.COMPONENT_SCHEMA)
)

FINAL_VALIDATE_SCHEMA = requires_mitm


async def to_code(config: ConfigType) -> None:
    var = await water_heater.new_water_heater(config)
    await cg.register_component(var, config)
    parent = await add_listener(var, config, "main/waterTemp", "hmi/waterTempTarget", "hmi/operationMode")
    cg.add(var.set_parent(parent))
