import asyncio
from collections.abc import Callable
import contextlib
import io
import re
import time

from aioesphomeapi import APIClient
import requests
from requests.auth import HTTPDigestAuth

from build import API_KEY, BUILD, SECRETS
from device import Device


def wait_until(condition: Callable, timeout: float = 30, message: str = ""):
    end = time.monotonic() + timeout
    while True:
        result = None
        with contextlib.suppress(requests.RequestException):
            result = condition()
        if result:
            return result
        assert time.monotonic() < end, message or "timeout"
        time.sleep(0.1)


class Web:
    def __init__(self, device: Device, password: str = SECRETS["web_password"]):
        self.url = f"http://127.0.0.1:{device.web_port}"
        self.password = password

    @property
    def auth(self) -> HTTPDigestAuth:
        return HTTPDigestAuth(SECRETS["web_username"], self.password)

    def get(self, path: str, **options) -> requests.Response:
        return requests.get(self.url + path, **{"auth": self.auth, "timeout": 10, **options})

    def post(self, path: str, **options) -> requests.Response:
        return requests.post(self.url + path, **{"auth": self.auth, "timeout": 60, **options})

    def state(self, entity: str) -> str:
        """entity is for example sensor/Water temperature"""
        response = self.get("/" + entity)
        response.raise_for_status()
        return response.json()["state"]

    def version(self) -> str:
        return re.match(r"[\d.]+", self.state("text_sensor/Firmware version"))[0]

    def wait(self, timeout: float = 40):
        wait_until(lambda: self.get("/").ok, timeout, "the web page is not reachable")

    def upload(self, content: bytes, **options) -> requests.Response:
        # A digest request with a body is sent twice, the browser already knows the challenge when it uploads.
        # A session does the same.
        with requests.Session() as session:
            session.auth = self.auth
            session.get(self.url + "/", timeout=10)
            return session.post(
                self.url + "/update", files={"update": ("firmware.bin", io.BytesIO(content))}, timeout=100, **options
            )


def firmware(name: str) -> bytes:
    return (BUILD / f"{name}-ota.bin").read_bytes()


def home_assistant(device: Device, action: Callable, key: str | None = API_KEY):
    """Connects as Home Assistant does and awaits action(client, entities by name, states by name)."""

    async def run():
        client = APIClient("127.0.0.1", device.api_port, None, noise_psk=key)
        await client.connect(login=True)
        try:
            entities, _ = await client.list_entities_services()
            by_key = {(type(e).__name__.removesuffix("Info"), e.key): e.name for e in entities}
            states = {}

            def on_state(state):
                kind = type(state).__name__.removesuffix("State")
                states[kind, by_key.get((kind, state.key))] = state

            client.subscribe_states(on_state)
            return await action(client, {(type(e).__name__.removesuffix("Info"), e.name): e for e in entities}, states)
        finally:
            await client.disconnect()

    return asyncio.run(run())


async def eventually(condition: Callable, timeout: float = 15, message: str = ""):
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, message or "timeout"
        await asyncio.sleep(0.1)
