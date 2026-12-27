"""Intended differences to AquaMQTT. Every test shows the behaviour of the original and of the port."""

import random

import pytest

import frames
from checks import assert_valid, unanswered_requests
from scenarios import heat_pump
from simulation import Scenario, run


def crc_with(byte_position: int, rng: random.Random) -> bytes:
    """A legacy HMI payload whose first crc byte is also a correct xor checksum."""
    while True:
        payload = frames.random_payload(rng, 35)
        if frames.crc16(payload) >> 8 == frames.xor(payload):
            return payload


def test_checksum_type_is_not_guessed():
    """If the first crc byte equals the xor checksum, AquaMQTT uses the wrong checksum type until it is restarted.
    This happens with one of 256 frames, one correct frame before is enough to avoid it."""
    rng = random.Random(1)
    main = heat_pump("legacy-crc", 20_000, rng)
    for frame_id in (193, 67, 74):
        payload = frames.random_payload(rng, frames.PROTOCOLS["legacy-crc"][2][frame_id])
        while frames.crc16(payload) >> 8 != frames.xor(payload):
            payload = frames.random_payload(rng, len(payload))
        main.main(0, frame_id, payload)
    main.hmi(0, crc_with(0, rng))
    port = run("port", main)
    assert all(b.data[-2:] == frames.crc16(b.data[:-2]).to_bytes(2, "big") for b in port.sent("main"))
    assert not unanswered_requests(port, 3_000)
    original = run("original", main)
    assert any(len(b.data) == 36 for b in original.sent("main"))


@pytest.mark.parametrize("protocol", ["legacy-crc", "legacy-xor", "next"])
def test_pv_mode_enables_heating_element(protocol):
    """With a disabled heating element, AquaMQTT does not activate the emergency mode."""
    rng = random.Random(2)
    scenario = heat_pump(protocol, 20_000, rng)
    # emergency mode off, heating element off
    payload = bytearray(frames.random_payload(rng, frames.PROTOCOLS[protocol][2][194]))
    if protocol == "next":
        payload[5] &= ~0x01
        payload[8] |= 0x04
    else:
        payload[6] &= ~0x01
        payload[9] &= ~0x04
    scenario.hmi(0, bytes(payload)).command(5_000, "flagPVModeHeatElement", "1")
    original, port = run("original", scenario), run("port", scenario)
    assert original.values("hmi/emergencyModeEnabled")[-1] == "0"
    assert port.values("hmi/emergencyModeEnabled")[-1] == "1"
    assert port.values("hmi/heatingElementEnabled")[-1] == "1"


@pytest.mark.parametrize("protocol", ["legacy-crc", "legacy-xor", "next"])
def test_disable_emergency_mode_and_heating_element(protocol):
    """While emergency mode is active, AquaMQTT ignores that the heating element is disabled as well."""
    rng = random.Random(3)
    scenario = heat_pump(protocol, 20_000, rng)
    payload = bytearray(frames.random_payload(rng, frames.PROTOCOLS[protocol][2][194]))
    if protocol == "next":
        payload[5] |= 0x01
        payload[8] &= ~0x04
    else:
        payload[6] |= 0x01
        payload[9] |= 0x04
    scenario.hmi(0, bytes(payload))
    scenario.command(5_000, "emergencyModeEnabled", "0").command(5_000, "heatingElementEnabled", "0")
    original, port = run("original", scenario), run("port", scenario)
    assert original.values("hmi/heatingElementEnabled")[-1] == "1"
    assert port.values("hmi/heatingElementEnabled")[-1] == "0"
    assert port.values("hmi/emergencyModeEnabled")[-1] == "0"


def test_temperature_filter():
    """AquaMQTT starts the filter at 0 degree and only updates it if the frame changes."""
    scenario = Scenario(60_000).hmi(0, frames.NEXT_HMI).main(0, 193, frames.NEXT_MAIN).main(0, 67, frames.NEXT_ENERGY)
    temperature = frames.NEXT_MAIN[1] + frames.NEXT_MAIN[2] / 10
    original, port = run("original", scenario), run("port", scenario)
    assert float(original.values("main/waterTemp")[-1]) < temperature - 3
    assert [float(v) for v in port.values("main/waterTemp")] == [temperature]
    # a change arrives without further changes
    changed = bytearray(frames.NEXT_MAIN)
    changed[1] += 5
    port = run("port", scenario.main(10_000, 193, bytes(changed)))
    values = [float(v) for v in port.values("main/waterTemp")]
    assert values == sorted(values) and values[-1] == pytest.approx(temperature + 5, abs=0.11)


