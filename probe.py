#!/usr/bin/env python3
"""Locate the wired MK75's vendor HID interface and optionally read its configuration."""

import argparse
import fcntl
import os
from pathlib import Path

from protocol import (
    EFFECT_MODES, describe_lighting, read_colors, read_config, read_key_map, set_color,
    update_lighting,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--read-config", action="store_true", help="query configuration and print the validated block")
    operation.add_argument("--read-key-map", action="store_true", help="show populated matrix slots and raw key entries")
    operation.add_argument("--read-colors", action="store_true", help="show saved RGB values by slot")
    operation.add_argument("--set-color", nargs=2, metavar=("SLOT", "RRGGBB"), help="set one saved color in effect 4")
    operation.add_argument("--set-brightness", type=int, choices=range(5), metavar="0–4")
    operation.add_argument("--set-speed", type=int, choices=range(5), metavar="0–4")
    operation.add_argument("--set-effect", type=int, choices=EFFECT_MODES)
    parser.add_argument("--device", type=Path, help="wired HID device path, required for writes")
    args = parser.parse_args()
    if args.set_color:
        slot_text, color_text = args.set_color
        try:
            slot = int(slot_text)
            color = bytes.fromhex(color_text)
        except ValueError:
            parser.error("--set-color requires a decimal slot and six RGB hex digits")
        if not 0 <= slot < 128 or len(color_text) != 6 or len(color) != 3:
            parser.error("--set-color requires slot 0–127 and six RGB hex digits")
    matches = []
    for entry in sorted(Path("/sys/class/hidraw").glob("hidraw*")):
        device = entry / "device"
        try:
            properties = dict(
                line.split("=", 1) for line in (device / "uevent").read_text().splitlines()
            )
            if properties.get("HID_ID") != "0003:0000258A:0000010C":
                continue
            interface = device.resolve().parent
            if (interface / "bInterfaceNumber").read_text().strip() != "01":
                continue
        except FileNotFoundError:
            # A device can disappear while sysfs is being read.
            continue

        node = Path("/dev") / entry.name
        matches.append(node)
        print(f"{properties['HID_NAME']} (258a:010c), USB interface 01")
        print(f"Device node: {node}")
        if not node.exists():
            print("The device node is absent in this environment.")
        elif not os.access(node, os.R_OK | os.W_OK):
            print("The current user lacks read/write access.")
        else:
            print("Read/write permissions are available.")

    if not matches:
        print("No matching wired HID interface found.")
        return 1
    change_lighting = any(value is not None for value in (args.set_brightness, args.set_speed, args.set_effect))
    if args.read_config or args.read_key_map or args.read_colors or args.set_color or change_lighting:
        if (change_lighting or args.set_color) and args.device is None:
            parser.error("writes require --device with the path of your MK75")
        if args.device is not None:
            matches = [node for node in matches if node == args.device]
            if not matches:
                parser.error("--device must match a detected wired configuration interface")
        if len(matches) != 1:
            print("Select one matching keyboard with --device.")
            return 1
        try:
            with matches[0].open("r+b", buffering=0) as device:
                fcntl.flock(device, fcntl.LOCK_EX)
                if args.read_key_map:
                    for index, entry in read_key_map(device).items():
                        print(f"{index:3}  {entry.hex(' ')}")
                    return 0
                if args.read_colors:
                    for index, rgb in enumerate(read_colors(device)):
                        print(f"{index:3}  #{bytes(rgb).hex()}")
                    return 0
                if args.set_color:
                    set_color(device, slot, tuple(color))
                    print(f"Saved slot {slot}: #{color.hex()}")
                    return 0
                config = read_config(device)
                if change_lighting:
                    config = update_lighting(device, config, args.set_brightness, args.set_speed, args.set_effect)
        except (OSError, ValueError) as error:
            print(f"Configuration operation failed: {error}")
            return 1
        print(f"Configuration: {config.hex(' ')}")
        print(describe_lighting(config))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
