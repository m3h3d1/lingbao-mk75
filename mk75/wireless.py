"""Read and write MK75 settings and key colors over Bluetooth or the 2.4 GHz receiver (HID report 0x13)."""

import time

from .cable import battery

READ, WRITE, BATTERY = 0x44, 0x04, 0x4A
READ_COLORS, WRITE_COLORS = 0x42, 0x02
REPORT, SIZE, CHUNK, CONFIG_SIZE, COLORS_SIZE = 0x13, 20, 14, 128, 378
REPLY_SECONDS = 1.0
ALL_PARTS = set(range(10))
CHANGING_PARTS = {0, 1, 4, 5, 6}  # the parts with settings that the program or the Fn keys change


def message(command, total=1, index=0, data=b""):
    report = bytearray(SIZE)
    report[:5] = REPORT, command, total, index, len(data)
    report[5:5 + len(data)] = data
    report[-1] = sum(report[:-1]) & 0xFF
    return bytes(report)


def _send(device, report):
    while device.read(0):
        pass  # drop late replies to an earlier request
    device.write(report)


def _replies(device, command, seconds=None):
    end = time.monotonic() + (seconds or REPLY_SECONDS)
    while (left := end - time.monotonic()) > 0 and (data := device.read(left)):
        # key presses share this node and are ignored
        if len(data) == SIZE and data[:2] == bytes((REPORT, command)) and sum(data[:-1]) & 0xFF == data[-1]:
            yield data


def _read_once(device, command, size):
    parts = {}
    for _ in range(15):  # replies often get lost, so collect over several requests
        _send(device, message(command))
        for data in _replies(device, command):
            total, index = data[2], data[3]
            parts[index] = data[5:5 + (data[4] & 0x0F)]
            if len(parts) == total or index == total - 1:
                break
        if parts and len(parts) == total:
            block = b"".join(parts.get(i, b"") for i in range(total))
            if len(block) == size and (command != READ or block[-2:] == b"\x5a\xa5"):
                return block
    raise ValueError("No complete wireless reply; press a key on the keyboard and retry")


def _read(device, command, size):
    previous = _read_once(device, command, size)
    for _ in range(3):
        current = _read_once(device, command, size)
        if current == previous:
            return current
        previous = current
    raise ValueError("Wireless reads do not agree")


def _collect(device, wanted, known, stop):
    """Gather settings parts one by one: each that can change must match the known one or arrive twice alike."""
    settled, seen, silent = {}, {}, 0
    end = time.monotonic() + 90
    while wanted - settled.keys():
        if stop and stop():
            return None
        if silent == 15 or time.monotonic() > end:
            raise ValueError("No complete wireless reply; press a key on the keyboard and retry")
        _send(device, message(READ))
        silent += 1
        for data in _replies(device, READ, 0.1):
            silent, index, part = 0, data[3], data[5:5 + (data[4] & 0x0F)]
            if index not in CHANGING_PARTS or part in (known.get(index), seen.get(index)):
                settled[index] = part
            seen[index] = part
            if index == data[2] - 1:
                break
    return settled


def read_config(device, known=None, wanted=CHANGING_PARTS, stop=None):
    """Read all settings. On a lossy connection, only the wanted parts are read again if the rest is known."""
    if not device.lossy:
        return _read(device, READ, CONFIG_SIZE)
    parts = {i: bytes(known[i * CHUNK:(i + 1) * CHUNK]) for i in ALL_PARTS} if known else {}
    settled = _collect(device, wanted if known else ALL_PARTS, parts, stop)
    if settled is None:
        return None
    parts.update(settled)
    block = b"".join(parts[i] for i in sorted(parts))
    if len(block) != CONFIG_SIZE or block[-2:] != b"\x5a\xa5":
        raise ValueError("Unexpected settings from the keyboard")
    return block


def read_colors(device):
    """All red values by slot, then green, then blue."""
    return _read(device, READ_COLORS, COLORS_SIZE)


def read_battery(device):
    for _ in range(3):
        _send(device, message(BATTERY))
        for data in _replies(device, BATTERY):
            if data[4] & 0x0F == 2 and not data[2] & 0x80:
                return battery(data[5:7])
    raise ValueError("No battery reply")


def _write(device, command, updated):
    chunks = [updated[i:i + CHUNK] for i in range(0, len(updated), CHUNK)]
    for index, chunk in enumerate(chunks):
        for _ in range(6):
            time.sleep(0.015)
            _send(device, message(command, len(chunks), index, chunk))
            answer = next((data for data in _replies(device, command) if data[3] == index), None)
            if answer and not answer[2] & 0x80:
                break
        else:
            raise ValueError("Write was not confirmed; run --read-config before retrying")


def write_config(device, updated, wanted=ALL_PARTS):
    _write(device, WRITE, updated)
    if read_config(device, updated, wanted) != updated:
        raise ValueError("Write could not be verified; run --read-config before retrying")
    return bytes(updated)


def write_colors(device, updated):
    original = read_colors(device)
    if updated == original:
        return
    try:
        _write(device, WRITE_COLORS, updated)
        if read_colors(device) != updated:
            raise ValueError("Key colors could not be verified")
    except (OSError, ValueError) as error:
        try:
            _write(device, WRITE_COLORS, original)
        except (OSError, ValueError) as restore_error:
            raise ValueError(f"{error}. The old key colors could not be put back: {restore_error}") from error
        raise
