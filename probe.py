#!/usr/bin/env python3
"""Locate the MK75's vendor HID interface and manage its lighting."""

import argparse
import array
import contextlib
import fcntl
import json
import os
import re
import signal
import subprocess
import time
from pathlib import Path

import wireless
from music import MODES, NAMES, RATE, TICK, frame
from protocol import (
    BRIGHTNESS_EFFECTS, COLOR_SLOTS, CUSTOM_EFFECT, EFFECT_COLORS, EFFECT_MODES, SIDE_COLORS, SIDE_MODES,
    SLEEP_SECONDS, SPEED_EFFECTS, apply_profile, backup, describe_device, describe_lighting, describe_side_light,
    lighting_profile, read_battery, read_colors, read_config, read_key_map, remap_key, restore_backup, set_color, update_device,
    update_lighting, update_side_light, validate_backup, validate_profile,
)

FRAME_GAP = 0.05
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


def parse_profile(path, parser, validate=validate_profile):
    def unique_fields(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError("duplicate profile field")
        return fields

    try:
        profile = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
        validate(profile)
    except (OSError, ValueError) as error:
        parser.error(f"invalid file {path}: {error}")
    return profile


def send_frame(device, payload):
    report = bytearray(520)
    report[:8] = bytes.fromhex("06 08 00 00 01 00") + len(payload).to_bytes(2, "little")
    report[8:8 + len(payload)] = payload
    fcntl.ioctl(device, 0xC2084806, report)


@contextlib.contextmanager
def host_audio(device, config, off, *options):
    """Capture desktop audio with the built-in effect off, then restore it."""
    original_effect = config[10]
    process = None

    def read(size):
        samples = process.stdout.read(size)
        if not samples:
            raise ValueError("Audio capture stopped")
        return samples

    try:
        update_lighting(device, config, None, None, 7)
        time.sleep(0.4)  # the firmware repaints after a config write
        sink = subprocess.run(
            ["pactl", "get-default-sink"], check=True, capture_output=True, text=True
        ).stdout.strip()
        process = subprocess.Popen(
            ["parec", f"--device={sink}.monitor", "--format=s16le", *options],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        yield read
    except KeyboardInterrupt:
        pass
    finally:
        handler = signal.signal(signal.SIGINT, signal.SIG_IGN)
        if process is not None:
            process.terminate()
            process.wait()
        time.sleep(0.5)  # writing while Ctrl+C is still held stalls typing
        try:
            send_frame(device, off)
        finally:
            if original_effect != 7:
                update_lighting(device, read_config(device), None, None, original_effect)
            signal.signal(signal.SIGINT, handler)


def music_pulse(device, config):
    with host_audio(device, config, bytes((0, 0, 0, 1, 0)), "--rate=8000", "--channels=1") as read:
        while True:
            samples = read(800)  # 50 ms per frame
            peak = max(
                (abs(int.from_bytes(samples[i:i + 2], "little", signed=True))
                 for i in range(0, len(samples) - 1, 2)),
                default=0,
            )
            send_frame(device, bytes((min(255, peak // 128), 0, 0, 1, 0)))


def music_mode(device, config, number, color=None, brightness=4, gentle=False, show=False):
    mode = MODES[number](KEY_SLOTS)
    mode.style(color, brightness, gentle)
    options = (f"--rate={RATE}", "--channels=2", "--latency-msec=20")
    with host_audio(device, config, frame({}), *options) as read:
        sent = 0.0
        pending = None
        while True:
            left = array.array("h", read(TICK * 4))[::2]
            pending = mode.tick(left) or pending
            # Frames closer than 45 ms apart make the keyboard drop key presses.
            if pending and time.monotonic() - sent >= FRAME_GAP:
                send_frame(device, pending)
                if show:
                    print("frame", pending.hex(), flush=True)
                sent, pending = time.monotonic(), None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--list-effects", action="store_true", help="list driver effects and supported controls")
    operation.add_argument("--read-config", action="store_true", help="query configuration and print the validated block")
    operation.add_argument("--read-key-map", action="store_true", help="show populated matrix slots and raw key entries")
    operation.add_argument("--read-colors", action="store_true", help="show saved RGB values by slot")
    operation.add_argument("--set-color", nargs=2, metavar=("KEY", "RRGGBB"),
                           help="set a named key or numeric slot in custom mode 21 or storage mode 4")
    operation.add_argument("--remap", nargs=2, metavar=("KEY", "ACTION"),
                           help="make KEY act as another key, or use off or default")
    operation.add_argument("--set-brightness", type=int, choices=range(5), metavar="0–4")
    operation.add_argument("--set-speed", type=int, choices=range(5), metavar="0–4")
    operation.add_argument("--set-effect", type=int, choices=EFFECT_MODES)
    operation.add_argument("--set-effect-color", choices=EFFECT_COLORS, help="color of the active effect")
    operation.add_argument("--set-sleep", type=int, choices=SLEEP_SECONDS,
                           help="seconds idle before sleep when wireless, 0 for never")
    operation.add_argument("--set-debounce", type=int, choices=range(1, 6), metavar="1–5",
                           help="lower reacts faster but can cause double presses")
    operation.add_argument("--save-profile", type=Path, metavar="FILE", help="save the active effect and levels to a new JSON file")
    operation.add_argument("--load-profile", type=Path, metavar="FILE", help="apply a saved lighting profile")
    operation.add_argument("--backup", type=Path, metavar="FILE",
                           help="save all settings, key colors and the key map to a new JSON file")
    operation.add_argument("--restore", type=Path, metavar="FILE",
                           help="restore settings, key colors and the key map from a backup")
    operation.add_argument("--music-pulse", action="store_true", help="pulse Esc from host audio until Ctrl-C")
    operation.add_argument("--music-mode", type=int, choices=list(MODES),
                           metavar="N",
                           help="Windows music mode 1-10 until Ctrl-C: "
                           + ", ".join(f"{i} {name}" for i, name in enumerate(NAMES, 1)))
    operation.add_argument("--set-side-mode", type=int, choices=range(len(SIDE_MODES)), metavar="0–4",
                           help="side lights: " + ", ".join(f"{i} {name}" for i, name in enumerate(SIDE_MODES)))
    operation.add_argument("--set-side-color", choices=SIDE_COLORS, help="side color for steady and breathing")
    operation.add_argument("--set-side-brightness", type=int, choices=range(5), metavar="0–4")
    operation.add_argument("--set-side-speed", type=int, choices=range(5), metavar="0–4")
    parser.add_argument("--music-color", metavar="RRGGBB", help="use one color in --music-mode")
    parser.add_argument("--music-brightness", type=int, choices=range(1, 5), metavar="1–4",
                        help="--music-mode brightness, default 4")
    parser.add_argument("--music-gentle", action="store_true", help="lower bars and weaker reactions in --music-mode")
    parser.add_argument("--show-frames", action="store_true", help="print each --music-mode frame, for web.py")
    parser.add_argument("--device", type=Path, help="device path, needed only when several are connected")
    args = parser.parse_args(argv)

    if args.list_effects:
        for effect in EFFECT_MODES:
            controls = []
            if effect in BRIGHTNESS_EFFECTS:
                controls.append("brightness 0–4")
            if effect in SPEED_EFFECTS:
                controls.append("speed 0–4")
            print(f"{effect:2}  {EFFECT_NAMES[effect]}  ({', '.join(controls) if controls else 'no level controls'})")
        return 0

    side = {
        "mode": args.set_side_mode,
        "color": None if args.set_side_color is None else SIDE_COLORS.index(args.set_side_color),
        "brightness": args.set_side_brightness,
        "speed": args.set_side_speed,
    }
    side_write = any(value is not None for value in side.values())
    device_write = args.set_sleep is not None or args.set_debounce is not None
    effect_color = None if args.set_effect_color is None else EFFECT_COLORS.index(args.set_effect_color)
    writes = side_write or device_write or effect_color is not None or args.music_pulse or args.music_mode or any(value is not None for value in (
        args.set_color, args.set_brightness, args.set_speed, args.set_effect, args.load_profile, args.restore, args.remap,
    ))
    if not args.music_mode and (args.music_color or args.music_brightness or args.music_gentle):
        parser.error("--music-color, --music-brightness and --music-gentle require --music-mode")
    music_color = None
    if args.music_color is not None:
        if not re.fullmatch(r"[0-9a-fA-F]{6}", args.music_color):
            parser.error("--music-color requires six RGB hex digits")
        music_color = tuple(bytes.fromhex(args.music_color))
    profile = parse_profile(args.load_profile, parser) if args.load_profile else None
    saved_backup = parse_profile(args.restore, parser, validate_backup) if args.restore else None
    slot = color = None
    if args.set_color:
        slot_text, color_text = args.set_color
        try:
            slot = KEY_SLOTS.get(slot_text.lower())
            if slot is None:
                slot = int(slot_text)
            color = bytes.fromhex(color_text)
        except ValueError:
            parser.error("--set-color requires a supported key name or numeric slot and six RGB hex digits")
        if not 0 <= slot < COLOR_SLOTS or len(color_text) != 6 or len(color) != 3:
            parser.error("--set-color requires slot 0–125 and six RGB hex digits")

    if args.remap:
        key, action = (text.lower() for text in args.remap)
        code = bytes(4) if action == "off" else KEY_CODES.get(key if action == "default" else action)
        if key not in KEY_CODES or code is None:
            parser.error("--remap requires a key name other than fn, then a key name, off or default")

    discovery_only = not (args.read_config or args.read_key_map or args.read_colors or writes or args.save_profile or args.backup)
    try:
        matches = discover_devices()
        if not discovery_only or args.device is not None or not matches:
            node = select_device(matches, args.device)
            matches = [(path, name) for path, name in matches if path == node]
    except (OSError, ValueError) as error:
        print(f"Device selection failed: {error}")
        return 1
    for path, name in matches:
        print(name if name in WIRELESS_NAMES else f"{name} (258a:010c), USB interface 01")
        print(f"Device node: {path}")
        if not path.exists():
            print("The device node is absent in this environment.")
        elif not os.access(path, os.R_OK | os.W_OK):
            print("The current user lacks read/write access.")
        else:
            print("Read/write permissions are available.")

    if discovery_only:
        return 0

    receiver = (node, RECEIVER_NAME) in matches
    cableless = receiver or (node, BLUETOOTH_NAME) in matches
    if cableless and not (args.read_config or side_write or device_write or effect_color is not None or any(
        value is not None for value in (args.set_effect, args.set_brightness, args.set_speed)
    )):
        print("Without the cable only --read-config, main lighting, side lights, sleep and debounce work. "
              "Connect the USB cable for this.")
        return 1
    if receiver and args.set_effect == CUSTOM_EFFECT:
        print("Custom colors cannot be selected through the receiver. Connect the USB cable for this.")
        return 1

    operation_name = "open"
    try:
        with node.open("r+b", buffering=0) as device:
            operation_name = "lock"
            fcntl.flock(device, fcntl.LOCK_EX)
            if args.read_key_map:
                operation_name = "key-map read"
                for index, entry in read_key_map(device).items():
                    print(f"{index:3}  {entry.hex(' ')}")
                return 0
            if args.read_colors:
                operation_name = "color-table read"
                for index, rgb in enumerate(read_colors(device)):
                    print(f"{index:3}  #{bytes(rgb).hex()}")
                return 0
            if args.set_color:
                operation_name = "color-table update"
                set_color(device, slot, tuple(color))
                print(f"Saved color in slot {slot}: #{color.hex()}")
                return 0
            if args.remap:
                operation_name = "key remap"
                remap_key(device, KEY_SLOTS[key], code)
                print(f"{key}: {action}")
                return 0
            if args.save_profile or args.backup:
                operation_name = "backup" if args.backup else "profile save"
                saved = backup(device) if args.backup else lighting_profile(read_config(device), device)
                path = args.backup or args.save_profile
                with path.open("x", encoding="utf-8") as output:
                    json.dump(saved, output, indent=2)
                    output.write("\n")
                print(f"Saved {'backup' if args.backup else 'lighting profile'} to {path}")
                return 0
            operation_name = "configuration read"
            config = wireless.read_config(device) if cableless else read_config(device)
            if args.music_pulse:
                operation_name = "music audio"
                music_pulse(device, config)
                return 0
            elif args.music_mode:
                operation_name = "music audio"
                music_mode(
                    device, config, args.music_mode, music_color, args.music_brightness or 4, args.music_gentle,
                    args.show_frames,
                )
                return 0
            elif args.read_config:
                try:
                    charge = wireless.read_battery(device) if cableless else read_battery(device)
                    print(f"Battery: {charge['level']}%, {charge['status'] or 'charging state unknown'}")
                except (OSError, ValueError) as error:
                    print(f"Battery: unknown ({error})")
            elif profile is not None:
                operation_name = "profile load"
                config = apply_profile(device, config, profile)
            elif saved_backup is not None:
                operation_name = "restore"
                config = restore_backup(device, config, saved_backup)
                print("Restored settings, key colors and the key map.")
            elif side_write:
                operation_name = "side-light update"
                config = update_side_light(device, config, **side, write=wireless.write_config if cableless else None)
            elif device_write:
                operation_name = "sleep or debounce update"
                config = update_device(
                    device, config, args.set_sleep, args.set_debounce, wireless.write_config if cableless else None
                )
            elif writes:
                operation_name = "lighting update"
                config = update_lighting(
                    device, config, args.set_brightness, args.set_speed, args.set_effect,
                    wireless.write_config if cableless else None, effect_color,
                )
    except (OSError, ValueError) as error:
        print(f"{node}: {operation_name} failed: {error}")
        return 1
    print(f"Configuration: {config.hex(' ')}")
    print(describe_lighting(config))
    print(describe_side_light(config))
    print(describe_device(config))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
