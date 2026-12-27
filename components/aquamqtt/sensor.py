from typing import NamedTuple

import esphome.codegen as cg
from esphome.components import sensor
import esphome.config_validation as cv
from esphome.const import (
    CONF_TYPE,
    DEVICE_CLASS_CURRENT,
    DEVICE_CLASS_DURATION,
    DEVICE_CLASS_ENERGY,
    DEVICE_CLASS_POWER,
    DEVICE_CLASS_TEMPERATURE,
    DEVICE_CLASS_VOLTAGE,
    ENTITY_CATEGORY_DIAGNOSTIC,
    ICON_FAN,
    STATE_CLASS_MEASUREMENT,
    STATE_CLASS_TOTAL_INCREASING,
    UNIT_AMPERE,
    UNIT_CELSIUS,
    UNIT_HOUR,
    UNIT_PERCENT,
    UNIT_VOLT,
    UNIT_WATT,
    UNIT_WATT_HOURS,
)
from esphome.types import ConfigType

from . import add_listener, aquamqtt_ns, typed_schema

AquaSensor = aquamqtt_ns.class_("AquaSensor", sensor.Sensor)


class Definition(NamedTuple):
    name: str
    topic: str
    options: dict


def _options(diagnostic: bool = False, **options) -> dict:
    options.setdefault("accuracy_decimals", 0)
    if diagnostic:
        options["entity_category"] = ENTITY_CATEGORY_DIAGNOSTIC
    return options


def _temperature(name: str, topic: str) -> Definition:
    return Definition(
        name,
        topic,
        _options(
            unit_of_measurement=UNIT_CELSIUS,
            device_class=DEVICE_CLASS_TEMPERATURE,
            state_class=STATE_CLASS_MEASUREMENT,
            accuracy_decimals=1,
        ),
    )


def _limit(name: str, topic: str) -> Definition:
    options = _options(True, unit_of_measurement=UNIT_CELSIUS, device_class=DEVICE_CLASS_TEMPERATURE)
    return Definition(name, topic, options)


def _power(name: str, topic: str) -> Definition:
    return Definition(
        name,
        topic,
        _options(
            unit_of_measurement=UNIT_WATT, device_class=DEVICE_CLASS_POWER, state_class=STATE_CLASS_MEASUREMENT
        ),
    )


def _hours(name: str, topic: str) -> Definition:
    return Definition(
        name,
        topic,
        _options(
            unit_of_measurement=UNIT_HOUR,
            device_class=DEVICE_CLASS_DURATION,
            state_class=STATE_CLASS_TOTAL_INCREASING,
        ),
    )


def _fan_level(name: str, topic: str) -> Definition:
    return Definition(name, topic, _options(True, unit_of_measurement=UNIT_PERCENT, icon=ICON_FAN))


def _counter(name: str, topic: str) -> Definition:
    return Definition(name, topic, _options(True, state_class=STATE_CLASS_TOTAL_INCREASING))


