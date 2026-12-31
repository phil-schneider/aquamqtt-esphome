# AquaMQTT for ESPHome

> **This is not an original work. All ideas and all of the logic come from
> [AquaMQTT](https://github.com/tspopp/AquaMQTT) by [Thomas Popp](https://github.com/tspopp) and its contributors.**
>
> They decoded the protocol of the heat pumps, designed the boards and wrote the firmware on which everything here is
> based. **Thank you!** Without their work this repository would not exist.
>
> This repository is only an AI-driven migration of AquaMQTT to [ESPHome](https://esphome.io): the code was written by
> an AI (Claude Code) and compared with the original in a simulation. If you like it, please give the
> [original repository](https://github.com/tspopp/AquaMQTT) a star. Errors in the migration are ours, please report them
> here and not there.

> [!CAUTION]
> # USE AT YOUR OWN RISK – THIS CAN BRICK YOUR DEVICE
>
> **This firmware has NOT been tested on real hardware yet, neither on a board nor with a heat pump.** So far it only ran
> in a simulation and in an emulator. WiFi, the setup over the WiFi of the device, the first installation over USB and the
> electrical side are completely untested.
>
> It can make your board or your heat pump unusable, and you could be without hot water. There is no warranty of any kind.
> Make a backup of the installed firmware first, and only continue if you can restore it yourself.

## What it does

It monitors and controls domestic hot water heat pumps of Groupe Atlantic (Windhager AquaWin Air3, Atlantic Explorer and
Calypso, Austria Email Explorer, Thermor Aeromax and [others](https://github.com/tspopp/AquaMQTT/blob/main/DEVICES.md)).
As the original, it sits between the display (HMI) and the main controller:

- **Home Assistant** finds all values and settings by itself, including a water heater card.
- **Web page** on the device, protected by a password: values, settings, updates, and information about the device
  (WiFi, IP address, uptime, reason of the last restart, versions). The settings can be saved as a file and loaded again,
  before each update this is done automatically.
- **Updates over the network** with the web page, ESPHome or Home Assistant. A firmware which does not start is replaced
  by the previous one.
- **MQTT** with the topics of AquaMQTT, independent of Home Assistant, can be switched off and on at run time.
- The heat pump does not depend on any of them. Without a network, broker or Home Assistant the bus keeps working.

![Web page of the device](docs/web-page.jpg)

*The web page in the emulator with a simulated heat pump*

## Hardware

The boards, the parts and the wiring are those of AquaMQTT, nothing has to be changed:
[boards](https://github.com/tspopp/AquaMQTT/tree/main/pcb),
[wiring](https://github.com/tspopp/AquaMQTT/blob/main/WIRING.md). Supported are the Arduino Nano ESP32 and the
ESP32-S3-DevKitC-1.

## Installation

There is a detailed [guide in German](docs/installation.de.md). **Save the present content of the flash first**, it is
the way back to AquaMQTT.

### With the published firmware

It contains no passwords and no WiFi settings, they are entered on the device.

1. Download `aquamqtt-nano-factory.bin` or `aquamqtt-devkit-factory.bin` from the releases. Disconnect the board from the
   heat pump, connect it with USB, and start its bootloader.
2. Save, check, erase and write the flash with [esptool](https://docs.espressif.com/projects/esptool/):

   ```bash
   esptool --chip esp32s3 --after no-reset read-flash 0 ALL aquamqtt-backup.bin
   esptool --chip esp32s3 --after no-reset verify-flash 0 aquamqtt-backup.bin
   esptool --chip esp32s3 write-flash --erase-all 0 aquamqtt-nano-factory.bin
   ```

3. The device opens the WiFi `AquaMQTT`, its password is `aquamqtt`. Connect with it, open `http://192.168.4.1` and
   choose your network.
4. Open `http://aquamqtt.local`, user `admin`, password `aquamqtt`. **Change "Device password" at once**, everybody knows
   the first one. It protects the web page, updates and the WiFi of the device. Enter the MQTT broker if you use one,
   then press "Restart".
5. Add the device in Home Assistant, which creates the key for the encrypted connection. Do this soon: until then
   everybody in your network could do it, and the key also permits updates.
6. Try an update with the web page (`…-ota.bin`) while the board is still on the desk.

### With your own configuration

1. `python tools/create_secrets.py <AquaMQTT folder>` creates `config/secrets.yaml` with the WiFi and MQTT settings of
   AquaMQTT and new passwords. Or copy `config/secrets.example.yaml` and change all values.
2. `esphome compile config/aquamqtt-nano.yaml` for the Arduino Nano ESP32 or `config/aquamqtt-devkit.yaml` for the
   ESP32-S3-DevKitC-1.
3. Save the flash as above, check the file with `python tools/check_backup.py` as well, then write
   `firmware.factory.bin`.

## Settings

Target temperature, operation mode and type, heating element, emergency mode, PV modes, installation, fan exhaust, air
duct, PV timeout and MQTT on/off can be changed on the web page and in Home Assistant with both kinds of firmware.

The published firmware also has the settings which are part of `Configuration.h` in AquaMQTT. Their groups say
so if they are active after a restart:

| Web page | `Configuration.h` of AquaMQTT |
|---|---|
| WiFi of the device, opens if the known network is not available | `ssid`, `psk` |
| MQTT broker (`host` or `host:port`), user, password | `brokerAddr`, `brokerPort`, `brokerUser`, `brokerPassword` |
| MQTT topic, the first part of all topics, `aquamqtt` by default | `mqttPrefix` |
| Topics of an energy manager such as openWB for the PV modes and the power | `optionalSubscribeTopic…`, `optionalPublishTopic…` |
| Time zone (Central, Western, Eastern Europe), time server | `timeZoneInfo`, `ntpServer` |
| Set the clock of the heat pump | `OVERRIDE_TIME_AND_DATE_IN_MITM` |
| Serial format | `DEFAULT_SERIAL_CONFIGURATION` |
| Device password for the web page, updates and the WiFi of the device | does not exist |

Not on the web page: the listener mode, because it has to fit the jumpers of the board, the pins, and the highest and
lowest temperature, which protect the heat pump. Discovery and climate card are not needed with the ESPHome integration.

In your own configuration these settings are part of the files:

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
| `tests/firmware` | The complete firmware, also the published one without any settings, in the emulator QEMU with a simulated heat pump, MQTT broker, Home Assistant client and browser requests: updates, damaged updates, rollback, loss of power, passwords |

They run on Linux or WSL and need Python 3.12+, `g++`, `pytest`, `pytest-xdist` and `pyyaml`. The tests of the firmware also need
`esphome`, `mosquitto`, `paho-mqtt`, `requests` and the [QEMU of Espressif](https://github.com/espressif/qemu/releases).
`AQUA_QEMU` is the path of `qemu-system-xtensa`, `AQUA_QEMU_LIBS` a folder with its libraries if they are not installed.

```bash
pytest -n auto tests --ignore tests/firmware
python tests/firmware/build.py
pytest -n 3 tests/firmware
python tests/mutations.py
```

`python tests/firmware/demo.py` shows the web page with a simulated heat pump, without any hardware.

The tests of the firmware run in real time, other programs which use all processors at the same time let them fail.
`tests/mutations.py` checks the tests: it adds one error at a time to the component, the simulation has to find each.

Neither the simulation nor the emulator can check the electrical side: levels, the transmit enable pins and the
timing of the real UART.

## Releases

1. Change the version in `components/aquamqtt/__init__.py` and `config/packages/core.yaml`.
2. Run all tests, also those in the emulator, which are not part of the workflows on GitHub.
3. Push a tag with the same version, for example `v0.0.1`. The workflow `release.yml` runs the simulation, builds the
   firmware for both boards and creates a draft of the release with the files and their checksums.
4. Check the draft and publish it.

## License

Apache License 2.0, as AquaMQTT. The protocol library in `components/aquamqtt/aqua_protocol.*` is part of AquaMQTT by
Thomas Popp and contributors, see `tools/import_protocol.py`.

The published firmware files also contain ESPHome, whose runtime is licensed under the GPLv3. Their complete source is
the tag of the release and the version of ESPHome which it names.
