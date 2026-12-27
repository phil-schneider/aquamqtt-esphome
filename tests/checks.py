"""Comparison of two traces and rules which always have to be fulfilled."""

import frames
from simulation import Burst, Scenario, Trace

FILTERED = {
    f"aquamqtt/main/{name}"
    for name in (
        "waterTemp supplyAirTemp evaporatorAirTempLower evaporatorAirTemp compressorOutletTemp waterTempLower "
        "waterTempUpper"
    ).split()
}


def assert_same_bus(expected: Trace, actual: Trace, scenario: Scenario | None = None):
    """Same bytes, on the same bus, in the same order and at the same time.

    Commands are executed with a delay of up to 60 ms, a frame which is sent in between may have the old content.
    """
    commands = [time for time, text in scenario.events if text.startswith("command")] if scenario else []
    for bus in ("hmi", "main"):
        left, right = expected.sent(bus), actual.sent(bus)
        for index, (a, b) in enumerate(zip(left, right)):
            place = f"{bus} bus, transmission {index}"
            assert a.start_ms == b.start_ms, f"{place}: {a.start_ms} ms != {b.start_ms} ms"
            if a.data[0] == b.data[0] and len(a.data) == len(b.data) and any(0 <= a.start_ms - c <= 60 for c in commands):
                continue
            assert a.data == b.data, f"{place}: {a.start_ms} ms {a.data.hex()} != {b.start_ms} ms {b.data.hex()}"
        assert len(left) == len(right), f"{bus} bus"
        assert left, f"nothing sent on {bus} bus"


def _by_topic(trace: Trace, ignored: set[str]) -> dict[str, list[tuple[str, bool]]]:
    result: dict[str, list] = {}
    for message in trace.mqtt:
        # the last will and the discovery are done by ESPHome
        if message.topic.startswith("homeassistant/") or message.topic == "aquamqtt/stats/lwlState":
            continue
        if message.topic not in ignored:
            result.setdefault(message.topic, []).append((message.payload, message.retained))
    return result


def _without_repetition(values: list) -> list:
    return [v for i, v in enumerate(values) if i == 0 or values[i - 1] != v]


def assert_same_mqtt(expected: Trace, actual: Trace, ignored: set[str] = frozenset(), filters: bool = True):
    """Same topics with the same sequence of values. Repeated values may be sent more or less often."""
    left, right = _by_topic(expected, set(ignored)), _by_topic(actual, set(ignored))
    assert left.keys() == right.keys()
    for topic, values in left.items():
        if topic in FILTERED:
            if filters:  # the intermediate values depend on the time of the calculation
                a, b = float(values[-1][0]), float(right[topic][-1][0])
                assert abs(a - b) <= 0.1001, topic
            continue
        if topic.startswith("aquamqtt/stats/"):  # sent every five seconds, not when they change
            assert values[-1] == right[topic][-1], topic
            continue
        assert _without_repetition(values) == _without_repetition(right[topic]), topic


def assert_valid(trace: Trace, protocol: str, listener: bool = False):
    """Rules which have to be fulfilled in every situation, also with disturbances."""
    if listener:
        assert not trace.sent("hmi") and not trace.sent("main")
        return
    lengths = frames.PROTOCOLS[protocol][2]
    requests = 0
    for bus in ("hmi", "main"):
        for burst in trace.sent(bus):
            if bus == "hmi" and burst.data == bytes([194]):
                requests += 1
                continue
            frame_id = burst.data[0] if bus == "hmi" else 194
            body = burst.data[1:] if bus == "hmi" else burst.data
            assert frame_id in lengths and (bus == "main" or frame_id != 194), burst
            length = lengths[frame_id]
            payload, checksum = body[:length], body[length:]
            assert len(payload) == length and payload[0] == length, burst
            assert checksum in (bytes([frames.xor(payload)]), frames.crc16(payload).to_bytes(2, "big")), burst
    assert requests, "the HMI was never asked"
    # The HMI expects something every 100 ms, otherwise it reports a communication error
    asked = [b.start_ms for b in trace.sent("hmi") if b.data == bytes([194])]
    assert max(b - a for a, b in zip(asked, asked[1:])) < 560


def main_requests(trace: Trace) -> list[Burst]:
    return [b for b in trace.bus["main"] if b.sender == "main" and b.data == bytes([194])]


def unanswered_requests(trace: Trace, start_ms: float, within_ms: float = 12) -> list[float]:
    """Requests of the main controller without an answer."""
    answers = [b.start_ms for b in trace.sent("main")]
    return [
        r.end_ms
        for r in main_requests(trace)
        if start_ms <= r.end_ms <= trace.bus["main"][-1].end_ms - 100
        and not any(r.end_ms <= a <= r.end_ms + within_ms for a in answers)
    ]
