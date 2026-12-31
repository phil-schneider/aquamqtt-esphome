"""All configurations which are described in the documentation are valid."""

import shutil
import subprocess

import pytest

from build import ROOT, SECRETS

LISTENER = "aquamqtt:\n  mode: listener\n"
CUSTOM = """
substitutions:
  mqtt_topic_prefix: haus/aquamqtt
aquamqtt:
  stop_bits: 1
mqtt:
  on_message:
    - topic: openWB/pv/surplus
      then:
        - lambda: id(heat_pump)->execute("flagPVModeHeatPump", x);
"""


def validate(folder, board="nano", replace=("", ""), append="") -> subprocess.CompletedProcess:
    for name in ("components", "config"):
        ignored = shutil.ignore_patterns(".esphome", "secrets.yaml", "__pycache__")
        shutil.copytree(ROOT / name, folder / name, ignore=ignored)
    config = folder / "config"
    secrets = {**SECRETS, "wifi_ssid": "test", "wifi_password": "test-test"}
    (config / "secrets.yaml").write_text("".join(f'{key}: "{value}"\n' for key, value in secrets.items()))
    text = (config / f"aquamqtt-{board}.yaml").read_text()
    assert replace[0] in text
    (config / "test.yaml").write_text(text.replace(*replace) + append)
    return subprocess.run(["esphome", "config", "test.yaml"], cwd=config, capture_output=True, text=True)


CONTROLS = ("  controls: !include packages/controls.yaml\n", "")


@pytest.mark.parametrize(
    "options",
    [
        {},
        {"board": "devkit"},
        {"replace": ("entities-next", "entities-legacy")},
        {"replace": ("entities-next", "entities-all")},
        {"replace": ("entities-next", "entities-odyssee")},
        {"replace": ("  mqtt: !include packages/mqtt.yaml\n", "")},
        {"replace": ("  rtc: !include packages/rtc.yaml\n", "")},
        {"replace": CONTROLS, "append": LISTENER},
        {"append": CUSTOM},
    ],
    ids=["nano", "devkit", "legacy", "all", "odyssee", "without mqtt", "without rtc", "listener", "custom"],
)
def test_valid(tmp_path, options):
    result = validate(tmp_path, **options)
    assert result.returncode == 0, result.stdout[-2000:]
    # An entity with an ID but without a name is hidden
    assert "internal: true" not in result.stdout


@pytest.mark.parametrize("board", ["nano", "devkit"])
def test_release_without_secrets(tmp_path, board):
    """Nothing in the published firmware comes from the computer which builds it."""
    for name in ("components", "config"):
        ignored = shutil.ignore_patterns(".esphome", "secrets*.yaml", "__pycache__")
        shutil.copytree(ROOT / name, tmp_path / name, ignore=ignored)
    command = ["esphome", "config", f"release-{board}.yaml"]
    result = subprocess.run(command, cwd=tmp_path / "config", capture_output=True, text=True)
    assert result.returncode == 0, result.stdout[-2000:]
    assert "!secret" not in result.stdout
    assert "internal: true" not in result.stdout


def test_listener_with_controls(tmp_path):
    result = validate(tmp_path, append=LISTENER)
    assert result.returncode != 0
    assert "Settings can not be changed in listener mode" in result.stdout + result.stderr


def test_own_api_key_is_required(tmp_path):
    """The one of the example is known to everybody."""
    folder = tmp_path / "example"
    folder.mkdir()
    validate(folder)
    shutil.copy(ROOT / "config" / "secrets.example.yaml", folder / "config" / "secrets.yaml")
    result = subprocess.run(["esphome", "config", "test.yaml"], cwd=folder / "config", capture_output=True, text=True)
    assert result.returncode != 0
