"""Builds the firmware for the emulator with ESPHome.

"first" is the first installation, "second" an update of it and "broken" an update which crashes at the start, it has to
be replaced by the previous firmware. "release" is the published firmware without any passwords.
"""

import base64
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
BUILD = Path(os.environ.get("AQUA_BUILD_DIR", ROOT / "tests" / "build")) / "firmware"

API_KEY = base64.b64encode(bytes(range(1, 33))).decode()
SECRETS = {
    "fallback_password": "fallback-test",
    "web_username": "admin",
    "web_password": "web-test",
    "ota_password": "ota-test",
    "api_key": API_KEY,
    "mqtt_broker": "10.0.2.100",  # see relay.py
    "mqtt_username": "",
    "mqtt_password": "",
}
VERSIONS = {"first": "0.0.1", "second": "0.0.2", "broken": "0.0.3", "release": "0.0.1"}
OWN = """
  base: !include packages/base.yaml
  mqtt: !include packages/mqtt.yaml
"""
RELEASE = """
  release: !include packages/release.yaml
"""
CRASH = """
    - priority: 900
      then:
        - lambda: abort();
"""


def build(name: str) -> None:
    config = BUILD / "config"
    for source in ("components", "config"):
        shutil.copytree(
            ROOT / source,
            BUILD / source,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("__pycache__", ".esphome", "secrets.yaml"),
        )
    component = BUILD / "components" / "aquamqtt" / "__init__.py"
    text, count = re.subn(r'VERSION = ".*"', f'VERSION = "{VERSIONS[name]}"', component.read_text(), count=1)
    assert count == 1
    component.write_text(text)
    secrets = config / "secrets.yaml"
    secrets.write_text("".join(f'{key}: "{value}"\n' for key, value in SECRETS.items()))
    text = (ROOT / "tests" / "firmware" / "qemu.yaml").read_text()
    if name == "broken":
        assert text.count("\n  on_boot:") == 1
        text = text.replace("\n  on_boot:", "\n  on_boot:" + CRASH.rstrip())
    if name == "release":
        assert text.count(OWN) == 1
        text = text.replace(OWN, RELEASE)
        secrets.unlink()
    (config / "qemu.yaml").write_text(text)
    subprocess.run(["esphome", "compile", "qemu.yaml"], cwd=config, check=True)
    output = next((config / ".esphome" / "build").rglob("firmware.factory.bin")).parent
    for file in ("firmware.factory.bin", "firmware.ota.bin"):
        shutil.copy(output / file, BUILD / f"{name}-{file.split('.')[1]}.bin")


if __name__ == "__main__":
    for firmware in sys.argv[1:] or VERSIONS:
        build(firmware)
