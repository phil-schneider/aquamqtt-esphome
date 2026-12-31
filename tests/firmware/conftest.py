from pathlib import Path
import random
import sys

import pytest

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1])]

from broker import Broker  # noqa: E402
from device import Device  # noqa: E402
import frames  # noqa: E402
from heatpump import HeatPump  # noqa: E402


class House:
    """The device with the heat pump and the MQTT broker."""

    def __init__(self, directory: Path):
        self.directory = directory
        self.device: Device | None = None
        self.pump: HeatPump | None = None
        self.broker: Broker | None = None
        self.payloads: dict[int, bytes] = {}

    def start(self, protocol: str = "next", firmware: str = "first", broker: bool = True, network: bool = True, login=None):
        self.device = Device(firmware, self.directory)
        self.device.network = network
        if broker:
            self.start_broker(login)
        self.payloads = realistic_payloads(protocol)
        self.protocol = protocol
        self.power_on()
        return self

    def power_on(self):
        self.device.power_on()
        self.pump = HeatPump(self.protocol, self.payloads, self.device.hmi_port, self.device.main_port)

    def power_cycle(self):
        self.pump.stop()
        self.device.power_off()
        self.power_on()

    def start_broker(self, login=None):
        self.broker = Broker(self.directory, login)
        self.device.set_broker_port(self.broker.port)

    def stop(self):
        if self.pump:
            self.pump.stop()
        if self.device:
            self.device.power_off()
        if self.broker:
            self.broker.stop()


def realistic_payloads(protocol: str) -> dict[int, bytes]:
    result = frames.payloads(protocol, random.Random(protocol))
    if protocol == "next":
        result.update({194: frames.NEXT_HMI, 193: frames.NEXT_MAIN, 67: frames.NEXT_ENERGY})
    elif protocol == "odyssee":
        result[194] = frames.ODYSSEE_HMI
    else:
        result[194] = frames.LEGACY_HMI
    return result


@pytest.fixture
def house(tmp_path):
    result = House(tmp_path)
    yield result
    result.stop()
