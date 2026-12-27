# Installation

Das USB-Kabel wird genau einmal gebraucht. Danach kommen alle Updates über das Netzwerk. Damit das sicher ist, werden sie
**noch auf dem Schreibtisch** ausprobiert, bevor die Platine wieder in die Wärmepumpe kommt.

> Diese Firmware ist in der Simulation und in einem Emulator getestet, aber noch nicht an einer echten Wärmepumpe.
> Der Rückweg zum heutigen Stand steht [unten](#zurück-zum-heutigen-stand), er beginnt mit der Sicherung in Schritt 3.

## 1. Vorher notieren

Solange AquaMQTT noch läuft:

- `aquamqtt/stats/protocolVersion` (LEGACY, NEXT oder ODYSSEE). `config/aquamqtt-nano.yaml` ist auf NEXT eingestellt, sonst
  dort `entities-next.yaml` durch `entities-legacy.yaml` oder `entities-odyssee.yaml` ersetzen.
- [Automationen und Dashboards](#automationen-und-dashboards), die AquaMQTT benutzen
- die Einstellungen am Bedienteil und einige Messwerte, zum späteren Vergleich
- Änderungen, die in der eigenen `Configuration.h` gemacht wurden:

| `Configuration.h` | hier |
|---|---|
| `OPERATION_MODE = LISTENER` | `mode: listener` und die Zeile `controls:` löschen |
| `DEFAULT_SERIAL_CONFIGURATION = SERIAL_8N1` | `stop_bits: 1` |
| `mqttPrefix` | `mqtt_topic_prefix: <prefix>aquamqtt`, siehe unten |
| eigene Topics für die PV-Signale | `on_message`, siehe [README](../README.md) |

Den eigenen MQTT-Prefix und die Betriebsart am Ende von `config/aquamqtt-nano.yaml` eintragen:

```yaml
substitutions:
  mqtt_topic_prefix: haus/aquamqtt

aquamqtt:
  stop_bits: 1
```

## 2. Firmware bauen

1. [ESPHome installieren](https://esphome.io/guides/installing_esphome/), mindestens Version 2026.12.
2. `config/secrets.example.yaml` nach `config/secrets.yaml` kopieren und **alle** Werte ändern. Einen `api_key` erzeugt
   die [ESPHome-Seite](https://esphome.io/components/api/) oder `openssl rand -base64 32`.
3. Bauen, für das ESP32-S3-DevKitC-1 mit `aquamqtt-devkit.yaml`:

   ```bash
   cd config
   esphome compile aquamqtt-nano.yaml
   ```

Am Ende nennt ESPHome den Ordner mit zwei Dateien: `firmware.factory.bin` für das USB-Kabel und `firmware.ota.bin` für
alle späteren Updates.

## 3. Einmalig per USB

Welche Platine ist es? Auf dem Arduino steht „NANO ESP32“, er steckt auf der grünen AquaMQTT-Leiterplatte. Dafür gilt
`aquamqtt-nano.yaml`, für Rev 1.0 und Rev 2.0 der Leiterplatte gleich. Der Steckplatz „PSTRH“ muss offen sein, eine
Steckbrücke gehört dort nur mit `mode: listener` hinein.

**Wärmepumpe stromlos machen**, Platine ausbauen, **alle Verbindungen zur Wärmepumpe abziehen** und erst dann das
USB-Kabel anstecken.

Arduino Nano ESP32 in den Bootloader bringen: `B1` mit `GND` verbinden, `RST` drücken, Verbindung wieder lösen
([Arduino](https://support.arduino.cc/hc/en-us/articles/9810414060188-Reset-the-Arduino-bootloader-on-the-Nano-ESP32)).
Auf dem Nano liegt der `GND`-Kontakt direkt neben `B1`, er ist weiß markiert und nicht beschriftet. Daneben folgt `VIN`:
**dort nicht abrutschen.** Beim DevKit: `BOOT` halten, `RST` drücken, `BOOT` loslassen. Den Anschluss (hier `COM5`) zeigt der Geräte-Manager.

Zuerst den heutigen Inhalt sichern. Die Datei enthält das WLAN-Passwort, also nicht weitergeben:

```powershell
esptool --chip esp32s3 --port COM5 read-flash 0 ALL aquamqtt-sicherung.bin
```

Die Datei muss 16 777 216 Byte (16 MB) groß sein, beim DevKit je nach Modell auch 8 388 608 Byte (8 MB). **Ohne
vollständige Sicherung nicht weitermachen.** Dann das Gerät noch einmal in den Bootloader bringen und schreiben:

```powershell
esptool --chip esp32s3 --port COM5 write-flash 0 firmware.factory.bin
```

Danach `RST` drücken. `esptool` wird mit ESPHome installiert.

## 4. Auf dem Schreibtisch prüfen

Das Gerät bleibt am USB-Kabel, nur als Stromversorgung. Erst wenn alles funktioniert, kommt es zurück:

- [ ] `http://aquamqtt.local` öffnet sich mit Benutzername und Passwort. Sonst die IP-Adresse aus dem Router nehmen.
- [ ] Unter „Firmware“ stehen Version und Zeitpunkt des Builds.
- [ ] **Update über die Webseite:** `firmware.ota.bin` unter „OTA Update“ hochladen. Das Gerät startet neu und die Seite
      ist wieder da.
- [ ] **Update noch einmal.** Der Speicher hat zwei Hälften, so sind beide benutzt.
- [ ] **Update mit ESPHome:** `esphome upload aquamqtt-nano.yaml --device aquamqtt.local`
- [ ] In Home Assistant das alte Gerät „AquaMQTT DHW Heat Pump“ in der Integration MQTT löschen. Erst danach das neue
      hinzufügen, sonst bekommen dessen Entitäten andere IDs (mit `_2` am Ende).
- [ ] Home Assistant schlägt das Gerät unter „Einstellungen → Geräte & Dienste“ vor. Der Schlüssel ist `api_key`.
- [ ] Falls MQTT benutzt wird: `aquamqtt/stats/lwlState` ist `ONLINE`.
- [ ] USB-Kabel ab- und wieder anstecken: Die Webseite kommt von selbst zurück.
- [ ] Am Einbauort ist das WLAN stark genug („WiFi signal“ besser als etwa −75 dBm).

Dass „HMI connected“ und „Main controller connected“ hier aus sind, ist richtig.

## 5. Einbauen

USB-Kabel abziehen, Platine bei stromloser Wärmepumpe wie vorher anschließen, einschalten. Nach etwa einer Minute:

- [ ] Das Bedienteil zeigt keinen Fehler und reagiert.
- [ ] „HMI connected“ und „Main controller connected“ sind an, „Protocol“ passt zu Schritt 1.
- [ ] Die Zähler „checksum errors“ steigen nicht laufend.
- [ ] Messwerte und Einstellungen passen zu Schritt 1.
- [ ] Zieltemperatur in Home Assistant oder auf der Webseite ändern, dann „Reset overrides“.

Bleiben die Zähler für Rahmen auf 0 oder steigen die Fehler ständig, zuerst `stop_bits` prüfen. Das lässt sich schon über
das Netzwerk ändern.

Zeigt die Uhr am Anfang ein bis zwei Stunden Abweichung, verschwindet das, sobald das Gerät einen Zeitserver erreicht hat.

## Automationen und Dashboards

Mit `aquamqtt-nano.yaml` heißt das neue Gerät wie bisher „AquaMQTT DHW Heat Pump“. Damit bleiben unter anderem diese IDs
gleich: Wassertemperatur, Zieltemperatur, Betriebsart (`select`), Heizstab, Lüfter und die PV-Schalter. Anders sind:

| bisher | neu |
|---|---|
| `water_heater.aquamqtt_dhw_heat_pump_<Modell>` | `water_heater.aquamqtt_dhw_heat_pump_water_heater` |
| `climate.aquamqtt_dhw_heat_pump_<Modell>` | entfällt, `water_heater` benutzen |
| `binary_sensor.aquamqtt_dhw_heat_pump_heatpump` | `binary_sensor.aquamqtt_dhw_heat_pump_heat_pump` |
| `binary_sensor.aquamqtt_dhw_heat_pump_solar` | `binary_sensor.aquamqtt_dhw_heat_pump_solar_input` |
| `binary_sensor.aquamqtt_dhw_heat_pump_pv` | `binary_sensor.aquamqtt_dhw_heat_pump_pv_input` |

Die IDs lassen sich in Home Assistant auf die alten umbenennen. **Die Betriebsarten des `water_heater` heißen aber immer
anders**, weil ESPHome nur die von Home Assistant kennt:

| Bedienteil und `select` | `water_heater` |
|---|---|
| AUTO | `heat_pump` |
| MAN ECO ON | `eco` |
| MAN ECO OFF | `performance` |
| BOOST | `high_demand` |
| ABSENCE | Abwesenheitsmodus (`water_heater.set_away_mode`) |

Am einfachsten stellt man Automationen schon vor dem Umbau um. Diese Fassung funktioniert mit beiden Firmwares:

```yaml
- action: select.select_option
  target:
    entity_id: select.aquamqtt_dhw_heat_pump_operation_mode
  data:
    option: ABSENCE
- action: number.set_value
  target:
    entity_id: number.aquamqtt_dhw_heat_pump_target_temperature
  data:
    value: 50
```

Auch Bedingungen auf die Betriebsart gehören auf dieses `select`.

## Spätere Updates

- **Webseite:** `firmware.ota.bin` hochladen.
- **ESPHome:** `esphome run aquamqtt-nano.yaml --device aquamqtt.local`
- **Home Assistant:** Wird die Konfiguration im ESPHome Device Builder verwaltet, geht es von dort aus.

Während des Neustarts reicht das Gerät einige Sekunden lang nichts weiter, das Bedienteil kann kurz einen
Verbindungsfehler zeigen.

Netze gegen ein Aussperren:

- Eine Firmware, die beim Start abstürzt, wird automatisch durch die vorherige ersetzt.
- Startet eine Firmware wiederholt nicht richtig, läuft nur noch das Nötigste für ein Update (ESPHome „Safe Mode“).
- Ist das WLAN nicht erreichbar, öffnet das Gerät das WLAN „AquaMQTT Fallback“ (Passwort `fallback_password`). Unter
  `http://192.168.4.1` lassen sich neue WLAN-Daten eintragen und Updates hochladen.
- Webseite und Updates brauchen weder MQTT noch Home Assistant.

Wird eine Datei ohne gültige Anmeldung hochgeladen, antwortet die Webseite danach unter Umständen einige Minuten nicht. Das
liegt am Webserver von ESPHome. Die Wärmepumpe, Home Assistant und Updates mit ESPHome funktionieren in dieser Zeit weiter.

Direkt nach einem Update das Gerät mindestens eine Minute eingeschaltet lassen. Vorher gilt die neue Firmware noch nicht
als bestätigt, und ein Neustart kann zur alten zurückführen.

## Zurück zum heutigen Stand

Wie in Schritt 3 in den Bootloader und die Sicherung zurückschreiben:

```powershell
esptool --chip esp32s3 --port COM5 write-flash 0 aquamqtt-sicherung.bin
```

Damit ist alles wie vorher, einschließlich des Bootloaders von Arduino.

In Home Assistant das ESPHome-Gerät löschen, bevor die Platine wieder startet. Sie meldet sich dann über MQTT von selbst
mit den bisherigen Entitäten an.
