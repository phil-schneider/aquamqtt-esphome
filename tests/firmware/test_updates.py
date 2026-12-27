"""Updates over the network. After the first installation this is the only way to change the firmware."""

import contextlib
import io
import socket
import threading
import time

from esphome import espota2
import pytest

from build import BUILD, SECRETS
from helpers import Web, firmware, home_assistant, wait_until


def ota(device, name: str, password: str = SECRETS["ota_password"]) -> int:
    code, _ = espota2.run_ota("127.0.0.1", device.ota_port, password, BUILD / f"{name}-ota.bin")
    return code


def works(house, web: Web, version: str):
    wait_until(lambda: web.version() == version, 60, f"version {version} does not run")
    house.pump.clear()
    wait_until(lambda: len(house.pump.answers) > 5, 15, "the bus does not work")


def test_update_with_the_web_page(house):
    """Twice, because the firmware is written to the two halves of the flash in turn."""
    house.start("next")
    web = Web(house.device)
    web.wait()
    assert web.version() == "1.0.0"
    assert web.post("/number/PV mode timeout/set?value=90").ok
    for name, version in (("second", "1.0.1"), ("first", "1.0.0")):
        response = web.upload(firmware(name))
        assert response.ok and "Successful" in response.text, response.text
        works(house, web, version)
        assert web.state("number/PV mode timeout").startswith("90"), "the settings are lost"


def test_update_with_esphome(house):
    house.start("next")
    web = Web(house.device)
    web.wait()
    for name, version in (("second", "1.0.1"), ("first", "1.0.0")):
        assert ota(house.device, name) == 0
        works(house, web, version)


def test_update_without_mqtt_broker(house):
    house.start("next", broker=False)
    house.device.set_broker_port(0)
    web = Web(house.device)
    web.wait()
    assert web.upload(firmware("second")).ok
    works(house, web, "1.0.1")


def test_update_without_heat_pump(house):
    """As on the desk, before the device is installed."""
    house.start("next")
    house.pump.stop()
    house.pump = None
    web = Web(house.device)
    web.wait()
    assert web.upload(firmware("second")).ok
    wait_until(lambda: web.version() == "1.0.1", 60)


async def device_info(client, _entities, _states):
    return await client.device_info()


def upload_without_password(device) -> bytes:
    """ESPHome answers each block of a rejected upload. This client reads all of the answers. If it does not, the web
    server waits up to 5 seconds for each of them."""
    head = b'--x\r\nContent-Disposition: form-data; name="update"; filename="firmware.bin"\r\n\r\n'
    body = head + firmware("second") + b"\r\n--x--\r\n"
    request = "POST /update HTTP/1.1\r\nHost: aquamqtt\r\nContent-Type: multipart/form-data; boundary=x\r\n"
    request += f"Content-Length: {len(body)}\r\n\r\n"
    with socket.create_connection(("127.0.0.1", device.web_port), timeout=5) as connection:
        sender = threading.Thread(target=connection.sendall, args=(request.encode() + body,))
        sender.start()
        answers = b""
        with contextlib.suppress(TimeoutError):
            while received := connection.recv(65536):
                answers += received
        sender.join()
    return answers


def test_password_is_required(house):
    house.start("next")
    web = Web(house.device)
    web.wait()
    house.pump.clear()
    answers = upload_without_password(house.device)
    assert answers.startswith(b"HTTP/1.1 401") and b"200 OK" not in answers
    assert ota(house.device, "second", "wrong") != 0
    home_assistant(house.device, device_info)
    works(house, web, "1.0.0")
    assert not house.device.slot(1).strip(b"\xff"), "something was written"


def test_updates_while_the_web_page_is_blocked(house):
    """A client which does not read the answers blocks the web server for a while, but not the way to replace the
    firmware."""
    house.start("next")
    web = Web(house.device)
    web.wait()
    files = {"update": ("firmware.bin", io.BytesIO(firmware("second")))}
    with contextlib.suppress(OSError):
        assert web.post("/update", files=files, auth=None).status_code == 401
    house.pump.clear()
    home_assistant(house.device, device_info)
    time.sleep(5)
    total = len(house.pump.answers) + len(house.pump.unanswered)
    assert total > 5 and len(house.pump.unanswered) <= 1
    assert ota(house.device, "second") == 0
    works(house, web, "1.0.1")


@pytest.mark.parametrize("kind", ["garbage", "truncated", "damaged", "empty"])
def test_invalid_file(house, kind):
    """The running firmware is kept and the next update works."""
    house.start("next")
    web = Web(house.device)
    web.wait()
    good = firmware("second")
    content = {
        "garbage": b"no firmware" * 20000,
        "truncated": good[: len(good) // 2],
        "damaged": good[: len(good) // 2] + bytes(1000) + good[len(good) // 2 + 1000 :],
        "empty": b"",
    }[kind]
    try:
        assert "Successful" not in web.upload(content).text
    except OSError:
        pass
    time.sleep(3)
    works(house, web, "1.0.0")
    assert web.upload(good).ok
    works(house, web, "1.0.1")


def test_interrupted_update(house):
    """The power fails while the update is written."""
    house.start("next")
    web = Web(house.device)
    web.wait()

    class Interrupted(io.BytesIO):
        def read(self, size=-1):
            if self.tell() > 400000:
                house.device.power_off()
            return super().read(8192 if size < 0 else size)

    house.pump.stop()
    house.pump = None
    content = firmware("second")
    head = b'--x\r\nContent-Disposition: form-data; name="update"; filename="firmware.bin"\r\n\r\n'
    body = Interrupted(head + content + b"\r\n--x--\r\n")
    with pytest.raises(OSError):
        web.get("/")
        web.post("/update", data=body, headers={"Content-Type": "multipart/form-data; boundary=x"})
        house.device.power_off()
        web.get("/")
    house.device.power_on()
    web.wait()
    assert web.version() == "1.0.0"
    assert web.upload(content).ok
    wait_until(lambda: web.version() == "1.0.1", 60)


def test_broken_firmware_is_replaced(house):
    """An update which crashes at the start returns to the previous firmware without any help."""
    house.start("next")
    web = Web(house.device)
    web.wait()
    web.upload(firmware("broken"))
    time.sleep(5)
    works(house, web, "1.0.0")
    assert "abort() was called" in house.device.log, "the broken firmware never ran"

    # The next update is written over the broken one
    start = len(house.device.log)
    assert web.upload(firmware("second")).ok
    house.device.wait_for_log("Rebooting safely", 10, start)
    # The emulator would still run cached code of the broken firmware, a real device clears its cache at each start
    house.power_cycle()
    assert house.device.slot(1).startswith(firmware("second"))
    works(house, web, "1.0.1")
