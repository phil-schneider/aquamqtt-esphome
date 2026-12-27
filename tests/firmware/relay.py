"""Connects the emulator with the MQTT broker on this computer, QEMU starts it for each connection.

Port 0 is a broker which accepts the connection and never answers.
"""

import os
import socket
import sys
import threading
import time

port = int(open(sys.argv[1]).read())
if port == 0:
    time.sleep(3600)
connection = socket.create_connection(("127.0.0.1", port), timeout=5)
connection.settimeout(None)


def to_device():
    while data := connection.recv(4096):
        os.write(1, data)
    os._exit(0)


threading.Thread(target=to_device, daemon=True).start()
while data := os.read(0, 4096):
    connection.sendall(data)
