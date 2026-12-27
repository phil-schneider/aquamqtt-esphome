"""Checks whether a backup of the flash is complete and contains a firmware which can start.

    python tools/check_backup.py aquamqtt-backup.bin
"""

import hashlib
from pathlib import Path
import struct
import sys

MIB = 1024 * 1024
PARTITION_TABLE = 0x8000
APP, OTA_0 = 0x00, 0x10


class BackupError(Exception):
    pass


def image_size(data: bytes, offset: int, limit: int, check_hash: bool = True) -> int:
    """Checks the checksum and the hash of the image at this offset, returns its size."""
    if data[offset] != 0xE9:
        raise BackupError("no image")
    segments, has_hash = data[offset + 1], data[offset + 23]
    position, checksum = offset + 24, 0xEF
    for _ in range(segments):
        (length,) = struct.unpack_from("<I", data, position + 4)
        position += 8
        if position + length > offset + limit:
            raise BackupError("image is longer than its partition")
        for byte in data[position : position + length]:
            checksum ^= byte
        position += length
    # The checksum is the last byte of a block of 16 bytes
    position += 16 - (position - offset) % 16
    if data[position - 1] != checksum:
        raise BackupError("wrong checksum")
    if has_hash:
        if check_hash and hashlib.sha256(data[offset:position]).digest() != data[position : position + 32]:
            raise BackupError("wrong hash")
        position += 32
    return position - offset


def read_partitions(data: bytes) -> list[tuple[int, int, int, int, str]]:
    table, entries = data[PARTITION_TABLE : PARTITION_TABLE + 0xC00], []
    for start in range(0, len(table), 32):
        entry = table[start : start + 32]
        if entry[:2] == b"\xeb\xeb":
            if hashlib.md5(table[:start]).digest() != entry[16:]:
                raise BackupError("partition table is damaged")
            break
        if entry[:2] != b"\xaa\x50":
            break
        _, kind, subtype, offset, size, name, _ = struct.unpack("<2sBBII16sI", entry)
        if offset + size > len(data):
            raise BackupError("the file ends before the last partition")
        entries.append((kind, subtype, offset, size, name.rstrip(b"\0").decode("ascii", "replace")))
    if not entries:
        raise BackupError("no partition table")
    return entries


def check(data: bytes) -> list[str]:
    """Returns a description of the content, raises BackupError if the backup can not be used."""
    if len(data) not in (8 * MIB, 16 * MIB):
        raise BackupError(f"{len(data)} bytes, expected {16 * MIB} (or {8 * MIB} for some DevKits)")
    result = [f"Size: {len(data)} bytes"]
    try:
        # Older tools adapt the header of the bootloader but not its hash, the chip starts it nevertheless
        length = image_size(data, 0, PARTITION_TABLE, check_hash=False)
        result.append(f"Bootloader: {length} bytes, checksum is correct")
    except BackupError as error:
        raise BackupError(f"bootloader: {error}") from error
    found = False
    for kind, subtype, offset, size, name in read_partitions(data):
        if kind != APP or data[offset : offset + size].count(0xFF) == size:
            continue
        try:
            length = image_size(data, offset, size)
        except BackupError as error:
            result.append(f"{name}: {error}")
            continue
        is_aquamqtt = b"aquamqtt" in data[offset : offset + length].lower()
        found |= is_aquamqtt and subtype >= OTA_0
        kind_text = "AquaMQTT" if is_aquamqtt else "other firmware"
        result.append(f"{name}: {kind_text}, {length} bytes, checksum and hash are correct")
    if not found:
        raise BackupError("no complete AquaMQTT firmware found\n" + "\n".join(result))
    return result


def main(path: str) -> None:
    try:
        print("\n".join(check(Path(path).read_bytes())))
    except (BackupError, IndexError, struct.error) as error:
        sys.exit(f"DO NOT CONTINUE, the backup can not be used: {error}")
    print("OK, the backup is complete.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
