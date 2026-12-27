"""Builds and runs the simulated firmwares.

Three programs share the same simulated heat pump (tests/sim/world.cpp):
  original        AquaMQTT as in tests/reference
  original-fixed  the same with the corrections of tests/patches (proposed upstream)
  port            the core of the ESPHome component
"""

import fcntl
import hashlib
import io
import os
import re
import shutil
import subprocess
import threading
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

TESTS = Path(__file__).parent
ROOT = TESTS.parent
COMPONENT = Path(os.environ.get("AQUA_COMPONENT", ROOT / "components" / "aquamqtt"))  # changed by mutations.py
# The part of the component which does not depend on ESPHome
CORE = ("protocol", "frame_buffer", "state", "links", "control", "publisher")
# Outside of the repository on request, a build on a Windows drive is slow in WSL
BUILD = Path(os.environ.get("AQUA_BUILD_DIR", TESTS / "build"))
DEPS = BUILD / "deps"
CXX = os.environ.get("CXX", "g++")

# Libraries of the original firmware, only downloaded for the tests. RingBuffer is GPL-2.0 and must not be copied to
# this repository.
LIBRARIES = {
    "RingBuffer": "https://github.com/Locoduino/RingBuffer/archive/refs/tags/1.0.5.zip",
    "FastCRC": "https://github.com/FrankBoesing/FastCRC/archive/refs/tags/1.42.zip",
    "SimpleKalmanFilter": "https://github.com/denyssene/SimpleKalmanFilter/archive/refs/tags/v0.2.zip",
    "ArduinoJson": "https://github.com/bblanchon/ArduinoJson/archive/refs/tags/v7.2.0.zip",
}


def _sources(library: Path) -> Path:
    return library / "src" if (library / "src").exists() else library


def dependencies() -> dict[str, Path]:
    result = {}
    local = os.environ.get("AQUA_LIBDEPS")  # folder .pio/libdeps/<env> of an AquaMQTT checkout
    for name, url in LIBRARIES.items():
        if local:
            result[name] = _sources(Path(local) / name)
            continue
        target = DEPS / name
        if not target.exists():
            with urllib.request.urlopen(url) as response:
                archive = zipfile.ZipFile(io.BytesIO(response.read()))
            archive.extractall(DEPS / f"{name}.tmp")
            (folder,) = (DEPS / f"{name}.tmp").iterdir()
            folder.rename(target)
            (DEPS / f"{name}.tmp").rmdir()
        result[name] = _sources(target)
    return result


def _compile(name: str, sources: list[Path], includes: list[Path], flags: list[str]) -> Path:
    """Compiles each source once per content of the source and all headers."""
    folder = BUILD / name
    folder.mkdir(parents=True, exist_ok=True)
    headers = hashlib.sha256(repr((CXX, flags)).encode())
    for path in sorted({h for i in includes for h in i.glob("**/*") if h.suffix in (".h", ".hpp", ".inl")}):
        headers.update(path.read_bytes())
    program = folder / "program"
    include_flags = [f"-I{i}" for i in includes]
    objects, jobs = [], []

    def finish(job: subprocess.Popen, stamp: Path, digest: str):
        assert job.wait() == 0, f"cannot compile {name}"
        stamp.write_text(digest)

    for index, source in enumerate(sources):
        target = folder / f"{index}_{source.stem}.o"
        stamp = target.with_suffix(".stamp")
        objects.append(target)
        digest = headers.copy()
        digest.update(source.read_bytes())
        if stamp.exists() and stamp.read_text() == digest.hexdigest():
            continue
        stamp.unlink(missing_ok=True)
        program.unlink(missing_ok=True)
        command = [CXX, "-std=gnu++20", "-g", "-O1", *flags, *include_flags, "-c", source, "-o", target]
        jobs.append((subprocess.Popen(command), stamp, digest.hexdigest()))
        if len(jobs) >= 4:
            finish(*jobs.pop(0))
    for job in jobs:
        finish(*job)
    if not program.exists():
        subprocess.run([CXX, *flags, *objects, "-o", folder / "linked"], check=True)
        (folder / "linked").rename(program)
    return program


