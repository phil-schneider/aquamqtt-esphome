"""The helpers for the first installation."""

import hashlib
from pathlib import Path
import re
import struct
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import check_backup  # noqa: E402
import create_secrets  # noqa: E402

SIZE = 16 * check_backup.MIB
OTA = {"app0": 0x10000, "app1": 0x310000}


def image(content: bytes) -> bytes:
    content += bytes(-len(content) % 4)
    data = struct.pack("<BBBBI15xB", 0xE9, 1, 2, 0x4F, 0x40000000, 1)
    data += struct.pack("<II", 0x3C000000, len(content)) + content
    checksum = 0xEF
    for byte in content:
        checksum ^= byte
    data += bytes(15 - len(data) % 16) + bytes([checksum])
    return data + hashlib.sha256(data).digest()


def backup(**apps: bytes) -> bytearray:
    data = bytearray(b"\xff") * SIZE
    table = b"".join(
        struct.pack("<2sBBII16sI", b"\xaa\x50", 0, 0x10 + index, offset, 0x300000, name.encode(), 0)
        for index, (name, offset) in enumerate(OTA.items())
    )
    # The last partition of the Arduino Nano ESP32 ends with the flash
    table += struct.pack("<2sBBII16sI", b"\xaa\x50", 1, 3, 0xFF0000, 0x10000, b"coredump", 0)
    table += b"\xeb\xeb" + b"\xff" * 14 + hashlib.md5(table).digest()
    for offset, content in ((0, image(b"boot")), (check_backup.PARTITION_TABLE, table)):
        data[offset : offset + len(content)] = content
    for name, content in apps.items():
        data[OTA[name] : OTA[name] + len(content)] = content
    return data


FIRMWARE = image(b"xx aquamqtt/stats xx" * 50)


@pytest.mark.parametrize("name", OTA)
def test_backup(name):
    assert any(name in line and "AquaMQTT" in line for line in check_backup.check(bytes(backup(**{name: FIRMWARE}))))


def test_backup_with_an_unfinished_second_firmware():
    assert check_backup.check(bytes(backup(app0=FIRMWARE, app1=FIRMWARE[:500])))


def test_backup_with_an_adapted_bootloader():
    data = backup(app0=FIRMWARE)
    data[2] ^= 1
    assert check_backup.check(bytes(data))


def damage(position):
    def change(data):
        data[position] ^= 1
        return data

    return change


@pytest.mark.parametrize(
    "change",
    [
        lambda data: data[:-1],
        lambda data: data[: SIZE // 4],
        lambda data: data[: SIZE // 2],
        lambda data: b"",
        lambda data: bytes(SIZE),
        lambda data: b"\xff" * SIZE,
        damage(0),
        damage(33),
        damage(check_backup.PARTITION_TABLE + 5),
        damage(OTA["app0"] + 100),
        damage(OTA["app0"] + len(FIRMWARE) - 1),
    ],
    ids=(
        "one byte,quarter,half,empty,zeros,erased,no bootloader,bootloader,partitions,firmware,hash".split(",")
    ),
)
def test_damaged_backup(tmp_path, change):
    file = tmp_path / "backup.bin"
    file.write_bytes(change(backup(app0=FIRMWARE)))
    with pytest.raises(SystemExit, match="DO NOT CONTINUE"):
        check_backup.main(str(file))


def test_backup_of_another_firmware():
    with pytest.raises(check_backup.BackupError, match="no complete AquaMQTT"):
        check_backup.check(bytes(backup(app0=image(b"something else"))))


HEADER = r"""
constexpr char     ssid[]           = "Zuhause \"5 GHz\" ä";
// constexpr char  psk[]            = "old";
constexpr char     psk[]            = "a\\b: #c'%";
constexpr char     brokerAddr[]     = "192.0.2.1";
constexpr uint16_t brokerPort       = 1883;
constexpr char brokerUser[]        = "";
constexpr char brokerPassword[]    = "";
constexpr char mqttPrefix[]        = "PREFIX";
constexpr char optionalPublishTopicHeatPumpCurrentPower[] = { /*"openWB"*/ };
"""


def project(folder, header=HEADER, custom=False):
    config = folder / "AquaMQTT/include/config"
    config.mkdir(parents=True)
    (config / "Configuration.h").write_text(("" if custom else "//") + "#define CUSTOM_CONFIGURATION\n")
    name = "CustomConfiguration.h" if custom else "ExampleConfiguration.h"
    (config / name).write_text(header, encoding="utf-8")
    return str(folder)


@pytest.mark.parametrize("custom", [False, True])
def test_secrets(tmp_path, capsys, custom):
    target = tmp_path / "secrets.yaml"
    create_secrets.main(project(tmp_path, custom=custom), target)
    values = yaml.safe_load(target.read_text(encoding="utf-8"))
    example = yaml.safe_load((ROOT / "config/secrets.example.yaml").read_text(encoding="utf-8"))
    assert list(values) == list(example)
    assert values["wifi_ssid"] == 'Zuhause "5 GHz" ä'
    assert values["wifi_password"] == "a\\b: #c'%"
    assert values["mqtt_broker"] == "192.0.2.1"
    created = [values[key] for key in ("fallback_password", "web_password", "ota_password", "api_key")]
    assert len(set(created)) == 4 and all(len(value) >= 16 for value in created)
    assert not set(created) & set(example.values())
    output = capsys.readouterr().out
    assert "mqtt_topic_prefix" in output
    assert not any(value in output for value in [*created, values["wifi_password"], values["wifi_ssid"]])


def test_secrets_are_not_overwritten(tmp_path):
    target = tmp_path / "secrets.yaml"
    target.write_text("mine")
    with pytest.raises(SystemExit, match="exists already"):
        create_secrets.main(project(tmp_path), target)
    assert target.read_text() == "mine"


@pytest.mark.parametrize("header", [HEADER.replace("brokerAddr", "other"), HEADER.replace("a\\\\b: #c'%", "ExamplePSK")])
def test_secrets_from_an_unusable_header(tmp_path, header):
    target = tmp_path / "secrets.yaml"
    with pytest.raises(SystemExit):
        create_secrets.main(project(tmp_path, header), target)
    assert not target.exists()


@pytest.mark.parametrize("name", ["tests", "release"])
def test_workflow_is_valid_yaml(name):
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / f"{name}.yml").read_text(encoding="utf-8"))
    assert all("steps" in job or "uses" in job for job in workflow["jobs"].values())


def test_version_is_the_same_everywhere():
    """The workflow for releases compares both with the tag."""
    version = re.search(r'^VERSION = "(.+)"$', (ROOT / "components/aquamqtt/__init__.py").read_text(), re.M)[1]
    assert re.search(rf"^    version: {re.escape(version)}$", (ROOT / "config/packages/core.yaml").read_text(), re.M)
