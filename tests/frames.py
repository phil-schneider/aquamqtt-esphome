"""Frames of the heat pump protocols. Checksums are calculated independently of the firmware."""

import random

PROTOCOLS = {
    # name: (crc16, odyssee order, payload length by frame identifier)
    "legacy-crc": (True, False, {194: 35, 193: 37, 67: 31, 74: 35}),
    "legacy-xor": (False, False, {194: 35, 193: 37, 67: 31, 74: 35}),
    "next": (False, False, {194: 34, 193: 35, 67: 45, 74: 65}),
    "odyssee": (False, True, {194: 29, 193: 29, 67: 25, 74: 68, 217: 31}),
}

# Recorded from real devices (test data and NextSimulator of AquaMQTT), without identifier and checksum
NEXT_HMI = bytes.fromhex("22321200000010" "00062C01D0020000" "003A211E0C0C0000" "00004E4500000604" "22013E")
NEXT_MAIN = bytes.fromhex("232E002300180018001500000000000000000000000082000000004545" "28CB000E0111")
NEXT_ENERGY = bytes.fromhex("2D0000071D000000000000000000071D0000EEB23900000000000000000B4C105AFB27FB250B1B000000000000")
ODYSSEE_HMI = bytes.fromhex("1d36020021000000000000000000000000213226110000000041420000")
LEGACY_HMI = bytes(
    [35, 18, 2, 66, 252, 0, 240, 17, 240, 6, 16, 56, 0, 0, 255, 255, 0, 33, 147, 46, 11, 11, 0, 0, 255, 0, 9, 66, 0]
    + [0, 255, 255, 255, 255, 255]
)


def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for value in data:
        crc ^= value << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021 if crc & 0x8000 else crc << 1) & 0xFFFF
    return crc


def xor(data: bytes) -> int:
    result = 0
    for value in data:
        result ^= value
    return result


def with_checksum(payload: bytes, use_crc16: bool) -> bytes:
    return payload + (crc16(payload).to_bytes(2, "big") if use_crc16 else bytes([xor(payload)]))


def contains_request(payload: bytes) -> bool:
    """AquaMQTT may confuse the value 194 inside of a frame with a request, see test_differences.py"""
    return 194 in payload or 194 in crc16(payload).to_bytes(2, "big") or xor(payload) == 194


def random_payload(rng: random.Random, length: int) -> bytes:
    """The first byte is the length, everything else is random."""
    while True:
        payload = bytes([length]) + rng.randbytes(length - 1)
        if not contains_request(payload):
            return payload


def payloads(protocol: str, rng: random.Random) -> dict[int, bytes]:
    lengths = PROTOCOLS[protocol][2]
    result = {frame_id: random_payload(rng, length) for frame_id, length in lengths.items()}
    return result
