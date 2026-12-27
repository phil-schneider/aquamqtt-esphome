"""Lost bytes, noise and controllers without power must never lead to invalid frames or a standstill."""

import random
from concurrent.futures import ThreadPoolExecutor

import pytest

import frames
from checks import assert_same_mqtt, assert_valid, unanswered_requests
from scenarios import disturb, heat_pump
from simulation import run

ALL = list(frames.PROTOCOLS)
SEEDS = 25


def forwarded(trace, protocol):
    """Payloads which were sent to the other controller, by frame identifier."""
    lengths = frames.PROTOCOLS[protocol][2]
    for burst in trace.sent("hmi"):
        if len(burst.data) > 1:
            yield burst.data[0], burst.data[1 : 1 + lengths[burst.data[0]]]
    for burst in trace.sent("main"):
        yield 194, burst.data[: lengths[194]]


@pytest.mark.parametrize("seed", range(SEEDS))
@pytest.mark.parametrize("protocol", ALL)
def test_disturbed_bus(protocol, seed):
    rng = random.Random(f"disturbed {protocol}{seed}")
    crc16, odyssee, _ = frames.PROTOCOLS[protocol]
    payloads = frames.payloads(protocol, rng)
    scenario = heat_pump(protocol, 100_000, rng, boot_ms=rng.randrange(1000), main_start_us=rng.randrange(1_000_000))
    scenario.events.clear()
    for frame_id, payload in payloads.items():
        scenario.hmi(0, payload) if frame_id == 194 else scenario.main(0, frame_id, payload)
    disturb(scenario, rng, 3_000, 70_000)
    trace = run("port", scenario)
    assert_valid(trace, protocol)
    # Only what was really sent by a controller is forwarded
    for frame_id, payload in forwarded(trace, protocol):
        assert payload == payloads[frame_id]
    # Everything works again at the latest ten seconds after the last disturbance
    assert not unanswered_requests(trace, 85_000)
    late = [c for c in trace.collisions if int(c.split(" ")[1]) > 85_000_000]
    assert not late


@pytest.mark.parametrize("protocol", ALL)
def test_not_worse_than_the_original(protocol):
    """Number of requests of the main controller which stay without an answer."""

    def missing(seed):
        rng = random.Random(f"compare {protocol}{seed}")
        scenario = heat_pump(protocol, 80_000, rng)
        disturb(scenario, rng, 3_000, 70_000)
        return [len(unanswered_requests(run(name, scenario), 3_000)) for name in ("original-fixed", "port")]

    with ThreadPoolExecutor(3) as pool:
        original, port = map(sum, zip(*pool.map(missing, range(12))))
    print(f"unanswered requests: original {original}, port {port}")
    assert port <= original


@pytest.mark.parametrize("protocol", ALL)
@pytest.mark.parametrize("bus", ["hmi", "main"])
def test_missing_controller(protocol, bus):
    """The other half continues with the last known values, as in AquaMQTT."""
    scenario = heat_pump(protocol, 60_000, random.Random(5))
    scenario.at(10_000, f"power {bus} 0").at(40_000, f"power {bus} 1")
    original, port = run("original-fixed", scenario), run("port", scenario)
    assert_valid(port, protocol)
    for name in ("hmi", "main"):
        assert [b.data for b in port.sent(name)] == [b.data for b in original.sent(name)]
    assert not unanswered_requests(port, 45_000)


@pytest.mark.parametrize("protocol", ALL)
def test_start_without_hmi(protocol):
    """Nothing is sent to the main controller until the settings of the HMI are known."""
    scenario = heat_pump(protocol, 30_000, random.Random(6)).at(0, "power hmi 0").at(15_000, "power hmi 1")
    port = run("port", scenario)
    assert min(b.start_ms for b in port.sent("main")) > 15_000
    assert not unanswered_requests(port, 17_000)
    assert_valid(port, protocol)


@pytest.mark.parametrize("protocol", ALL)
def test_broker_offline(protocol):
    """The bus does not depend on the network, all values are sent when the broker is back."""
    rng = random.Random(7)
    scenario = heat_pump(protocol, 60_000, rng)
    online = run("port", scenario)
    scenario.at(0, "broker 0").at(30_000, "broker 1").at(40_000, "broker 0").at(45_000, "broker 1")
    offline = run("port", scenario)
    assert [(b.start_ms, b.data) for b in online.sent("main")] == [(b.start_ms, b.data) for b in offline.sent("main")]
    assert [(b.start_ms, b.data) for b in online.sent("hmi")] == [(b.start_ms, b.data) for b in offline.sent("hmi")]
    assert_same_mqtt(online, offline)
    assert len(offline.values("hmi/operationMode")) == 2
