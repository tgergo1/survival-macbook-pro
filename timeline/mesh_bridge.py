"""Prints every packet a Meshtastic node hears as one line of JSON, for the timeline. Needs `pip install meshtastic`.

    python timeline/mesh_bridge.py /dev/cu.usbmodemXXXX

It only listens. The node itself still takes part in the mesh by its own settings; set its role to CLIENT_MUTE to keep it quiet."""
import json
import sys
import time

import meshtastic.serial_interface
from pubsub import pub


def clean(v):
    if isinstance(v, dict):
        return {k: clean(q) for k, q in v.items() if k not in ("raw", "payload", "text")}      # message texts stay out
    return v if isinstance(v, (int, float, str, bool)) or v is None else str(v)


def heard(packet, interface):
    print(json.dumps(clean(packet)), flush=True)


pub.subscribe(heard, "meshtastic.receive")
node = meshtastic.serial_interface.SerialInterface(sys.argv[1])
while node.isConnected.is_set():
    time.sleep(1)
