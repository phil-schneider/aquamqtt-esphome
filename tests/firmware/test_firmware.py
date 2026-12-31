"""The real firmware in the emulator, connected with a simulated heat pump, MQTT, Home Assistant and a browser."""

import asyncio
import random
import re
import time

from aioesphomeapi import WaterHeaterMode
import pytest

import checks
import frames
from helpers import Web, eventually, home_assistant, wait_until
from scenarios import send
from simulation import Message, Scenario, Trace, run

PROTOCOLS = list(frames.PROTOCOLS)
# These depend on the network, not on the heat pump
NETWORK = {"aquamqtt/stats/ipAddress", "aquamqtt/stats/rssiDb"}
COMMANDS = [("operationMode", "BOOST"), ("waterTempTarget", "53"), ("heatingElementEnabled", "0")]


def simulate(program: str, protocol: str, payloads: dict[int, bytes], commands=()) -> Trace:
    crc16, odyssee, _ = frames.PROTOCOLS[protocol]
    scenario = Scenario(40000, crc16=crc16, odyssee=odyssee)
    for frame_id, payload in payloads.items():
        send(scenario, 0, frame_id, payload)
    for index, (name, value) in enumerate(commands):
        scenario.command(8000 + index * 500, name, value)
    return run(program, scenario)


def without_clock(payload: bytes, protocol: str) -> bytes:
    """The time in the frame is replaced as soon as the device knows it, compared by its own test."""
    first = 17 if protocol.startswith("legacy") else 16
    positions = range(first, first + 5)
    return bytes(0 if index in positions else value for index, value in enumerate(payload))


@pytest.mark.parametrize("protocol", PROTOCOLS)
def test_same_as_the_original(house, protocol):
    """Bus and MQTT of the real firmware against the original AquaMQTT in the simulation."""
    house.start(protocol)
    pump, broker = house.pump, house.broker
    wait_until(lambda: len(pump.answers) > 3, 30, "no answer to the main controller")
    wait_until(lambda: broker.values.get("aquamqtt/stats/lwlState") == "ONLINE", 30)
    for name, value in COMMANDS:
        broker.command(name, value)
    time.sleep(12)
    pump.clear()
    time.sleep(6)

    original = simulate("original-fixed", protocol, house.payloads, COMMANDS)
    expected = [b.data for b in original.sent("main")][-1]
    length = expected[0]
    assert pump.answers and not pump.invalid
    for _, payload in pump.answers:
        assert without_clock(payload, protocol) == without_clock(expected[:length], protocol)
    shown = {frame_id: payload for _, frame_id, payload in pump.shown}
    expected_shown = {b.data[0]: b.data[1:] for b in original.sent("hmi") if len(b.data) > 1}
    assert shown.keys() == expected_shown.keys()
    for frame_id, payload in shown.items():
        assert payload == expected_shown[frame_id][: len(payload)], frame_id

    trace = Trace()
    for topic, payload, retained in broker.messages:
        if not topic.startswith("aquamqtt/ctrl/"):
            trace.mqtt.append(Message(0, topic, re.sub(r"[\n]", "?", payload), retained))
    left, right = original.last(), trace.last()
    ignored = {"aquamqtt/stats/lwlState", *NETWORK}
    assert left.keys() - ignored == right.keys() - ignored
    for topic in left.keys() - ignored:
        if topic in checks.FILTERED:
            assert abs(float(left[topic][0]) - float(right[topic][0])) <= 0.1001, topic
        else:
            assert left[topic][0] == right[topic][0], topic


def test_runs_without_a_gap(house):
    """The bus works while the network is used."""
    house.start("next")
    web = Web(house.device)
    web.wait()
    pump = house.pump
    wait_until(lambda: len(pump.answers) > 3)
    pump.clear()
    end = time.monotonic() + 30
    while time.monotonic() < end:
        assert web.get("/").ok
        assert web.state("binary_sensor/Main controller connected") in ("ON", "OFF", "NA")
    total = len(pump.answers) + len(pump.unanswered)
    print(f"answered {len(pump.answers)} of {total}, invalid {len(pump.invalid)}")
    assert total > 60
    # The emulator is not a real time system, single delays are caused by this computer
    assert len(pump.unanswered) + len(pump.invalid) <= total * 0.03


