"""Creates config/secrets.yaml from the configuration of AquaMQTT.

    python tools/create_secrets.py <AquaMQTT folder or header file>

WiFi and MQTT are taken over, all other passwords are created. No value is printed.
"""

import ast
import base64
import json
from pathlib import Path
import re
import secrets
import sys

ROOT = Path(__file__).resolve().parent.parent
HEADERS = ("CustomConfiguration.h", "ExampleConfiguration.h")
# Without characters which look alike, these passwords have to be typed
ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
DEFAULTS = {"ssid": "ExampleSSID", "psk": "ExamplePSK"}


def find_header(path: Path) -> Path:
    if path.is_file():
        return path
    config = next((p for p in (path / "AquaMQTT/include/config", path / "include/config") if p.is_dir()), None)
    if config is None:
        sys.exit(f"No configuration of AquaMQTT in {path}")
    text = (config / "Configuration.h").read_text(encoding="utf-8")
    custom = re.search(r"^\s*#\s*define\s+CUSTOM_CONFIGURATION\b", text, re.M)
    return config / HEADERS[0 if custom else 1]


def read_header(path: Path) -> dict[str, str]:
    text = re.sub(r"^\s*//.*$", "", path.read_text(encoding="utf-8"), flags=re.M)
    strings = re.findall(r'\bchar\s+(\w+)\s*\[\s*\]\s*=\s*\{?\s*("(?:[^"\\\n]|\\.)*")', text)
    return {name: ast.literal_eval(value) for name, value in strings}


def create(old: dict[str, str]) -> dict[str, str]:
    def password() -> str:
        return "".join(secrets.choice(ALPHABET) for _ in range(16))

    return {
        "wifi_ssid": old["ssid"],
        "wifi_password": old["psk"],
        "fallback_password": password(),
        "web_username": "admin",
        "web_password": password(),
        "ota_password": password(),
        "api_key": base64.b64encode(secrets.token_bytes(32)).decode(),
        "mqtt_broker": old["brokerAddr"],
        "mqtt_username": old["brokerUser"],
        "mqtt_password": old["brokerPassword"],
    }


def main(source: str, target: Path = ROOT / "config/secrets.yaml") -> None:
    header = find_header(Path(source))
    old = read_header(header)
    missing = [key for key in ("ssid", "psk", "brokerAddr", "brokerUser", "brokerPassword") if key not in old]
    if missing:
        sys.exit(f"Not found in {header}: {', '.join(missing)}")
    if any(old[key] == value for key, value in DEFAULTS.items()):
        sys.exit(f"{header} contains the example values, not your network")
    lines = [f"{key}: {json.dumps(value, ensure_ascii=False)}\n" for key, value in create(old).items()]
    try:
        with target.open("x", encoding="utf-8", newline="\n") as file:
            file.writelines(lines)
    except FileExistsError:
        sys.exit(f"{target} exists already and was not changed")
    print(f"Created {target}")
    print("WiFi and MQTT were taken over, the other passwords are new. Keep a copy of this file.")
    if old.get("mqttPrefix"):
        print("AquaMQTT uses an MQTT prefix, set mqtt_topic_prefix as described in the installation guide.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
