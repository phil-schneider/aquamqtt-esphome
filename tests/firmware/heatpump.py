"""HMI and main controller of a heat pump in real time, connected with the serial ports of the emulator."""

from dataclasses import dataclass, field
import socket
import threading
import time

from frames import PROTOCOLS, with_checksum

SLOT = 0.1
ANSWER_WITHIN = 0.08


@dataclass
class HeatPump:
    protocol: str
    payloads: dict[int, bytes]
    hmi_port: int
    main_port: int
    answers: list[tuple[float, bytes]] = field(default_factory=list)  # settings which the main controller received
    unanswered: list[float] = field(default_factory=list)
    shown: list[tuple[float, int, bytes]] = field(default_factory=list)  # frames which the HMI received
    invalid: list[tuple[float, str, bytes]] = field(default_factory=list)
    requests: int = 0  # received by the HMI

    def __post_init__(self):
        self.crc16, odyssee, self.lengths = PROTOCOLS[self.protocol]
        self.order = [67, 217, 193, 194, 74] if odyssee else [67, 193, 74, 194]
        self._running = True
        self._threads = [
            threading.Thread(target=target, args=(self._connect(port),), daemon=True)
            for target, port in ((self._run_hmi, self.hmi_port), (self._run_main, self.main_port))
        ]
        for thread in self._threads:
            thread.start()

    def stop(self):
        self._running = False
        for thread in self._threads:
            thread.join()

    def clear(self):
        for values in (self.answers, self.unanswered, self.shown, self.invalid):
            values.clear()
        self.requests = 0

    @staticmethod
    def _connect(port: int) -> socket.socket:
        end = time.monotonic() + 10
        while True:  # the emulator needs a moment to open the port
            try:
                connection = socket.create_connection(("127.0.0.1", port), timeout=5)
                break
            except ConnectionRefusedError:
                if time.monotonic() > end:
                    raise
                time.sleep(0.05)
        connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        return connection

    def _receive(self, connection: socket.socket, timeout: float) -> bytes:
        connection.settimeout(max(timeout, 0.001))
        try:
            return connection.recv(1024)
        except TimeoutError:
            return b""

    def _check(self, data: bytes, bus: str) -> bytes | None:
        """data is a frame without identifier."""
        payload = data[: data[0]] if data else b""
        if payload and with_checksum(payload, self.crc16) == data:
            return payload
        self.invalid.append((time.monotonic(), bus, data))
        return None

    def _run_main(self, connection: socket.socket):
        next_slot = time.monotonic()
        slot = 0
        while self._running:
            frame_id = self.order[slot]
            slot = (slot + 1) % len(self.order)
            next_slot += SLOT
            if frame_id != 194:
                connection.sendall(bytes([frame_id]) + with_checksum(self.payloads[frame_id], self.crc16))
                time.sleep(max(next_slot - time.monotonic(), 0))
                continue
            self._receive(connection, 0)
            connection.sendall(bytes([194]))
            end = time.monotonic() + ANSWER_WITHIN
            expected = self.lengths[194] + (2 if self.crc16 else 1)
            data = b""
            while len(data) < expected and time.monotonic() < end:
                data += self._receive(connection, end - time.monotonic())
            if not data:
                self.unanswered.append(time.monotonic())
            elif (payload := self._check(data, "main")) is not None:
                self.answers.append((time.monotonic(), payload))
            time.sleep(max(next_slot - time.monotonic(), 0))
        connection.close()

    def _run_hmi(self, connection: socket.socket):
        data = b""
        while self._running:
            received = self._receive(connection, 0.02)
            data += received
            if received or not data:
                continue
            # A pause ends a transmission
            if data == bytes([194]):
                self.requests += 1
                connection.sendall(with_checksum(self.payloads[194], self.crc16))
            elif (payload := self._check(data[1:], "hmi")) is not None:
                self.shown.append((time.monotonic(), data[0], payload))
            data = b""
        connection.close()