def test_home_assistant(house):
    house.start("next")
    Web(house.device).wait()
    pump = house.pump

    async def use(client, entities, states):
        info = await client.device_info()
        assert info.project_name == "aquamqtt.aquamqtt-esphome"
        sensors = {name for kind, name in entities if kind == "Sensor"}
        assert {"Water temperature", "Power", "Energy", "Fan speed"} <= sensors
        assert {("TextSensor", "Uptime"), ("TextSensor", "Last restart")} <= entities.keys()
        assert len(entities) > 80

        await eventually(lambda: ("WaterHeater", "Water heater") in states, message="no water heater")
        await eventually(lambda: ("Sensor", "Water temperature") in states and states["Sensor", "Water temperature"].state > 0)
        heater = states["WaterHeater", "Water heater"]
        assert heater.current_temperature == pytest.approx(states["Sensor", "Water temperature"].state, abs=0.2)

        async def answers_change(command):
            before = without_clock(pump.answers[-1][1], "next")
            command()
            await eventually(lambda: without_clock(pump.answers[-1][1], "next") != before, 5, "the main controller did not get the change")

        client_select = entities["Select", "Operation mode"].key
        await answers_change(lambda: client.select_command(client_select, "ABSENCE"))
        await eventually(lambda: states["Select", "Operation mode"].state == "ABSENCE")
        await eventually(lambda: states["WaterHeater", "Water heater"].state & 1)
        key = entities["WaterHeater", "Water heater"].key
        await answers_change(lambda: client.water_heater_command(key, away=False, mode=WaterHeaterMode.HIGH_DEMAND))
        await eventually(lambda: states["Select", "Operation mode"].state == "BOOST")
        # BOOST always uses the highest temperature, as in AquaMQTT
        assert states["Number", "Target temperature"].state == 62
        await answers_change(lambda: client.water_heater_command(key, mode=WaterHeaterMode.ECO))
        await eventually(lambda: states["Select", "Operation mode"].state == "MAN ECO ON")
        await answers_change(lambda: client.water_heater_command(key, target_temperature=51))
        await eventually(lambda: states["Number", "Target temperature"].state == 51)
        await answers_change(lambda: client.number_command(entities["Number", "Target temperature"].key, 55))
        await eventually(lambda: states["WaterHeater", "Water heater"].target_temperature == 55)
        await answers_change(lambda: client.switch_command(entities["Switch", "PV mode heat pump"].key, True))
        await eventually(lambda: states["TextSensor", "Override mode"].state == "PV HP")
        await answers_change(lambda: client.button_command(entities["Button", "Reset overrides"].key))
        await eventually(lambda: not states["Switch", "PV mode heat pump"].state)

    home_assistant(house.device, use)
    time.sleep(1)
    assert without_clock(pump.answers[-1][1], "next") == without_clock(house.payloads[194], "next")


def test_versions_which_are_not_text(house):
    """Home Assistant closes the connection if a text is not valid."""
    house.start("next")
    payload = bytearray(house.payloads[193])
    for index in range(1, len(payload)):
        payload[index] = random.Random(index).randrange(0x80, 0xC0)
    house.pump.payloads[193] = bytes(payload)
    Web(house.device).wait()

    async def use(client, _entities, states):
        await eventually(lambda: ("TextSensor", "Main controller software version") in states)
        await asyncio.sleep(3)
        await client.device_info()

    home_assistant(house.device, use)


