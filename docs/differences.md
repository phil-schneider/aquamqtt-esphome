# Differences to AquaMQTT 1.8.2

All of the logic comes from [AquaMQTT](https://github.com/tspopp/AquaMQTT). A few of its errors are corrected here, the
most important ones are reported there with a fix: [#135](https://github.com/tspopp/AquaMQTT/issues/135),
[#137](https://github.com/tspopp/AquaMQTT/issues/137) and [#139](https://github.com/tspopp/AquaMQTT/issues/139).

Everything else has to be the same, which is checked by `tests/test_compare.py`. Most of the differences below are shown
by a test in `tests/test_differences.py`.

## Bus

| | AquaMQTT | Here |
|---|---|---|
| Checksum type | Fixed after the first match, in rare cases the wrong one until the next restart | Corrected if it does not fit |
| Protocol | A disturbance can fix the wrong protocol until the next restart | Corrected if it does not fit |
| Value 194 inside of an error frame | Treated as a request, the answer damages the frame | Ignored |
| Answers after lost bytes | The next request may stay without an answer | Answered |
| First error request without a known error | May send an empty frame | Nothing is sent |

If a controller stops sending, the last values are still forwarded to the other one, as in AquaMQTT. The entities
"HMI connected" and "Main controller connected" show it.

## Control

| | AquaMQTT | Here |
|---|---|---|
| "PV heating element" while the heating element is disabled at the HMI | Emergency mode is not activated | Activated |
| Disable emergency mode and heating element | The second is ignored if the HMI has emergency mode enabled | Both are done |
| Invalid values such as `abc` | Remove the override or are applied incorrectly | Ignored |
| `ctrl/reset` | Keeps the PV modes | Ends them as well |
| PV modes | Stay active if the sender disappears | Optional timeout, off by default ("PV mode timeout" = 0) |

Overrides are lost with a restart, as in AquaMQTT.

## Values

| | AquaMQTT | Here |
|---|---|---|
| Temperatures after the start and after changes | Approach the real value over minutes or hours | Follow within seconds |
| `energy/powerTotal` with the protocol NEXT | Always 0 | The power |
| After a reconnect with the broker | Missing until they change, at most 30 minutes | All sent again |
| Discovery for Home Assistant with MQTT | Yes | No, Home Assistant uses the ESPHome integration |
| Extra topics for PV flags and power (`Configuration.h`) | Yes, no power with the protocol NEXT | On the web page of the published firmware, otherwise `on_message` of ESPHome, see README |

## Operation

- Updates need a password.
- The clock module (RTC) stores UTC. After the change from AquaMQTT the time may be wrong by one or two hours until the
  device has reached a time server for the first time.
- During the start (a few seconds, also after each update) nothing is forwarded, as in AquaMQTT.