def _reference(name: str, *, fixed: bool, listener: bool) -> Path:
    source = BUILD / f"{name}-source"
    shutil.rmtree(source, ignore_errors=True)
    shutil.copytree(TESTS / "reference" / "AquaMQTT", source / "AquaMQTT")
    if fixed:
        for patch in sorted((TESTS / "patches").glob("*.patch")):
            subprocess.run(["patch", "-s", "-p1", "-d", source, "-i", patch.absolute()], check=True)
    root = source / "AquaMQTT"
    if listener:
        config = root / "include/config/Configuration.h"
        text = config.read_text()
        assert text.count("= EOperationMode::MITM") == 1
        config.write_text(text.replace("= EOperationMode::MITM", "= EOperationMode::LISTENER"))
    libs = dependencies()
    protocol = root / "lib" / "AtlanticSerialProtocol"
    sources = [
        TESTS / "sim/world.cpp",
        TESTS / "sim/reference_main.cpp",
        *sorted((root / "src/task").glob("*.cpp")),
        *sorted((root / "src/state").glob("*.cpp")),
        *sorted((root / "src/buffer").glob("*.cpp")),
        *sorted(protocol.rglob("*.cpp")),
        libs["FastCRC"] / "FastCRCsw.cpp",
        libs["SimpleKalmanFilter"] / "SimpleKalmanFilter.cpp",
    ]
    includes = [TESTS / "sim/shims", TESTS / "sim", root / "include", protocol / "include", *libs.values()]
    return _compile(name, sources, includes, ["-w", "-fpermissive"])


_lock = threading.Lock()


def build(name: str) -> Path:
    """Tests may run in parallel, only one of them builds."""
    BUILD.mkdir(parents=True, exist_ok=True)
    with _lock:
        if name not in _programs:
            with open(BUILD / f"{name}.lock", "w") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                _programs[name] = _build(name)
        return _programs[name]


_programs: dict[str, Path] = {}


def _build(name: str) -> Path:
    if name.startswith("original"):
        return _reference(name, fixed="fixed" in name, listener="listener" in name)
    assert name == "port"
    sources = [TESTS / "sim/world.cpp", TESTS / "sim/port_main.cpp", *(COMPONENT / f"aqua_{part}.cpp" for part in CORE)]
    return _compile(
        name,
        sources,
        [COMPONENT, TESTS / "sim"],
        ["-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-Wno-unused-variable", "-fsanitize=undefined", "-fno-sanitize-recover=all"],
    )


@dataclass
class Burst:
    sender: str
    start_ms: float
    end_ms: float
    data: bytes


@dataclass
class Message:
    time_ms: float
    topic: str
    payload: str
    retained: bool


@dataclass
class Trace:
    bus: dict[str, list[Burst]] = field(default_factory=lambda: {"hmi": [], "main": []})
    mqtt: list[Message] = field(default_factory=list)
    entities: list[Message] = field(default_factory=list)
    collisions: list[str] = field(default_factory=list)

    def sent(self, bus: str, start_ms: float = 0) -> list[Burst]:
        return [b for b in self.bus[bus] if b.sender == "aqua" and b.start_ms >= start_ms]

    def values(self, topic: str) -> list[str]:
        return [m.payload for m in self.mqtt if m.topic == f"aquamqtt/{topic}"]

    def last(self) -> dict[str, tuple[str, bool]]:
        return {m.topic: (m.payload, m.retained) for m in self.mqtt if not m.topic.startswith("homeassistant/")}


def run(name: str, scenario: "Scenario") -> Trace:
    if scenario.options.get("listener") and name != "port":
        name += "-listener"
    result = subprocess.run([build(name)], input=scenario.text(), capture_output=True, encoding="latin-1", timeout=100)
    assert result.returncode == 0, f"{name} failed: {result.stderr[-2000:]}"
    trace = Trace()
    for line in result.stdout.split("\n")[:-1]:
        kind, rest = line.split(" ", 1)
        if kind == "tx":
            bus, sender, start, end, data = rest.split(" ")
            trace.bus[bus].append(Burst(sender, int(start) / 1000, int(end) / 1000, bytes.fromhex(data)))
        elif kind == "collision":
            trace.collisions.append(rest)
        else:
            head, payload = rest.split("\t", 1)
            time_us, retained, topic = head.split(" ", 2)
            target = trace.mqtt if kind == "mqtt" else trace.entities
            target.append(Message(int(time_us) / 1000, topic, payload, retained == "1"))
    for bursts in trace.bus.values():
        bursts.sort(key=lambda b: b.start_ms)
    return trace


class Scenario:
    """Describes the behaviour of the HMI, the main controller and the network."""

    def __init__(self, duration_ms: int, **options):
        self.options = {"duration_ms": duration_ms, **options}
        self.events: list[tuple[int, str]] = []

    def at(self, time_ms: int, command: str) -> "Scenario":
        self.events.append((time_ms, command))
        return self

    def hmi(self, time_ms: int, payload: bytes):
        return self.at(time_ms, f"hmi {payload.hex()}")

    def main(self, time_ms: int, frame_id: int, payload: bytes):
        return self.at(time_ms, f"main {frame_id} {payload.hex()}")

    def command(self, time_ms: int, name: str, payload: str = ""):
        return self.at(time_ms, f"command {name} {payload}")

    def text(self) -> str:
        lines = [f"{key} {int(value)}" for key, value in self.options.items()]
        lines += [f"at {time} {command}" for time, command in self.events]
        return "\n".join(lines) + "\n"
