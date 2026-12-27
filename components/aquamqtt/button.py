import esphome.codegen as cg
from esphome.components import button
from esphome.types import ConfigType

from . import CONF_AQUAMQTT_ID, aquamqtt_ns, requires_mitm, typed_schema

ResetOverridesButton = aquamqtt_ns.class_("ResetOverridesButton", button.Button)

CONFIG_SCHEMA = typed_schema(
    {"reset_overrides": ("Reset overrides", button.button_schema(ResetOverridesButton, icon="mdi:restore"))}
)

FINAL_VALIDATE_SCHEMA = requires_mitm


async def to_code(config: ConfigType) -> None:
    var = await button.new_button(config)
    cg.add(var.set_parent(await cg.get_variable(config[CONF_AQUAMQTT_ID])))
