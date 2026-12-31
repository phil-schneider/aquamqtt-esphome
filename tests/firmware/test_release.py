"""The published firmware: everything which belongs to one house is entered on the web page."""

import base64
from datetime import datetime
import json
import re
import time
from zoneinfo import ZoneInfo

from aioesphomeapi import APIConnectionError
from esphome import espota2
import pytest

from build import BUILD
from helpers import Web, firmware, home_assistant, wait_until

DEFAULT_PASSWORD = "aquamqtt"
PASSWORD = "My own #1 & more"
LOGIN = ("heat-pump", "mqtt %20+secret")
HIDDEN = "********"


def set_text(web: Web, name: str, value: str):
    response = web.post(f"/text/{name}/set", params={"value": value})
    assert response.ok, response.text


def restart(house, web: Web, password: str | None = None):
    start = len(house.device.log)
    assert web.post("/button/Restart/press").ok
    house.device.wait_for_log("Web Server", start=start)
    if password:
        web.password = password
    web.wait()


def ota(device, password: str) -> int:
    code, _ = espota2.run_ota("127.0.0.1", device.ota_port, password, BUILD / "release-ota.bin")
    return code


def test_first_installation(house):
    house.start("next", firmware="release", login=LOGIN)
    web = Web(house.device, DEFAULT_PASSWORD)
    web.wait()
    # The heat pump works without any settings
    wait_until(lambda: len(house.pump.answers) > 5, 15)
    assert web.get("/", auth=None).status_code == 401
    assert web.state("text/MQTT broker") == ""
    assert web.state("text/Device password") == HIDDEN

    set_text(web, "MQTT broker", "10.0.2.100:1883")
    set_text(web, "MQTT user", LOGIN[0])
    set_text(web, "MQTT password", LOGIN[1])
    set_text(web, "Device password", PASSWORD)
    wait_until(lambda: web.state("text/Device password") == HIDDEN)
    assert web.state("text/MQTT password") == HIDDEN
    assert not house.broker.messages

    restart(house, web, PASSWORD)
    assert Web(house.device, DEFAULT_PASSWORD).get("/").status_code == 401
    wait_until(lambda: house.broker.values.get("aquamqtt/stats/lwlState") == "ONLINE", 30)
    wait_until(lambda: "aquamqtt/main/waterTemp" in house.broker.values)
    assert web.state("text/MQTT broker") == "10.0.2.100:1883"
    for secret in (PASSWORD, LOGIN[1]):
        assert secret not in house.device.log

    # Updates need the new password and keep the settings
    assert ota(house.device, DEFAULT_PASSWORD) != 0
    assert ota(house.device, PASSWORD) == 0
    time.sleep(3)
    web.wait()
    time.sleep(5)
    count = len(house.broker.messages)
    assert web.upload(firmware("release")).ok
    wait_until(lambda: ("aquamqtt/stats/lwlState", "ONLINE", False) in house.broker.messages[count:], 60)
    web.wait()
    house.pump.clear()
    wait_until(lambda: len(house.pump.answers) > 5, 15)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("Device password", "short"),
        ("Device password", "x" * 64),
        ("Device password", "Passw\u00f6rter"),
        ("Device password", HIDDEN),
        ("MQTT user", "x" * 129),
        ("MQTT user", "two\nlines"),
    ],
)
def test_invalid_settings(house, name, value):
    """Nobody is locked out by a password which can not be used."""
    house.start("next", firmware="release", broker=False)
    web = Web(house.device, DEFAULT_PASSWORD)
    web.wait()
    before = web.state(f"text/{name}")
    web.post(f"/text/{name}/set", params={"value": value})
    time.sleep(1)
    restart(house, web)
    assert web.state(f"text/{name}") == before


