#!/usr/bin/env python3
"""Locate the wired MK75's vendor HID interface and optionally read its configuration."""

import argparse
import fcntl
import os
import time
from pathlib import Path

CONFIG_HEADER = bytes.fromhex("00 00 01 00 80 00")
SET_FEATURE = 0xC2084806
GET_FEATURE = 0xC2084807
EFFECT_MODES = {effect: int(effect == 18) for effect in range(1, 19)}
BRIGHTNESS_EFFECTS = tuple(effect for effect in EFFECT_MODES if effect not in (4, 7))
SPEED_EFFECTS = BRIGHTNESS_EFFECTS[1:]


def read_config(device):
    report_size = 520
    request = bytearray(report_size)
    request[:8] = b"\x06\x84" + CONFIG_HEADER
    response = bytearray(report_size)
    response[0] = request[0]

    fcntl.ioctl(device, SET_FEATURE, request)
    time.sleep(0.1)
    length = fcntl.ioctl(device, GET_FEATURE, response)

    config = response[8:136]
    if length < 136 or response[:2] != request[:2] or config[-2:] != b"\x5a\xa5":
        raise ValueError(f"Unexpected configuration reply ({length} bytes)")
    return config


def update_lighting(device, config, brightness, speed, effect=None):
    updated = bytearray(config)
    active = config[10]
    if config[9] != EFFECT_MODES.get(active):
        raise ValueError("The active lighting mode has not been verified")
    if effect is not None:
        updated[9:11] = bytes((EFFECT_MODES[effect], effect))
    else:
        offset = 0x3A + 2 * (active - 1)
        if brightness is not None:
            if active not in BRIGHTNESS_EFFECTS:
                raise ValueError(f"Brightness control has not been verified for effect {active}")
            if config[offset] > 4:
                raise ValueError("Current brightness is outside the MK75 range")
            updated[offset] = brightness
        if speed is not None:
            if active not in SPEED_EFFECTS:
                raise ValueError(f"Speed control has not been verified for effect {active}")
            if config[offset + 1] >> 4 > 4:
                raise ValueError("Current speed is outside the MK75 range")
            updated[offset + 1] = (speed << 4) | (updated[offset + 1] & 0x0F)
    if updated == config:
        return config

    request = bytearray(520)
    request[:136] = b"\x06\x04" + CONFIG_HEADER + updated
    fcntl.ioctl(device, SET_FEATURE, request)
    time.sleep(0.5)
    result = read_config(device)
    if result != updated:
        raise ValueError("Configuration readback differs from the requested lighting update")
    return result


def describe_lighting(config):
    effect = config[10]
    offset = 0x3A + 2 * (effect - 1)
    # The first 19 entries are serialized by the Windows lighting code.
    if 1 <= effect <= 19 and config[offset] <= 4:
        verified = config[9] == EFFECT_MODES.get(effect)
        label = "brightness" if verified and effect in BRIGHTNESS_EFFECTS else "candidate brightness"
        description = f"Effect {effect}: {label} {config[offset]} (offset 0x{offset:02x})"
        if verified and effect in SPEED_EFFECTS:
            description += f", speed {config[offset + 1] >> 4}"
        return description
    return f"Effect {effect}: brightness layout unverified"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--read-config", action="store_true", help="query configuration and print the validated block")
    operation.add_argument("--set-brightness", type=int, choices=range(5), metavar="0–4")
    operation.add_argument("--set-speed", type=int, choices=range(5), metavar="0–4")
    operation.add_argument("--set-effect", type=int, choices=EFFECT_MODES)
    parser.add_argument("--device", type=Path, help="wired HID device path, required for writes")
    args = parser.parse_args()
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
    if args.read_config or change_lighting:
        if change_lighting and args.device is None:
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
