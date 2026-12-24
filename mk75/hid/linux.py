"""Reach the keyboard through Linux's hidraw files."""

import contextlib
import fcntl
import os
import select
from pathlib import Path

from ..device import BLUETOOTH_NAME, RECEIVER_NAME
from .lock import lock

CABLE_ID = "0003:0000258A:0000010C"
RECEIVER_ID = "0003:00003554:0000FA09"
BLUETOOTH_ID = "0005:00003554:0000FA07"
SET_FEATURE, GET_FEATURE = 0xC0004806, 0xC0004807  # the report size goes in bits 16-29


class Device:
    lossy = False

    def __init__(self, file, name=None):
        self.file, self.name = file, name

    def send_feature(self, report):
        fcntl.ioctl(self.file, SET_FEATURE | len(report) << 16, bytearray(report))

    def get_feature(self, report_id, size):
        report = bytearray(size)
        report[0] = report_id
        return report[:fcntl.ioctl(self.file, GET_FEATURE | size << 16, report)]

    def write(self, report):
        os.write(self.file.fileno(), report)

    def read(self, seconds):
        """Return the next incoming report, or None if none arrives in time."""
        return os.read(self.file.fileno(), 64) if select.select([self.file], [], [], seconds)[0] else None


def discover_devices():
    matches = []
    for entry in sorted(Path("/sys/class/hidraw").glob("hidraw*")):
        device = entry / "device"
        try:
            properties = dict(
                line.split("=", 1) for line in (device / "uevent").read_text().splitlines()
            )
            hid_id = properties.get("HID_ID")
            if hid_id == BLUETOOTH_ID:
                matches.append((Path("/dev") / entry.name, BLUETOOTH_NAME))
                continue
            if hid_id not in (CABLE_ID, RECEIVER_ID):
                continue
            interface = device.resolve().parent
            if (interface / "bInterfaceNumber").read_text().strip() != "01":
                continue
        except FileNotFoundError:
            continue
        name = RECEIVER_NAME if hid_id == RECEIVER_ID else properties.get("HID_NAME", "MK75 candidate")
        matches.append((Path("/dev") / entry.name, name))
    return matches


def access(node):
    if not node.exists():
        return "The device node is absent in this environment."
    if not os.access(node, os.R_OK | os.W_OK):
        return "The current user lacks read/write access."
    return "Read/write permissions are available."


@contextlib.contextmanager
def open_device(node, patience=None):
    with node.open("r+b", buffering=0) as file:
        lock(file, patience)
        yield Device(file, node)
