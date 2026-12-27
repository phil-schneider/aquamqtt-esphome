"""The port has to behave like AquaMQTT."""

import random
from concurrent.futures import ThreadPoolExecutor

import pytest

import frames
from checks import assert_same_bus, assert_same_mqtt, assert_valid, unanswered_requests
from scenarios import change_overrides, change_values, heat_pump
from simulation import run

ALL = list(frames.PROTOCOLS)
# AquaMQTT reads this value from the wrong place, see test_differences.py
IGNORED = {"next": {"aquamqtt/energy/powerTotal"}}
SEEDS = 12
CLOCK = 1767225590  # shortly before the end of the year 2025


def both(scenario, original="original-fixed"):
    with ThreadPoolExecutor(2) as pool:
        return pool.map(lambda name: run(name, scenario), (original, "port"))


@pytest.mark.parametrize("seed", range(SEEDS))
@pytest.mark.parametrize("protocol", ALL)
def test_changing_values_and_overrides(protocol, seed):
    """Random values, commands and timing of both controllers."""
    rng = random.Random(f"{protocol}{seed}")
    scenario = heat_pump(
        protocol,
        180_000,
        rng,
        boot_ms=rng.randrange(0, 1000),
        main_start_us=rng.randrange(0, 1_000_000),
        hmi_delay_us=rng.randrange(500, 30_000),
        loopback=seed % 2,
    )
    scenario.at(0, f"clock {CLOCK}")
    change_values(scenario, protocol, rng, 8_000, 150_000)
    change_overrides(scenario, rng, 10_000, 150_000)
    original, port = both(scenario)
    assert_same_bus(original, port, scenario)
    assert_same_mqtt(original, port, IGNORED.get(protocol, set()))
    assert_valid(port, protocol)
    assert not port.collisions
    assert not unanswered_requests(port, 5_000)


@pytest.mark.parametrize("protocol", ALL)
def test_unmodified_original(protocol):
    """Also without the corrections the same bytes are sent, as long as the errors do not matter."""
    rng = random.Random(protocol)
    scenario = heat_pump(protocol, 120_000, rng)
    scenario.at(0, f"clock {CLOCK}")
    change_values(scenario, protocol, rng, 8_000, 100_000)
    original, port = both(scenario, "original")
    assert_same_bus(original, port, scenario)
    assert_same_mqtt(original, port, IGNORED.get(protocol, set()), filters=False)


@pytest.mark.parametrize("name,value", [(n, v) for n in ("flagPVModeHeatPump", "flagPVModeHeatElement") for v in "01"])
@pytest.mark.parametrize("protocol", ALL)
def test_pv_modes(protocol, name, value):
    """PV modes in combination with each other and a normal override."""
    rng = random.Random(1)
    scenario = heat_pump(protocol, 30_000, rng)
    scenario.command(5_000, "waterTempTarget", "51").command(8_000, "flagPVModeHeatPump", "1")
    scenario.command(12_000, "flagPVModeHeatElement", "1").command(16_000, name, value)
    original, port = both(scenario)
    assert_same_bus(original, port, scenario)
    assert_same_mqtt(original, port, IGNORED.get(protocol, set()))


@pytest.mark.parametrize("protocol", ALL)
def test_full_update(protocol):
    """All values are sent again after 30 minutes."""
    scenario = heat_pump(protocol, 31 * 60_000, random.Random(2))
    original, port = both(scenario)
    assert_same_bus(original, port, scenario)
    assert_same_mqtt(original, port, IGNORED.get(protocol, set()))
    for topic in ("hmi/operationMode", "main/waterTemp", "main/stateHeatpump"):
        assert len(port.values(topic)) == 2 == len(original.values(topic)), topic


@pytest.mark.parametrize("protocol", ALL)
def test_listener(protocol):
    """HMI and main controller are connected with each other, nothing may be sent."""
    rng = random.Random(3)
    scenario = heat_pump(protocol, 120_000, rng, listener=True)
    change_values(scenario, protocol, rng, 8_000, 100_000)
    scenario.command(20_000, "operationMode", "BOOST")
    original, port = both(scenario)
    assert_same_mqtt(original, port, IGNORED.get(protocol, set()))
    assert_valid(port, protocol, listener=True)
    assert_valid(original, protocol, listener=True)


@pytest.mark.parametrize("protocol", ALL)
def test_millis_overflow(protocol):
    """After 49.7 days the time starts again with zero."""
    rng = random.Random(4)
    scenario = heat_pump(protocol, 60_000, rng)
    change_values(scenario, protocol, rng, 8_000, 50_000)
    normal = run("port", scenario)
    scenario.options["millis_offset"] = 2**32 - 30_000
    overflow = run("port", scenario)
    assert_same_bus(normal, overflow)
    assert_same_mqtt(normal, overflow)