DEFINITIONS = {
    "water_temperature": _temperature("Water temperature", "main/waterTemp"),
    "water_temperature_upper": _temperature("Water temperature upper", "main/waterTempUpper"),
    "water_temperature_lower": _temperature("Water temperature lower", "main/waterTempLower"),
    "supply_air_temperature": _temperature("Supply air temperature", "main/supplyAirTemp"),
    "evaporator_temperature_upper": _temperature("Evaporator temperature upper", "main/evaporatorAirTemp"),
    "evaporator_temperature_lower": _temperature("Evaporator temperature lower", "main/evaporatorAirTempLower"),
    "compressor_temperature": _temperature("Compressor outlet temperature", "main/compressorOutletTemp"),
    "fan_speed": Definition(
        "Fan speed",
        "main/fanPWM",
        _options(unit_of_measurement=UNIT_PERCENT, state_class=STATE_CLASS_MEASUREMENT, icon=ICON_FAN),
    ),
    "power_total": _power("Power", "energy/powerTotal"),
    "power_heat_pump": _power("Power heat pump", "energy/powerHeatpump"),
    "power_heating_element": _power("Power heating element", "energy/powerHeatingElem"),
    "energy_total": Definition(
        "Energy",
        "energy/totalEnergyWh",
        _options(
            unit_of_measurement=UNIT_WATT_HOURS,
            device_class=DEVICE_CLASS_ENERGY,
            state_class=STATE_CLASS_TOTAL_INCREASING,
        ),
    ),
    "voltage": Definition(
        "Voltage",
        "energy/voltageGrid",
        _options(
            unit_of_measurement=UNIT_VOLT, device_class=DEVICE_CLASS_VOLTAGE, state_class=STATE_CLASS_MEASUREMENT
        ),
    ),
    "current": Definition(
        "Current",
        "energy/amperage",
        _options(
            unit_of_measurement=UNIT_AMPERE,
            device_class=DEVICE_CLASS_CURRENT,
            state_class=STATE_CLASS_MEASUREMENT,
            accuracy_decimals=2,
        ),
    ),
    "hours_heat_pump": _hours("Operating hours heat pump", "energy/totalHeatpumpHours"),
    "hours_heating_element": _hours("Operating hours heating element", "energy/totalHeatingElemHours"),
    "hours_total": _hours("Operating hours", "energy/totalHours"),
    "water_production": Definition(
        "Water production",
        "energy/totalWaterProduction",
        _options(unit_of_measurement="L", state_class=STATE_CLASS_TOTAL_INCREASING),
    ),
    "error_code": Definition("Error code", "main/errorCode", _options(True, icon="mdi:alert-circle-outline")),
    "anti_legionella_cycles": Definition(
        "Anti-legionella cycles per month", "hmi/antiLegionellaPerMonth", _options(True, icon="mdi:bacteria-outline")
    ),
    # Settings of the main controller
    "setting_fan_level_1": _fan_level("Fan level 1", "main/settingPWM_1"),
    "setting_fan_level_2": _fan_level("Fan level 2", "main/settingPWM_2"),
    "setting_fan_level_3": _fan_level("Fan level 3", "main/settingPWM_3"),
    "setting_min_target_temperature": _limit("Minimum target temperature", "main/settingMinTargetTemp"),
    "setting_anti_legionella_temperature": _limit("Anti-legionella temperature", "main/settingMinLegionellaTemp"),
    "setting_heating_element_power": Definition(
        "Installed heating element power",
        "main/settingWattageElement",
        _options(True, unit_of_measurement=UNIT_WATT, device_class=DEVICE_CLASS_POWER),
    ),
    "setting_boiler_capacity": Definition(
        "Boiler capacity", "main/settingBoilerCapacity", _options(True, unit_of_measurement="L")
    ),
    # Limits which the controller observed
    "air_temperature_max": _limit("Air temperature maximum", "energy/diagAirTempMax"),
    "air_temperature_min": _limit("Air temperature minimum", "energy/diagAirTempMin"),
    "evaporator_temperature_upper_max": _limit("Evaporator temperature upper maximum", "energy/diagEvaUpperMax"),
    "evaporator_temperature_upper_min": _limit("Evaporator temperature upper minimum", "energy/diagEvaUpperMin"),
    "evaporator_temperature_lower_max": _limit("Evaporator temperature lower maximum", "energy/diagEvaLowerMax"),
    "evaporator_temperature_lower_min": _limit("Evaporator temperature lower minimum", "energy/diagEvaLowerMin"),
    "compressor_temperature_max": _limit("Compressor temperature maximum", "energy/diagCompressorMax"),
    "compressor_temperature_min": _limit("Compressor temperature minimum", "energy/diagCompressorMin"),
    "water_temperature_max": _limit("Water temperature maximum", "energy/diagWaterTempMax"),
    "water_temperature_min": _limit("Water temperature minimum", "energy/diagWaterTempMin"),
    # Quality of the connections
    "hmi_frames": _counter("HMI frames", "stats/hmi/msgHandled"),
    "hmi_checksum_errors": _counter("HMI checksum errors", "stats/hmi/msgCRCNOK"),
    "hmi_dropped_bytes": _counter("HMI dropped bytes", "stats/hmi/droppedBytes"),
    "main_frames": _counter("Main controller frames", "stats/main/msgHandled"),
    "main_checksum_errors": _counter("Main controller checksum errors", "stats/main/msgCRCNOK"),
    "main_dropped_bytes": _counter("Main controller dropped bytes", "stats/main/droppedBytes"),
}

CONFIG_SCHEMA = typed_schema(
    {key: (entry.name, sensor.sensor_schema(AquaSensor, **entry.options)) for key, entry in DEFINITIONS.items()}
)


async def to_code(config: ConfigType) -> None:
    var = await sensor.new_sensor(config)
    await add_listener(var, config, DEFINITIONS[config[CONF_TYPE]].topic)