@pytest.mark.parametrize("broker", ["10.0.2.100:port", "10.0.2.100:0", ":", "10.0.2.100:99999"])
def test_invalid_broker(house, broker):
    house.start("next", firmware="release")
    web = Web(house.device, DEFAULT_PASSWORD)
    web.wait()
    set_text(web, "MQTT broker", broker)
    time.sleep(1)
    restart(house, web)
    house.pump.clear()
    wait_until(lambda: len(house.pump.answers) > 5, 15)
    assert not house.broker.messages
    # It can be corrected, also with spaces of a copied text
    set_text(web, "MQTT broker", " 10.0.2.100 ")
    time.sleep(1)
    restart(house, web)
    wait_until(lambda: house.broker.values.get("aquamqtt/stats/lwlState") == "ONLINE", 30)


@pytest.mark.parametrize(("protocol", "power"), [("next", "powerTotal"), ("legacy-xor", "powerHeatpump")])
def test_topics(house, protocol, power):
    """The topics of AquaMQTT with an own prefix and those of an energy manager."""
    house.start(protocol, firmware="release")
    web = Web(house.device, DEFAULT_PASSWORD)
    web.wait()
    assert web.state("text/MQTT topic") == "aquamqtt"
    set_text(web, "MQTT broker", "10.0.2.100")
    set_text(web, "MQTT topic", "house/heat pump/")
    set_text(web, "Topic PV mode heat pump", "openWB/set/Devices/1/ReqRelay")
    set_text(web, "Topic PV mode heating element", "openWB/set/Devices/2/ReqRelay")
    set_text(web, "Topic power heat pump", "openWB/set/Devices/1/Aktpower")
    set_text(web, "Topic power heating element", "openWB/#")
    restart(house, web)
    broker = house.broker
    wait_until(lambda: broker.values.get("house/heat pump/stats/lwlState") == "ONLINE", 30)
    wait_until(lambda: "openWB/set/Devices/1/Aktpower" in broker.values)
    assert broker.values["openWB/set/Devices/1/Aktpower"] == broker.values[f"house/heat pump/energy/{power}"]
    assert not [topic for topic in broker.values if topic.startswith("aquamqtt/") or "#" in topic]

    for device, switch in ((1, "PV mode heat pump"), (2, "PV mode heating element")):
        for payload, state in (("1", "ON"), ("0", "OFF")):
            broker.client.publish(f"openWB/set/Devices/{device}/ReqRelay", payload)
            wait_until(lambda: web.state(f"switch/{switch}") == state, 10, f"{switch} is not {state}")
    broker.client.publish("house/heat pump/ctrl/operationMode", "ABSENCE")
    wait_until(lambda: web.state("select/Operation mode") == "ABSENCE", 10)
    assert web.post("/switch/MQTT/turn_off").ok
    wait_until(lambda: broker.values["house/heat pump/stats/lwlState"] == "OFFLINE", 10)


@pytest.mark.parametrize("topic", ["house/#", "/", "+"])
def test_invalid_topic(house, topic):
    house.start("next", firmware="release")
    web = Web(house.device, DEFAULT_PASSWORD)
    web.wait()
    set_text(web, "MQTT broker", "10.0.2.100")
    set_text(web, "MQTT topic", topic)
    restart(house, web)
    wait_until(lambda: house.broker.values.get("aquamqtt/stats/lwlState") == "ONLINE", 30)


def test_long_settings(house):
    """Special characters are three times as long in the address, with the header fields of a browser."""
    house.start("next", firmware="release", broker=False)
    web = Web(house.device, DEFAULT_PASSWORD)
    web.wait()
    browser = {"User-Agent": "Mozilla/5.0 " + "x" * 120, "Referer": web.url + "/", "Accept-Language": "de" * 20}
    for name, value in (("MQTT password", "#" * 128), ("Topic power heating element", "a/" + "&/ " * 41 + "end")):
        assert web.post(f"/text/{name}/set", params={"value": value}, headers=browser).ok
        shown = HIDDEN if "password" in name else value
        wait_until(lambda: web.state(f"text/{name}") == shown, 5, name)


