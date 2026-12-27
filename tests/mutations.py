"""Do the tests notice errors? Adds one error at a time to a copy of the component, a test has to fail each time.

Usage: python tests/mutations.py
"""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import simulation

MUTATIONS = [
    # (file, original, error)
    ("aqua_links.cpp", "return odyssee ? ERROR_MESSAGE_IDENTIFIER : ENERGY", "return odyssee ? ENERGY_MESSAGE_IDENTIFIER : ENERGY"),
    ("aqua_links.cpp", "(first == MAIN_MESSAGE_IDENTIFIER && second == ERROR_MESSAGE_IDENTIFIER)", "false"),
    ("aqua_links.cpp", "(first == EXTRA_MESSAGE_IDENTIFIER && second == MAIN_MESSAGE_IDENTIFIER)", "false"),
    ("aqua_links.cpp", "return after_gap && first != 0 && this->buffer_.size() == 0;", "return false;"),
    ("aqua_links.cpp", "return after_gap || !this->buffer_.is_receiving(ERROR_MESSAGE_IDENTIFIER);", "return true;"),
    ("aqua_links.cpp", "this->last_error_request_ = requested;", ""),
    ("aqua_links.cpp", "requested == this->last_error_request_ || requested != available", "requested != available"),
    ("aqua_links.cpp", "this->buffer_.keep_last();", ""),
    ("aqua_links.h", "LOOP_DELAY_MS = 5", "LOOP_DELAY_MS = 15"),
    ("aqua_protocol.h", "MESSAGE_PERIOD_MS = 100", "MESSAGE_PERIOD_MS = 110"),
    ("aqua_frame_buffer.cpp", "0x1021", "0x1023"),
    ("aqua_frame_buffer.cpp", "data[length] = crc >> 8;", "data[length] = crc & 0xFF;"),
    ("aqua_frame_buffer.cpp", "if (this->rejected_ >= UNLOCK_AFTER_BYTES)", "if (false)"),
    ("aqua_state.cpp", "*overrides.operation_mode == OM_BOOST", "false"),
    ("aqua_state.cpp", "MAIN_ATTR_BOOL::STATE_SOLAR, true", "MAIN_ATTR_BOOL::STATE_SOLAR, false"),
    ("aqua_state.cpp", "HMI_ATTR_U8::TIME_MINUTES, clock->minute", "HMI_ATTR_U8::TIME_MINUTES, clock->hour"),
    ("aqua_state.cpp", "message.setAttr(HMI_ATTR_U8::CONFIG_AIRDUCT, *overrides.air_duct);", "(void) 0;"),
    ("aqua_state.cpp", "set_heating_element(message, overrides.heating_element, overrides.emergency_mode);", ""),
    ("aqua_control.cpp", "value <= MAX_WATER_TEMPERATURE", "value <= 100"),
    ("aqua_control.cpp", "o.operation_type = type", "(void) o"),
    ("aqua_control.cpp", "o = Overrides{};", "o.operation_mode.reset();"),
    ("aqua_publisher.h", "FULL_UPDATE_INTERVAL_MS = 30 * 60 * 1000", "FULL_UPDATE_INTERVAL_MS = 300 * 60 * 1000"),
]
TESTS = ["test_compare.py", "test_differences.py", "test_disturbances.py"]


def survives(index: int, shared: Path) -> bool:
    file, original, error = MUTATIONS[index]
    with tempfile.TemporaryDirectory() as folder:
        component, build = Path(folder) / "aquamqtt", Path(folder) / "build"
        shutil.copytree(simulation.COMPONENT, component)
        shutil.copytree(shared, build, symlinks=True)
        text = (component / file).read_text()
        assert text.count(original) == 1, (file, original)
        (component / file).write_text(text.replace(original, error))
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider", *TESTS],
            cwd=simulation.TESTS,
            env={**os.environ, "AQUA_COMPONENT": str(component), "AQUA_BUILD_DIR": str(build)},
            capture_output=True,
            text=True,
        )
    assert "cannot compile" not in result.stdout, f"{file}: '{error}' cannot be compiled"
    assert result.returncode in (0, 1), result.stdout[-1000:]
    print(f"{'NOT FOUND' if result.returncode == 0 else 'found    '}  {file}: {original} -> {error or 'removed'}", flush=True)
    return result.returncode == 0


def main() -> int:
    names = ("original", "original-fixed", "original-listener", "original-fixed-listener", "port")
    for name in names:
        simulation.build(name)
    with tempfile.TemporaryDirectory() as folder:
        shared = Path(folder)
        for name in names:
            shutil.copytree(simulation.BUILD / name, shared / name)
        if simulation.DEPS.exists():
            shutil.copytree(simulation.DEPS, shared / "deps")
        with ThreadPoolExecutor(max((os.cpu_count() or 2) // 2, 1)) as pool:
            remaining = sum(pool.map(lambda index: survives(index, shared), range(len(MUTATIONS))))
    print(f"{len(MUTATIONS) - remaining} of {len(MUTATIONS)} errors found")
    return 1 if remaining else 0


if __name__ == "__main__":
    sys.exit(main())
