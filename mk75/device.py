"""Find the keyboard, and the names of its keys and effects."""

from pathlib import Path

EFFECT_NAMES = {
    0: "Off", 1: "Fixed on", 2: "Breathing", 3: "Rainbow", 4: "Flash away", 5: "Raindrops", 6: "Rainbow wheel",
    7: "Ripples shining", 8: "Stars twinkle", 9: "Shadow disappear", 10: "Retro snake", 11: "Neon stream",
    12: "Reaction", 13: "Sine wave", 14: "Retinue scanning", 15: "Rotating windmill", 16: "Colorful waterfall",
    17: "Blossoming", 18: "Rotating storm", 21: "Key colors",
}
KEY_SLOTS = {
    "esc": 0, "tab": 2, "caps lock": 3, "left shift": 4, "left ctrl": 5, "a": 9,
    "backspace": 79, "enter": 81, "left alt": 17, "space": 35,
    "right alt": 53, "right shift": 82, "right ctrl": 65,
    "w": 14, "s": 15, "d": 21,
    "up": 88, "left": 83, "down": 89, "right": 95,
    "f1": 12, "f2": 18, "f3": 24, "f4": 30, "f5": 36, "f6": 42,
    "f7": 48, "f8": 54, "f9": 60, "f10": 66, "f11": 72, "f12": 78,
    "0": 61, "1": 7, "2": 13, "3": 19, "4": 25, "5": 31,
    "6": 37, "7": 43, "8": 49, "9": 55,
    "q": 8, "e": 20, "r": 26, "t": 32, "y": 38, "u": 44, "i": 50,
    "o": 56, "p": 62, "f": 27, "g": 33, "h": 39, "j": 45, "k": 51,
    "l": 57, "z": 10, "x": 16, "c": 22, "v": 28, "b": 34, "n": 40, "m": 46,
    "-": 67, "=": 73, "[": 68, "]": 74, "\\": 80,
    ";": 63, ",": 52, ".": 58, "/": 64, "`": 1, "'": 69,
    "win": 11, "fn": 59, "delete": 91, "end": 92, "page up": 93, "page down": 94,
}
USAGES = {
    **dict(zip("abcdefghijklmnopqrstuvwxyz1234567890", range(0x04, 0x28))),
    "enter": 0x28, "esc": 0x29, "backspace": 0x2A, "tab": 0x2B, "space": 0x2C, "-": 0x2D, "=": 0x2E,
    "[": 0x2F, "]": 0x30, "\\": 0x31, ";": 0x33, "'": 0x34, "`": 0x35, ",": 0x36, ".": 0x37, "/": 0x38,
    "caps lock": 0x39, **{f"f{number}": 0x39 + number for number in range(1, 13)},
    "page up": 0x4B, "delete": 0x4C, "end": 0x4D, "page down": 0x4E,
    "right": 0x4F, "left": 0x50, "down": 0x51, "up": 0x52,
}
MODIFIERS = ("left ctrl", "left shift", "left alt", "win", "right ctrl", "right shift", "right alt")
KEY_CODES = {
    **{key: bytes((0, 0, 0, usage)) for key, usage in USAGES.items()},
    **{key: bytes((0, 1 << bit, 0, 0)) for bit, key in enumerate(MODIFIERS)},
}

BLUETOOTH_ID = "0005:00003554:0000FA07"
BLUETOOTH_NAME = "MK75 Bluetooth (3554:fa07)"
RECEIVER_ID = "0003:00003554:0000FA09"
RECEIVER_NAME = "MK75 2.4 GHz receiver (3554:fa09)"
WIRELESS_NAMES = (BLUETOOTH_NAME, RECEIVER_NAME)
CONFIRMED = Path.home() / ".config/lingbao-mk75/keyboards"


def confirmed(name):
    """Other models share the MK75's IDs, so the user confirms each connection once."""
    return CONFIRMED.exists() and name in CONFIRMED.read_text(encoding="utf-8").splitlines()


def confirm(name):
    CONFIRMED.parent.mkdir(parents=True, exist_ok=True)
    with CONFIRMED.open("a", encoding="utf-8") as output:
        output.write(name + "\n")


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
            if hid_id not in ("0003:0000258A:0000010C", RECEIVER_ID):
                continue
            interface = device.resolve().parent
            if (interface / "bInterfaceNumber").read_text().strip() != "01":
                continue
        except FileNotFoundError:
            continue
        name = RECEIVER_NAME if hid_id == RECEIVER_ID else properties.get("HID_NAME", "MK75 candidate")
        matches.append((Path("/dev") / entry.name, name))
    return matches


def select_device(matches, selected):
    if selected is not None:
        for node, _name in matches:
            if node == selected:
                return node
        raise ValueError(f"{selected}: device is not currently discovered; rerun discovery after reconnecting")
    if not matches:
        raise ValueError("No matching HID interface found; check the cable, Bluetooth or receiver and rerun discovery")
    if len(matches) > 1:
        paths = ", ".join(str(node) for node, _name in matches)
        raise ValueError(f"Multiple matching devices found ({paths}); select one with --device")
    return matches[0][0]
