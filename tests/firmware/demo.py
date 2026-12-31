"""Shows the web page of the firmware without a device: the emulator with a simulated heat pump.

    python tests/firmware/demo.py [next|legacy|odyssee]

Build the firmware before with: python tests/firmware/build.py release
"""

from pathlib import Path
import sys
import tempfile
import time

from conftest import House


def main(protocol: str = "next") -> None:
    with tempfile.TemporaryDirectory() as folder:
        house = House(Path(folder))
        try:
            house.start(protocol, firmware="release")
            house.device.wait_for_log("Web Server", timeout=60)
            print(f"http://127.0.0.1:{house.device.web_port}")
            print("User admin, password aquamqtt, end with Ctrl+C", flush=True)
            while house.device.process.poll() is None:
                time.sleep(1)
                # The tests look at these, here they would only grow
                house.pump.clear()
        except KeyboardInterrupt:
            pass
        finally:
            house.stop()


if __name__ == "__main__":
    main(*sys.argv[1:2])
