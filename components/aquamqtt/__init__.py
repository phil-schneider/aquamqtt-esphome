"""Man in the middle between the HMI and the main controller of Atlantic/Groupe Atlantic heat pump water heaters."""

from collections.abc import Callable
from pathlib import Path
import subprocess
from typing import Any

from esphome import pins
import esphome.codegen as cg
from esphome.components import mqtt, time
import esphome.config_validation as cv
from esphome.const import (
    CONF_ID,
    CONF_MODE,
    CONF_NAME,
    CONF_RX_PIN,
    CONF_TIME_ID,
    CONF_TX_PIN,
    CONF_TYPE,
    PLATFORM_ESP32,
)
from esphome.core import CORE
import esphome.final_validate as fv
from esphome.types import ConfigType

VERSION = "0.0.1"

CODEOWNERS = ["@phil-schneider"]
DEPENDENCIES = ["network"]
DOMAIN = "aquamqtt"

CONF_AQUAMQTT_ID = "aquamqtt_id"
CONF_ENABLE_PIN = "enable_pin"
CONF_HMI = "hmi"
CONF_MAIN = "main"
CONF_MQTT_ID = "mqtt_id"
CONF_MQTT_TOPIC_PREFIX = "mqtt_topic_prefix"
CONF_STOP_BITS = "stop_bits"

MODE_LISTENER = "listener"
MODE_MITM = "mitm"

aquamqtt_ns = cg.esphome_ns.namespace("aquamqtt")
AquaMQTT = aquamqtt_ns.class_("AquaMQTT", cg.Component)
UartConfig = aquamqtt_ns.struct("UartConfig")


def _bus_schema(rx_pin: int, tx_pin: int, enable_pin: int) -> cv.Schema:
    return cv.Schema(
        {
            cv.Optional(CONF_RX_PIN, default=rx_pin): pins.internal_gpio_input_pin_number,
            cv.Optional(CONF_TX_PIN, default=tx_pin): pins.internal_gpio_output_pin_number,
            cv.Optional(CONF_ENABLE_PIN, default=enable_pin): pins.internal_gpio_output_pin_number,
        }
    )


def _validate_pins(config: ConfigType) -> ConfigType:
    used = [pin for bus in (CONF_HMI, CONF_MAIN) for pin in config[bus].values()]
    if len(set(used)) != len(used):
        raise cv.Invalid("Each pin can only be used once")
    return config


CONFIG_SCHEMA = cv.All(
    cv.Schema(
        {
            cv.GenerateID(): cv.declare_id(AquaMQTT),
            cv.Optional(CONF_MODE, default=MODE_MITM): cv.one_of(MODE_MITM, MODE_LISTENER, lower=True),
            # The defaults are the pins of the AquaMQTT boards
            cv.Optional(CONF_HMI, default={}): _bus_schema(7, 8, 10),
            cv.Optional(CONF_MAIN, default={}): _bus_schema(5, 6, 9),
            cv.Optional(CONF_STOP_BITS, default=2): cv.one_of(1, 2, int=True),
            cv.OnlyWith(CONF_TIME_ID, "time"): cv.use_id(time.RealTimeClock),
            cv.OnlyWith(CONF_MQTT_ID, "mqtt"): cv.use_id(mqtt.MQTTClientComponent),
            cv.Optional(CONF_MQTT_TOPIC_PREFIX, default="aquamqtt"): cv.publish_topic,
        }
    ).extend(cv.COMPONENT_SCHEMA),
    _validate_pins,
    cv.only_on([PLATFORM_ESP32]),
)


def _bus_config(number: int, config: ConfigType, stop_bits: int) -> cg.StructInitializer:
    return cg.StructInitializer(
        UartConfig,
        ("number", number),
        ("rx_pin", config[CONF_RX_PIN]),
        ("tx_pin", config[CONF_TX_PIN]),
        ("enable_pin", config[CONF_ENABLE_PIN]),
        ("stop_bits", stop_bits),
    )


async def to_code(config: ConfigType) -> None:
    stop_bits = config[CONF_STOP_BITS]
    var = cg.new_Pvariable(
        config[CONF_ID],
        config[CONF_MODE] == MODE_LISTENER,
        _bus_config(1, config[CONF_HMI], stop_bits),
        _bus_config(2, config[CONF_MAIN], stop_bits),
    )
    await cg.register_component(var, config)
    if CONF_TIME_ID in config:
        cg.add(var.set_time(await cg.get_variable(config[CONF_TIME_ID])))
    if CONF_MQTT_ID in config:
        client = await cg.get_variable(config[CONF_MQTT_ID])
        cg.add(var.set_mqtt(client, config[CONF_MQTT_TOPIC_PREFIX].rstrip("/") + "/"))


def firmware_version() -> str:
    """The version and, if known, the commit it was built from."""
    try:
        commit = subprocess.run(
            ["git", "describe", "--always", "--dirty", "--exclude=*"],
            cwd=Path(__file__).parent,
            capture_output=True,
            check=True,
            text=True,
            timeout=10,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return VERSION
    return f"{VERSION} ({commit})"


# Helpers for the entity platforms

PARENT_SCHEMA = cv.Schema({cv.GenerateID(CONF_AQUAMQTT_ID): cv.use_id(AquaMQTT)})


def typed_schema(types: dict[str, tuple[str, cv.Schema]]) -> Callable[[Any], ConfigType]:
    """types: type -> (default name, schema)."""
    schemas = cv.typed_schema({key: schema.extend(PARENT_SCHEMA) for key, (_, schema) in types.items()}, lower=True)

    def validator(value: Any) -> ConfigType:
        if isinstance(value, dict) and CONF_NAME not in value and CONF_ID not in value:
            entry = types.get(str(value.get(CONF_TYPE)).lower())
            if entry is not None:
                value = {**value, CONF_NAME: entry[0]}
        return schemas(value)

    return validator


async def add_listener(var: cg.MockObj, config: ConfigType, *topics: str) -> cg.MockObj:
    parent = await cg.get_variable(config[CONF_AQUAMQTT_ID])
    for topic in topics:
        cg.add(parent.add_listener(topic, var))
    return parent


def requires_mitm(config: ConfigType) -> None:
    """Settings can only be changed if the component is between both controllers."""
    parent = fv.full_config.get().get(DOMAIN, {})
    if parent.get(CONF_MODE) == MODE_LISTENER:
        raise cv.Invalid("Settings can not be changed in listener mode")
