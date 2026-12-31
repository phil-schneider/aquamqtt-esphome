"""MQTT broker mosquitto and a client which records everything."""

from pathlib import Path
import socket
import subprocess
import time

from paho.mqtt import client as mqtt
from paho.mqtt.enums import CallbackAPIVersion


class Broker:
    def __init__(self, directory: Path, login: tuple[str, str] | None = None):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        config = directory / "mosquitto.conf"
        text = f"listener {self.port} 127.0.0.1\nallow_anonymous {'false' if login else 'true'}\n"
        if login:
            subprocess.run(["mosquitto_passwd", "-b", "-c", directory / "logins", *login], check=True)
            text += f"password_file {directory / 'logins'}\n"
        config.write_text(text)
        self._log = open(directory / "mosquitto.log", "w")
        self.process = subprocess.Popen(["mosquitto", "-c", config], stdout=self._log, stderr=self._log)
        self.messages: list[tuple[str, str, bool]] = []
        self.client = mqtt.Client(CallbackAPIVersion.VERSION2)
        if login:
            self.client.username_pw_set(*login)
        self.client.on_connect = lambda client, *_: client.subscribe("#", qos=1)
        self.client.on_message = lambda _c, _u, m: self.messages.append(
            (m.topic, m.payload.decode("latin-1"), m.retain)
        )
        for _ in range(50):
            try:
                self.client.connect("127.0.0.1", self.port)
                break
            except OSError:
                time.sleep(0.1)
        self.client.loop_start()

    @property
    def values(self) -> dict[str, str]:
        """Last payload of each topic."""
        return {topic: payload for topic, payload, _ in self.messages}

    def command(self, name: str, payload: str):
        self.client.publish(f"aquamqtt/ctrl/{name}", payload, qos=1).wait_for_publish(5)

    def stop(self):
        self.client.loop_stop()
        self.process.terminate()
        self.process.wait()
        self._log.close()
