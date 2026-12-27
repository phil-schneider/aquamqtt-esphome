"""Runs the firmware in the emulator QEMU."""

import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time

from build import BUILD

RELAY = Path(__file__).with_name("relay.py")

FLASH_SIZE = 8 * 1024 * 1024


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Device:
    def __init__(self, firmware: str, directory: Path):
        self.broker_file = directory / "broker"  # contains the port
        self.set_broker_port(free_port())
        self.network = True
        self.flash = directory / "flash.bin"
        self.log_file = directory / "console.log"
        self.log_file.write_bytes(b"")
        shutil.copy(BUILD / f"{firmware}-factory.bin", self.flash)
        os.truncate(self.flash, FLASH_SIZE)
        with open(self.flash, "r+b") as flash:  # erased flash
            size = (BUILD / f"{firmware}-factory.bin").stat().st_size
            flash.seek(size)
            flash.write(b"\xff" * (FLASH_SIZE - size))
        self.hmi_port, self.main_port, self.web_port, self.api_port, self.ota_port = (free_port() for _ in range(5))
        self.process: subprocess.Popen | None = None

    def power_on(self):
        forwards = ",".join(
            f"hostfwd=tcp:127.0.0.1:{host}-:{guest}"
            for host, guest in ((self.web_port, 80), (self.api_port, 6053), (self.ota_port, 3232))
        )
        network = f"user,model=open_eth,{forwards}"
        network += f",guestfwd=tcp:10.0.2.100:1883-cmd:{sys.executable} {RELAY} {self.broker_file}"
        if not self.network:
            network = "hubport,hubid=0,model=open_eth"  # a cable without anything at the other end
        environment = dict(os.environ)
        if libraries := os.environ.get("AQUA_QEMU_LIBS"):  # if they are not installed in the system
            environment["LD_LIBRARY_PATH"] = libraries
        with open(self.log_file, "ab") as log:
            self.process = subprocess.Popen(
                [
                    os.environ.get("AQUA_QEMU", "qemu-system-xtensa"),
                    *("-nographic", "-monitor", "none", "-machine", "esp32s3"),
                    *("-drive", f"file={self.flash},if=mtd,format=raw"),
                    *("-nic", network),
                    *("-chardev", f"file,id=console,path={self.log_file},append=on", "-serial", "chardev:console"),
                    # nodelay: otherwise TCP holds back all but the first byte of a frame for 40 ms
                    *("-serial", f"tcp:127.0.0.1:{self.hmi_port},server=on,wait=off,nodelay=on"),
                    *("-serial", f"tcp:127.0.0.1:{self.main_port},server=on,wait=off,nodelay=on"),
                ],
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
            )

    def set_broker_port(self, port: int):
        self.broker_file.write_text(str(port))

    def power_off(self):
        if self.process is not None:
            self.process.kill()
            self.process.wait()
            self.process = None

    def slot(self, index: int) -> bytes:
        """One of the two halves of the flash for the firmware, see the partition table in the log."""
        start = (0x10000, 0x3D0000)[index]
        return self.flash.read_bytes()[start : start + 0x3C0000]

    @property
    def log(self) -> str:
        return self.log_file.read_text(errors="replace")

    def wait_for_log(self, text: str, timeout: float = 30, start: int = 0) -> None:
        end = time.monotonic() + timeout
        while text not in self.log[start:]:
            assert time.monotonic() < end, f"'{text}' missing in the log:\n{self.log[-3000:]}"
            time.sleep(0.1)
