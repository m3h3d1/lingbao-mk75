"""Locate the MK75's vendor HID interface and manage its lighting."""

import argparse
import fcntl
import json
import os
import re
import sys
from pathlib import Path

from . import __version__, wireless
from .cable import (
    BRIGHTNESS_EFFECTS, COLOR_SLOTS, EFFECT_COLORS, EFFECT_MODES, SIDE_COLORS, SIDE_MODES,
    SLEEP_SECONDS, SPEED_EFFECTS, apply_profile, backup, describe_device, describe_lighting, describe_side_light,
    lighting_profile, read_battery, read_colors, read_config, read_key_map, remap_key, restore_backup, set_color, update_device,
    update_lighting, update_side_light, validate_backup, validate_profile,
)
from .device import EFFECT_NAMES, KEY_CODES, KEY_SLOTS, WIRELESS_NAMES, confirm, confirmed, discover_devices, select_device
from .music import MODES, NAMES
from .player import music_mode, music_pulse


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


def confirm_model(name):
    if confirmed(name):
        return True
    print("Other keyboards share the MK75's USB IDs, and changing one of those could break its settings.")
    if not sys.stdin.isatty():
        print("Run this once in a terminal to confirm that it is an MK75.")
        return False
    if input(f"Is {name} a LINGBAO MK75? [y/N] ").strip().lower() not in ("y", "yes"):
        print("Nothing was changed.")
        return False
    confirm(name)
    return True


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
    parser.add_argument("--version", action="version", version=f"mk75 {__version__}")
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

    cableless = any((node, name) in matches for name in WIRELESS_NAMES)
    if cableless and not (args.read_config or side_write or device_write or effect_color is not None or any(
        value is not None for value in (args.set_effect, args.set_brightness, args.set_speed)
    )):
        print("Without the cable only --read-config, main lighting, side lights, sleep and debounce work. "
              "Connect the USB cable for this.")
        return 1

    if writes and not confirm_model(dict(matches)[node]):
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
