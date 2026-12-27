# AquaMQTT for ESPHome

Monitors and controls domestic hot water heat pumps of Groupe Atlantic (Windhager AquaWin Air3, Atlantic Explorer and
Calypso, Austria Email Explorer, Thermor Aeromax and others) with the boards of
[AquaMQTT](https://github.com/tspopp/AquaMQTT). It sits between the display (HMI) and the main controller, as the
original firmware does, but is an [ESPHome](https://esphome.io) component:

- **Home Assistant** finds all values and settings by itself, including a water heater card.
- **Web page** on the device, protected by a password: values, settings, version with build information and updates.
- **Updates over the network** with the web page, ESPHome or Home Assistant. A firmware which does not start is replaced
  by the previous one.
- **MQTT** with the topics of AquaMQTT, independent of Home Assistant, can be switched off and on at run time.
- The heat pump does not depend on any of them. Without a network, broker or Home Assistant the bus keeps working.

**Status: tested in simulation and in an emulator, not yet with a real heat pump.** Use it at your own risk.

## Installation

[Installationsanleitung (German)](docs/installation.de.md), in short:

1. `python tools/create_secrets.py <AquaMQTT folder>` creates `config/secrets.yaml` with the WiFi and MQTT settings of
   AquaMQTT and new passwords. Or copy `config/secrets.example.yaml` and change all values.
2. `esphome compile config/aquamqtt-nano.yaml` for the Arduino Nano ESP32 or `config/aquamqtt-devkit.yaml` for the
   ESP32-S3-DevKitC-1.
3. Save the present content of the flash, check it with `python tools/check_backup.py`, then erase the flash and write
   `firmware.factory.bin` to address 0 with `esptool`.
4. Try an update over the network while the board is still on the desk.

The pins are the same as in AquaMQTT, the board needs no changes.

## Settings

```yaml
aquamqtt:
  mode: mitm        # listener: only reads, for boards whose jumpers connect both controllers directly. Also remove
                    # the package "controls", because nothing can be changed in this mode
  stop_bits: 2      # 1 for the few models which need SERIAL_8N1 in AquaMQTT
```

`config/aquamqtt-nano.yaml` is set to the protocol NEXT, `config/aquamqtt-devkit.yaml` shows the values of all protocols
(`entities-all.yaml`). The text sensor "Protocol" shows which one your heat pump uses, then use `entities-legacy.yaml`,
`entities-next.yaml` or `entities-odyssee.yaml` from `config/packages`.

Topics of other systems, for example a PV surplus signal, are connected with ESPHome's own
[`on_message`](https://esphome.io/components/mqtt/#on-message-trigger):

```yaml
mqtt:
  on_message:
    - topic: openWB/pv/surplus
      then:
        - lambda: id(heat_pump)->execute("flagPVModeHeatPump", x);
```

## MQTT

Topics and values are those of [AquaMQTT](https://github.com/tspopp/AquaMQTT/blob/main/MQTT.md). The discovery messages
for Home Assistant are not sent, because Home Assistant uses the ESPHome integration.

[Differences to AquaMQTT](docs/differences.md)

## Tests

| Part | What it does |
|---|---|
| `tests/test_compare.py` | Runs the unmodified AquaMQTT 1.8.2 and this component with the same simulated heat pump. Both have to send the same bytes at the same time and the same MQTT values. |
| `tests/test_disturbances.py` | Damaged and lost bytes, missing controllers, missing broker |
| `tests/test_differences.py` | Shows each intended difference on both sides |
| `tests/test_tools.py` | The helpers for the first installation, with damaged backups |
| `tests/firmware` | The complete firmware in the emulator QEMU with a simulated heat pump, MQTT broker, Home Assistant client and browser requests: updates, damaged updates, rollback, loss of power, passwords |

They run on Linux or WSL and need Python 3.12+, `g++`, `pytest`, `pytest-xdist` and `pyyaml`. The tests of the firmware also need
`esphome`, `mosquitto`, `paho-mqtt`, `requests` and the [QEMU of Espressif](https://github.com/espressif/qemu/releases).
`AQUA_QEMU` is the path of `qemu-system-xtensa`, `AQUA_QEMU_LIBS` a folder with its libraries if they are not installed.

```bash
pytest -n auto tests --ignore tests/firmware
python tests/firmware/build.py
pytest -n 3 tests/firmware
python tests/mutations.py
```

The tests of the firmware run in real time, other programs which use all processors at the same time let them fail.
`tests/mutations.py` checks the tests: it adds one error at a time to the component, the simulation has to find each.

Neither the simulation nor the emulator can check the electrical side: levels, the transmit enable pins and the
timing of the real UART.

## License

Apache License 2.0. The protocol library in `components/aquamqtt/aqua_protocol.*` is part of AquaMQTT by Thomas Popp and
contributors, see `tools/import_protocol.py`.
