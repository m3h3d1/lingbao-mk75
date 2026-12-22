"""Read and write the MK75 settings block over Bluetooth or the 2.4 GHz receiver (HID report 0x13)."""

import os
import select
import time

from protocol import battery

READ, WRITE, BATTERY = 0x44, 0x04, 0x4A
REPORT, SIZE, CHUNK, CONFIG_SIZE = 0x13, 20, 14, 128
REPLY_SECONDS = 1.0


def message(command, total=1, index=0, data=b""):
    report = bytearray(SIZE)
    report[:5] = REPORT, command, total, index, len(data)
    report[5:5 + len(data)] = data
    report[-1] = sum(report[:-1]) & 0xFF
    return bytes(report)


def _send(fd, report):
    while select.select([fd], [], [], 0)[0]:
        os.read(fd, 64)  # drop late replies to an earlier request
    os.write(fd, report)


def _replies(fd, command):
    end = time.monotonic() + REPLY_SECONDS
    while (left := end - time.monotonic()) > 0 and select.select([fd], [], [], left)[0]:
        data = os.read(fd, 64)
        # key presses share this node and are ignored
        if len(data) == SIZE and data[:2] == bytes((REPORT, command)) and sum(data[:-1]) & 0xFF == data[-1]:
            yield data


def _read_once(fd):
    parts = {}
    for _ in range(15):  # replies often get lost, so collect over several requests
        _send(fd, message(READ))
        for data in _replies(fd, READ):
            total, index = data[2], data[3]
            parts[index] = data[5:5 + (data[4] & 0x0F)]
            if len(parts) == total or index == total - 1:
                break
        if parts and len(parts) == total:
            block = b"".join(parts.get(i, b"") for i in range(total))
            if len(block) == CONFIG_SIZE and block[-2:] == b"\x5a\xa5":
                return block
    raise ValueError("No complete wireless reply; press a key on the keyboard and retry")


def read_config(device):
    fd = device.fileno()
    previous = _read_once(fd)
    for _ in range(3):
        current = _read_once(fd)
        if current == previous:
            return current
        previous = current
    raise ValueError("Wireless reads do not agree")


def read_battery(device):
    for _ in range(3):
        _send(device.fileno(), message(BATTERY))
        for data in _replies(device.fileno(), BATTERY):
            if data[4] & 0x0F == 2 and not data[2] & 0x80:
                return battery(data[5:7])
    raise ValueError("No battery reply")


def write_config(device, updated):
    fd = device.fileno()
    chunks = [updated[i:i + CHUNK] for i in range(0, len(updated), CHUNK)]
    for index, chunk in enumerate(chunks):
        for _ in range(6):
            time.sleep(0.015)
            _send(fd, message(WRITE, len(chunks), index, chunk))
            answer = next((data for data in _replies(fd, WRITE) if data[3] == index), None)
            if answer and not answer[2] & 0x80:
                break
        else:
            raise ValueError("Write was not confirmed; run --read-config before retrying")
    if read_config(device) != updated:
        raise ValueError("Write could not be verified; run --read-config before retrying")
    return bytes(updated)
