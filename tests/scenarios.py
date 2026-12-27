"""Randomly generated situations, reproducible by their seed."""

import random

import frames
from simulation import Scenario

COMMANDS = {
    "operationMode": ["ABSENCE", "BOOST", "MAN ECO ON", "MAN ECO OFF", "AUTO", ""],
    "operationType": ["ALWAYS ON", "TIME WINDOW", "OFF-PEAK HOURS", ""],
    "waterTempTarget": ["50", "53.5", "62", "20", ""],
    "heatingElementEnabled": ["1", "0", ""],
    "emergencyModeEnabled": ["1", "0", ""],
    "configInstallation": [
        "HEAT PUMP ONLY",
        "BOILER BACKUP / HEAT PUMP PRIORITY",
        "BOILER BACKUP / HEAT PUMP OPTIMIZED",
        "BOILER BACKUP / BOILER OPTIMIZED",
        "BOILER BACKUP / BOILER PRIORITY",
        "HEAT PUMP AND SOLAR BACKUP",
        "",
    ],
    "configFanExhaust": ["STOP", "LOW SPEED", "HIGH SPEED", ""],
    "configAirduct": ["INT/INT", "INT/EXT", "EXT/EXT", ""],
    "flagPVModeHeatPump": ["1", "0"],
    "flagPVModeHeatElement": ["1", "0"],
}


def heat_pump(protocol: str, duration_ms: int, rng: random.Random, **options) -> Scenario:
    """A running heat pump with random values."""
    crc16, odyssee, _ = frames.PROTOCOLS[protocol]
    scenario = Scenario(duration_ms, crc16=crc16, odyssee=odyssee, **options)
    for frame_id, payload in frames.payloads(protocol, rng).items():
        send(scenario, 0, frame_id, payload)
    return scenario


def send(scenario: Scenario, time_ms: int, frame_id: int, payload: bytes):
    if frame_id == 194:
        scenario.hmi(time_ms, payload)
    else:
        scenario.main(time_ms, frame_id, payload)


def change_values(scenario: Scenario, protocol: str, rng: random.Random, start_ms: int, end_ms: int):
    """Every frame changes completely or in one byte from time to time."""
    lengths = frames.PROTOCOLS[protocol][2]
    current = frames.payloads(protocol, rng)
    time_ms = start_ms
    while time_ms < end_ms:
        frame_id = rng.choice(list(lengths))
        new = frames.random_payload(rng, lengths[frame_id])
        if rng.random() < 0.6:
            position = rng.randrange(1, lengths[frame_id])
            single = current[frame_id][:position] + new[position : position + 1] + current[frame_id][position + 1 :]
            new = new if frames.contains_request(single) else single
        current[frame_id] = new
        send(scenario, time_ms, frame_id, new)
        time_ms += rng.randrange(1500, 4000)


def change_overrides(scenario: Scenario, rng: random.Random, start_ms: int, end_ms: int):
    time_ms = start_ms
    current = {}
    while time_ms < end_ms:
        name = rng.choice(list(COMMANDS))
        value = rng.choice(COMMANDS[name])
        # AquaMQTT cannot disable both at once, see test_differences.py
        if {**current, name: value}.items() >= {"heatingElementEnabled": "0", "emergencyModeEnabled": "0"}.items():
            value = "1"
        current[name] = value
        scenario.command(time_ms, name, value)
        time_ms += rng.randrange(2000, 5000)


def disturb(scenario: Scenario, rng: random.Random, start_ms: int, end_ms: int):
    """Lost and wrong bytes, noise and controllers without power."""
    time_ms = start_ms
    while time_ms < end_ms:
        bus = rng.choice(["hmi", "main"])
        kind = rng.choice(["drop", "flip", "noise", "power"])
        if kind == "noise":
            values = [194, 193, 67, 74, 217, 35, 34, 0, 255] + list(range(256))
            scenario.at(time_ms, f"noise {bus} {bytes(rng.choice(values) for _ in range(rng.randrange(1, 40))).hex()}")
        elif kind == "power":
            scenario.at(time_ms, f"power {bus} 0")
            scenario.at(time_ms + rng.randrange(50, 3000), f"power {bus} 1")
        elif kind == "flip":
            # the xor checksum does not detect the same error in two bytes
            count = rng.randrange(1, 60) if scenario.options["crc16"] else 1
            scenario.at(time_ms, f"flip {bus} {count}")
        else:
            scenario.at(time_ms, f"drop {bus} {rng.randrange(1, 60)}")
        time_ms += rng.randrange(200, 4000)