@pytest.mark.parametrize("protocol", ["legacy-crc", "legacy-xor", "next"])
def test_request_value_inside_of_an_error_frame(protocol):
    """AquaMQTT answers the value 194 inside of an error frame and disturbs the frame."""
    rng = random.Random(4)
    scenario = heat_pump(protocol, 20_000, rng)
    payload = bytearray(frames.random_payload(rng, frames.PROTOCOLS[protocol][2][74]))
    payload[20] = 194
    scenario.main(5_000, 74, bytes(payload))
    # The first request is lost if the error frame is not received completely
    original, port = run("original", scenario), run("port", scenario)
    assert original.collisions
    assert not port.collisions
    assert not unanswered_requests(port, 2_000)
    assert_valid(port, protocol)


def test_power_total_of_next():
    """The library announces this value, but reads it as powerHeatpump. AquaMQTT always sends 0."""
    payload = bytearray(frames.NEXT_ENERGY)
    payload[20], payload[21], payload[22] = 0, 0, 0
    positions = {}
    for position in range(1, 45):
        changed = bytearray(payload)
        changed[position] ^= 0x01
        positions[position] = bytes(changed)
    scenario = Scenario(10_000).hmi(0, frames.NEXT_HMI).main(0, 193, frames.NEXT_MAIN)
    payload[21], payload[22] = 0x2C, 0x01
    scenario.main(0, 67, bytes(payload))
    assert run("original", scenario).values("energy/powerTotal") == ["0"]
    assert run("port", scenario).values("energy/powerTotal") == ["300"]


@pytest.mark.parametrize(
    "name,topic,valid,invalid",
    [
        ("operationMode", "hmi/operationMode", "BOOST", "boost please"),
        ("waterTempTarget", "hmi/waterTempTarget", "55", "abc"),
        ("waterTempTarget", "hmi/waterTempTarget", "55", "90"),
        ("waterTempTarget", "hmi/waterTempTarget", "55", "nan"),
        ("configFanExhaust", "hmi/configFanExhaust", "LOW SPEED", "XXL"),
    ],
)
def test_invalid_command_keeps_the_override(name, topic, valid, invalid):
    """AquaMQTT removes the override, or uses an unlimited value."""
    scenario = Scenario(15_000).hmi(0, frames.NEXT_HMI).main(0, 193, frames.NEXT_MAIN).main(0, 67, frames.NEXT_ENERGY)
    scenario.command(5_000, name, valid).command(8_000, name, invalid)
    assert float_or_text(run("port", scenario).values(topic)[-1]) == float_or_text(valid)
    assert float_or_text(run("original", scenario).values(topic)[-1]) != float_or_text(valid)


def float_or_text(value: str):
    try:
        return float(value)
    except ValueError:
        return value


def test_reset_ends_pv_modes():
    """The reset button of AquaMQTT keeps the PV modes."""
    scenario = Scenario(20_000).hmi(0, frames.NEXT_HMI).main(0, 193, frames.NEXT_MAIN).main(0, 67, frames.NEXT_ENERGY)
    scenario.command(4_000, "flagPVModeHeatPump", "1").command(4_000, "operationMode", "AUTO")
    scenario.command(10_000, "reset", "1")
    assert run("original", scenario).values("stats/overrideMode")[-1] == "PV HP"
    port = run("port", scenario)
    assert port.values("stats/overrideMode")[-1] == "DEFAULT"
    assert port.sent("main")[-1].data[:-1] == frames.NEXT_HMI


def test_pv_timeout():
    """New and disabled by default: a PV mode ends if the command is not repeated."""
    scenario = Scenario(40_000).hmi(0, frames.NEXT_HMI).main(0, 193, frames.NEXT_MAIN).main(0, 67, frames.NEXT_ENERGY)
    scenario.command(3_000, "flagPVModeHeatPump", "1").command(12_000, "flagPVModeHeatPump", "1")
    assert run("port", scenario).values("stats/overrideMode")[-1] == "PV HP"
    scenario.command(0, "pvTimeout", "10000")
    states = [(m.time_ms, m.payload) for m in run("port", scenario).mqtt if m.topic == "aquamqtt/stats/overrideMode"]
    assert {p for t, p in states if 3_100 < t < 22_000} == {"PV HP"}
    assert {p for t, p in states if t > 22_100} == {"DEFAULT"}


def test_wrong_protocol_is_corrected():
    """A disturbance which looks like a valid frame of another protocol blocks AquaMQTT until it is restarted."""
    rng = random.Random(5)
    foreign = frames.random_payload(rng, frames.PROTOCOLS["legacy-xor"][2][67])
    scenario = heat_pump("next", 90_000, rng, boot_ms=100, main_start_us=1_000_000)
    scenario.at(0, "power hmi 0").at(2_000, "power hmi 1")
    scenario.at(300, f"noise main {(bytes([67]) + frames.with_checksum(foreign, False)).hex()}")
    original, port = run("original", scenario), run("port", scenario)
    assert unanswered_requests(original, 60_000)
    assert not unanswered_requests(port, 60_000)
