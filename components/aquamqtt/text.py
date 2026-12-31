import esphome.codegen as cg
from esphome.components import text
import esphome.config_validation as cv
from esphome.const import CONF_INITIAL_VALUE, CONF_MAX_LENGTH, CONF_MIN_LENGTH, CONF_MODE, ENTITY_CATEGORY_CONFIG
from esphome.types import ConfigType

from . import aquamqtt_ns

SettingText = aquamqtt_ns.class_("SettingText", text.Text, cg.Component)

MAX_LENGTH = 128  # SettingText::MAX_LENGTH


def _validate(config: ConfigType) -> ConfigType:
    if config[CONF_MIN_LENGTH] > config[CONF_MAX_LENGTH]:
        raise cv.Invalid("min_length must not be greater than max_length")
    if not config[CONF_MIN_LENGTH] <= len(config[CONF_INITIAL_VALUE]) <= config[CONF_MAX_LENGTH]:
        raise cv.Invalid("The length of initial_value does not fit")
    return config


# With "mode: password" the value is never sent to the web page or Home Assistant
CONFIG_SCHEMA = cv.All(
    text.text_schema(SettingText, entity_category=ENTITY_CATEGORY_CONFIG, mode="TEXT")
    .extend(
        {
            cv.Optional(CONF_INITIAL_VALUE, default=""): cv.string_strict,
            cv.Optional(CONF_MIN_LENGTH, default=0): cv.int_range(0, MAX_LENGTH),
            cv.Optional(CONF_MAX_LENGTH, default=MAX_LENGTH): cv.int_range(1, MAX_LENGTH),
        }
    )
    .extend(cv.COMPONENT_SCHEMA),
    _validate,
)


async def to_code(config: ConfigType) -> None:
    var = await text.new_text(config, min_length=config[CONF_MIN_LENGTH], max_length=config[CONF_MAX_LENGTH])
    await cg.register_component(var, config)
    cg.add(var.set_initial_value(config[CONF_INITIAL_VALUE]))
    cg.add(var.set_secret(config[CONF_MODE] == "PASSWORD"))