def test_clock(house):
    """Time zone, time server and whether the heat pump gets the time, needs the internet."""
    house.start("next", firmware="release", broker=False)
    web = Web(house.device, DEFAULT_PASSWORD)
    web.wait()

    def shown() -> int:
        hour, minute = map(int, web.state("text_sensor/Heat pump time").split(":"))
        return hour * 60 + minute

    def expected(zone: str) -> int:
        now = datetime.now(ZoneInfo(zone))
        return now.hour * 60 + now.minute

    def correct(zone: str) -> bool:
        return (shown() - expected(zone)) % 1440 in (0, 1, 1439)

    try:
        house.device.wait_for_log("Synchronized time", 25)
    except AssertionError:
        pytest.skip("no time server reachable")
    wait_until(lambda: correct("Europe/Berlin"), 15)
    set_text(web, "Time server", "time.cloudflare.com")
    for option, zone in (
        ("Western Europe (London, Lisbon)", "Europe/London"),
        ("Eastern Europe (Helsinki, Athens)", "Europe/Helsinki"),
    ):
        assert web.post("/select/Time zone/set", params={"option": option}).ok
        start = len(house.device.log)
        restart(house, web)
        house.device.wait_for_log("Time server: time.cloudflare.com", start=start)
        house.device.wait_for_log("Synchronized time", 40, start=start)
        wait_until(lambda: correct(zone), 15, zone)

    # Then the HMI of the simulation uses its own clock
    assert web.post("/switch/Set the clock of the heat pump/turn_off").ok
    wait_until(lambda: not correct("Europe/Helsinki"), 15)
    restart(house, web)
    time.sleep(15)
    assert not correct("Europe/Helsinki")


def test_page(house):
    """The page of ESPHome with the background for light and dark."""
    house.start("next", firmware="release", broker=False)
    web = Web(house.device, DEFAULT_PASSWORD)
    web.wait()
    assert web.get("/", auth=None).status_code == 401
    page = web.get("/").text
    assert "html{background:Canvas" in page and "<esp-app>" in page
    # Every setting of the device can be saved, except for the passwords
    saved = set(json.loads(re.search(r"const SETTINGS = (\[.*?\]);", page)[1]))
    for setting in saved:
        assert web.get(f"/{setting}").json()["value"] is not None

    async def settings(_client, entities, _states):
        domains = {"Text": "text", "Select": "select", "Number": "number", "Switch": "switch"}
        config = {f"{domains[kind]}/{name}" for (kind, name), e in entities.items() if kind in domains and e.entity_category == 1}
        return config

    of_heat_pump = {"select/Installation", "select/Fan exhaust", "select/Air duct"}
    passwords = {"text/Device password", "text/MQTT password"}
    assert home_assistant(house.device, settings, key=None) - of_heat_pump - passwords == saved
    assert not re.search(r"""(src|href)=["']?https?://(?!esphome\.io)""", page)


def test_serial_format(house):
    house.start("next", firmware="release", broker=False)
    web = Web(house.device, DEFAULT_PASSWORD)
    web.wait()
    assert web.state("select/Serial format") == "8N2"
    house.device.wait_for_log("stop bits 2")
    assert "stop bits 1" not in house.device.log
    assert web.post("/select/Serial format/set", params={"option": "8N1"}).ok
    time.sleep(1)
    restart(house, web)
    house.device.wait_for_log("stop bits 1")
    assert web.state("select/Serial format") == "8N1"


def test_home_assistant_creates_the_key(house):
    house.start("next", firmware="release", broker=False)
    Web(house.device, DEFAULT_PASSWORD).wait()
    key = base64.b64encode(bytes(range(32, 64)))

    async def set_key(client, _entities, _states):
        assert await client.noise_encryption_set_key(key)

    async def name(client, _entities, _states):
        return (await client.device_info()).friendly_name

    home_assistant(house.device, set_key, key=None)
    time.sleep(2)
    assert home_assistant(house.device, name, key=key.decode()) == "AquaMQTT DHW Heat Pump"
    with pytest.raises(APIConnectionError):
        home_assistant(house.device, name, key=None)
    house.power_cycle()
    Web(house.device, DEFAULT_PASSWORD).wait()
    assert home_assistant(house.device, name, key=key.decode()) == "AquaMQTT DHW Heat Pump"
    with pytest.raises(APIConnectionError):
        home_assistant(house.device, name, key=None)