def test_web_page(house):
    house.start("next")
    web = Web(house.device)
    web.wait()
    assert web.get("/", auth=None).status_code == 401
    assert web.post("/switch/PV mode heat pump/turn_on", auth=None).status_code == 401
    page = web.get("/")
    assert "<html" in page.text and "https://" not in re.sub(r"https://esphome\.io\S*", "", page.text[:2000])

    version = web.state("text_sensor/Firmware version")
    assert re.fullmatch(r"0\.0\.1.*, built 20\d\d-\d\d-\d\d .*", version)
    assert re.fullmatch(r"20\d\d\.\d+\.\d+ \(config hash 0x[0-9a-f]+\)", web.state("text_sensor/ESPHome version")), version
    wait_until(lambda: web.state("text_sensor/Protocol") == "NEXT")

    before = without_clock(house.pump.answers[-1][1], "next")
    assert web.post("/select/Operation mode/set?option=ABSENCE").ok
    wait_until(lambda: without_clock(house.pump.answers[-1][1], "next") != before, 5)
    assert web.state("select/Operation mode") == "ABSENCE"
    assert web.post("/number/Target temperature/set?value=54").ok
    wait_until(lambda: web.state("select/Operation mode") == "ABSENCE", 5)
    assert web.post("/button/Reset overrides/press").ok
    wait_until(lambda: without_clock(house.pump.answers[-1][1], "next") == before, 5)


def test_mqtt_switch(house):
    house.start("next")
    web, broker = Web(house.device), house.broker
    web.wait()
    wait_until(lambda: broker.values.get("aquamqtt/stats/lwlState") == "ONLINE")
    assert web.post("/switch/MQTT/turn_off").ok
    wait_until(lambda: broker.values["aquamqtt/stats/lwlState"] == "OFFLINE", 5)
    time.sleep(2)
    count = len(broker.messages)
    time.sleep(8)
    assert len(broker.messages) == count, "still sending"
    assert web.state("sensor/Water temperature")

    # Still off after a restart
    house.pump.clear()
    assert web.post("/button/Restart/press").ok
    time.sleep(4)
    web.wait()
    assert web.state("switch/MQTT") == "OFF"
    time.sleep(5)
    assert len(broker.messages) == count
    assert house.pump.answers

    assert web.post("/switch/MQTT/turn_on").ok
    wait_until(lambda: broker.values["aquamqtt/stats/lwlState"] == "ONLINE", 20)
    wait_until(lambda: "aquamqtt/main/waterTemp" in {topic for topic, *_ in broker.messages[count:]}, 10)


def test_broker_returns(house):
    house.start("next")
    wait_until(lambda: "aquamqtt/main/waterTemp" in house.broker.values)
    house.broker.stop()
    time.sleep(3)
    house.start_broker()
    wait_until(lambda: "aquamqtt/main/waterTemp" in house.broker.values, 60, "no new connection with the broker")
    house.broker.command("operationMode", "BOOST")
    wait_until(lambda: house.broker.values.get("aquamqtt/hmi/operationMode") == "BOOST", 10)


@pytest.mark.parametrize("silent", [False, True])
def test_without_broker(house, silent):
    """Everything else works and nothing restarts."""
    house.start("next", broker=False)
    if silent:
        house.device.set_broker_port(0)
    web = Web(house.device)
    web.wait()
    house.pump.clear()
    end = time.monotonic() + 25
    while time.monotonic() < end:
        assert web.state("switch/MQTT") == "ON"
        time.sleep(0.5)
    assert house.device.log.count("cpu_start: Multicore app") <= 1
    assert len(house.pump.answers) > 50
    assert len(house.pump.unanswered) <= 3


def test_without_network(house):
    house.start("next", broker=False, network=False)
    wait_until(lambda: len(house.pump.answers) > 3)
    house.pump.clear()
    time.sleep(25)
    assert len(house.pump.answers) > 55
    assert len(house.pump.unanswered) <= 3


def test_time_of_the_network(house):
    """The clock of the device replaces the one of the HMI, needs the internet."""
    house.start("next", broker=False)
    web = Web(house.device)
    web.wait()
    try:
        house.device.wait_for_log("Synchronized time", 25)
    except AssertionError:
        pytest.skip("no time server reachable")
    time.sleep(2)
    now = time.localtime()
    hour, minute = map(int, web.state("text_sensor/Heat pump time").split(":"))
    difference = (hour * 60 + minute - now.tm_hour * 60 - now.tm_min) % 60
    assert difference in (0, 1, 59)
