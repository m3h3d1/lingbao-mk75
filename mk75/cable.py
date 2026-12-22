"""Wired MK75 HID reports and lighting configuration."""

import fcntl
import re
import time

CONFIG_HEADER = bytes.fromhex("00 00 01 00 80 00")
SET_FEATURE = 0xC2084806
GET_FEATURE = 0xC2084807
EFFECT_MODES = {effect: int(effect == 18) for effect in range(19)}
OFF, CUSTOM_EFFECT = 0, 21
EFFECT_MODES[CUSTOM_EFFECT] = 1
COLOR_SLOTS = 126
KEY_LAYERS = 4
CONNECTION = 0x0E  # 0 cable, 1 receiver, 2 Bluetooth
BRIGHTNESS_EFFECTS = tuple(effect for effect in EFFECT_MODES if effect not in (OFF, CUSTOM_EFFECT))
SPEED_EFFECTS = BRIGHTNESS_EFFECTS[1:]
COLOR_EFFECTS = tuple(effect for effect in BRIGHTNESS_EFFECTS if effect not in (3, 15, 16, 17))


def query_report(device, header):
    report_size = 520
    request = bytearray(report_size)
    request[:8] = header
    response = bytearray(report_size)
    response[0] = request[0]

    fcntl.ioctl(device, SET_FEATURE, request)
    time.sleep(0.1)
    length = fcntl.ioctl(device, GET_FEATURE, response)
    return response, length


def read_config(device):
    header = b"\x06\x84" + CONFIG_HEADER
    response, length = query_report(device, header)
    config = response[8:136]
    if length < 136 or response[:8] != header or config[-2:] != b"\x5a\xa5":
        raise ValueError(f"Unexpected configuration reply ({length} bytes)")
    return config


def battery(data):
    level, status = data[:2]
    if level > 100:
        raise ValueError("Unexpected battery reply")
    return {"level": level, "status": {0x01: "on battery", 0x10: "charging", 0x11: "fully charged"}.get(status)}


def read_battery(device):
    header = bytes.fromhex("06 87 02 00 01 00 02 00")
    response, length = query_report(device, header)
    if length < 10 or response[:8] != header:
        raise ValueError(f"Unexpected battery reply ({length} bytes)")
    return battery(response[8:10])


def read_key_layer(device, layer):
    header = bytes((0x06, 0x83, layer, 0, 1, 0, 0, 2))
    response, length = query_report(device, header)
    if length != len(response) or response[:8] != header or response[-2:] != b"\x5a\xa5":
        raise ValueError(f"Unexpected key-map reply ({length} bytes)")
    return response[8:]


def write_key_layer(device, layer, data):
    report = bytearray((0x06, 0x03, layer, 0, 1, 0, 0, 2)) + data
    _write_verified(device, report, lambda d: read_key_layer(d, layer), data, f"Key layer {layer}", "--read-key-map")


def remap_key(device, slot, code):
    layer = read_key_layer(device, 0)
    updated = bytearray(layer)
    updated[slot * 4:slot * 4 + 4] = code
    if updated != layer:
        write_key_layer(device, 0, updated)


def read_key_map(device):
    layer = read_key_layer(device, 0)
    entries = {}
    for index in range(127):
        entry = layer[index * 4:4 + index * 4]
        if any(entry):
            entries[index] = bytes(entry)
    return entries


def _read_color_table(device):
    header = bytes.fromhex("06 86 00 00 01 00 80 01")
    response, length = query_report(device, header)
    if length < 392 or response[:8] != header:
        raise ValueError(f"Unexpected color-table reply ({length} bytes)")
    return bytearray(response[8:392])


def read_colors(device):
    table = _read_color_table(device)
    return tuple(zip(table[:126], table[126:252], table[252:378]))


def _write_verified(device, report, read_back, expected, label, command):
    try:
        fcntl.ioctl(device, SET_FEATURE, report)
        time.sleep(0.5)
        result = read_back(device)
    except (OSError, ValueError) as error:
        raise ValueError(
            f"Could not verify {label} write ({error}). Run {command} before retrying."
        ) from error
    if result != expected:
        raise ValueError(f"{label} readback differs from the requested update. Run {command} before retrying.")
    return result


def _write_colors(device, table):
    report = bytearray(520)
    report[:8] = bytes.fromhex("06 06 00 00 01 00 7a 01")
    report[8:386] = table[:378]
    _write_verified(device, report, _read_color_table, table, "Color table", "--read-colors")


def set_color(device, slot, rgb):
    if _active_effect(read_config(device)) not in (4, CUSTOM_EFFECT):
        raise ValueError("Select effect 21 to display custom colors or effect 4 to save only")
    if not 0 <= slot < COLOR_SLOTS or slot not in read_key_map(device):
        raise ValueError(f"Slot {slot} is absent from the keyboard matrix")
    table = _read_color_table(device)
    if table[slot:378:COLOR_SLOTS] != bytes(rgb):
        table[slot:378:COLOR_SLOTS] = bytes(rgb)
        _write_colors(device, table)


def _active_effect(config):
    active = config[10]
    if config[9] != EFFECT_MODES.get(active) or (active == CUSTOM_EFFECT and config[11] != 0x20):
        raise ValueError("The active lighting mode has not been verified")
    return active


def validate_profile(profile):
    if not isinstance(profile, dict) or any(type(v) is not int for k, v in profile.items() if k not in ("colors", "side")):
        raise ValueError("Expected a JSON object with integer settings")
    if profile.get("version") != 1:
        raise ValueError("Expected lighting profile version 1")
    effect = profile.get("effect")
    if effect not in EFFECT_MODES:
        raise ValueError("Expected an effect from 0 to 18 or 21")
    fields = {"version", "effect"}
    if effect in BRIGHTNESS_EFFECTS:
        fields.add("brightness")
    if effect in SPEED_EFFECTS:
        fields.add("speed")
    if effect in COLOR_EFFECTS and "color" in profile:  # older files have no color
        fields.add("color")
        if not 0 <= profile["color"] < len(EFFECT_COLORS):
            raise ValueError("Profile color must be between 0 and 7")
    if effect in (4, 7) and not profile.keys() & {"brightness", "speed"}:
        fields -= {"brightness", "speed"}  # files saved before these levels were supported
    if effect == CUSTOM_EFFECT:
        fields.add("colors")
        colors = profile.get("colors")
        if not isinstance(colors, dict) or not colors:
            raise ValueError("Custom profiles require colors by slot")
        for slot, color in colors.items():
            if not re.fullmatch(r"0|[1-9][0-9]{0,2}", slot) or int(slot) >= COLOR_SLOTS:
                raise ValueError(f"Invalid color slot {slot}")
            if not isinstance(color, str) or not re.fullmatch(r"[0-9a-fA-F]{6}", color):
                raise ValueError(f"Invalid RGB color for slot {slot}")
    if "side" in profile:
        fields.add("side")
        side = profile["side"]
        if not isinstance(side, dict) or side.keys() != SIDE_FIELDS.keys() or any(
            type(value) is not int or not 0 <= value <= (len(SIDE_COLORS) - 1 if name == "color" else SIDE_FIELDS[name][1])
            for name, value in side.items()
        ):
            raise ValueError("Profile side lights need mode, brightness and speed 0-4 and color 0-6")
    if profile.keys() != fields:
        raise ValueError(f"Effect {effect} requires exactly these fields: {', '.join(sorted(fields))}")
    for name in ("brightness", "speed"):
        if name in profile and not 0 <= profile[name] <= 4:
            raise ValueError(f"Profile {name} must be between 0 and 4")


def lighting_profile(config, device=None):
    effect = _active_effect(config)
    profile = {"version": 1, "effect": effect}
    offset = 0x3A + 2 * (effect - 1)
    if effect in BRIGHTNESS_EFFECTS:
        profile["brightness"] = config[offset]
    if effect in SPEED_EFFECTS:
        profile["speed"] = config[offset + 1] >> 4
    if effect in COLOR_EFFECTS and config[offset + 1] & 0x0F < len(EFFECT_COLORS):
        profile["color"] = config[offset + 1] & 0x0F
    if effect == CUSTOM_EFFECT:
        colors = read_colors(device)
        profile["colors"] = {str(i): bytes(colors[i]).hex() for i in read_key_map(device) if i < COLOR_SLOTS}
    side = {name: config[offset] for name, (offset, _) in SIDE_FIELDS.items()}
    if _side_values_known(config) and side["color"] < len(SIDE_COLORS):
        profile["side"] = side
    validate_profile(profile)
    return profile


def apply_profile(device, config, profile):
    validate_profile(profile)
    config = _apply_effect(device, config, profile)
    return update_side_light(device, config, **profile["side"]) if "side" in profile else config


def _apply_effect(device, config, profile):
    effect = profile["effect"]
    if effect != CUSTOM_EFFECT:
        return update_lighting(
            device, config, profile.get("brightness"), profile.get("speed"), effect, color=profile.get("color")
        )
    _active_effect(config)
    if config[11] != 0x20:
        raise ValueError("Only custom color group 0 has been verified")
    colors = profile["colors"]
    if colors.keys() != {str(i) for i in read_key_map(device) if i < COLOR_SLOTS}:
        raise ValueError("Profile slots do not match the keyboard matrix")
    original = _read_color_table(device)
    updated = bytearray(original)
    for slot, color in colors.items():
        updated[int(slot):378:COLOR_SLOTS] = bytes.fromhex(color)
    if updated == original:
        return update_lighting(device, config, None, None, effect)
    try:
        _write_colors(device, updated)
        return update_lighting(device, config, None, None, effect)
    except (OSError, ValueError, KeyboardInterrupt) as error:
        try:
            _write_colors(device, original)
            if read_config(device) != config:
                _write_config(device, config)
        except (OSError, ValueError) as restore_error:
            raise ValueError(f"Profile load failed ({error}). Restoration failed: {restore_error}") from error
        raise


def update_lighting(device, config, brightness, speed, effect=None, write=None, color=None):
    active = _active_effect(config)
    target = active if effect is None else effect
    if type(target) is not int or target not in EFFECT_MODES:
        raise ValueError("Expected an effect from 0 to 18 or 21")
    if target == CUSTOM_EFFECT and config[11] != 0x20:
        raise ValueError("Only custom color group 0 has been verified")
    updated = bytearray(config)
    updated[9:11] = bytes((EFFECT_MODES[target], target))
    offset = 0x3A + 2 * (target - 1)
    if brightness is not None:
        if target not in BRIGHTNESS_EFFECTS:
            raise ValueError(f"Brightness control has not been verified for effect {target}")
        if type(brightness) is not int or not 0 <= brightness <= 4 or config[offset] > 4:
            raise ValueError("Brightness is outside the MK75 range")
        updated[offset] = brightness
    if speed is not None:
        if target not in SPEED_EFFECTS:
            raise ValueError(f"Speed control has not been verified for effect {target}")
        if type(speed) is not int or not 0 <= speed <= 4 or config[offset + 1] >> 4 > 4:
            raise ValueError("Speed is outside the MK75 range")
        updated[offset + 1] = (speed << 4) | (config[offset + 1] & 0x0F)
    if color is not None:
        if target not in COLOR_EFFECTS:
            raise ValueError(f"Effect {target} has no color setting")
        if type(color) is not int or not 0 <= color < len(EFFECT_COLORS) or config[offset + 1] & 0x0F > 7:
            raise ValueError("Color is outside the MK75 range")
        updated[offset + 1] = (updated[offset + 1] & 0xF0) | color
    if updated == config:
        return config
    return (write or _write_config)(device, updated)


SIDE_MODES = ("off", "rainbow", "color changing", "steady", "breathing")
SIDE_COLORS = ("red", "green", "blue", "yellow", "purple", "cyan", "white")
EFFECT_COLORS = (*SIDE_COLORS, "rainbow")
SLEEP_SECONDS = (0, 30, 60, 90, 120, 180, 240, 300, 600, 900, 1200)
DEBOUNCE, SLEEP = 0x03, 0x18
# name: (offset, highest value the keyboard may report)
SIDE_FIELDS = {"mode": (0x12, 4), "color": (0x13, 7), "brightness": (0x14, 4), "speed": (0x15, 4)}


def _side_values_known(config):
    return all(config[offset] <= highest for offset, highest in SIDE_FIELDS.values())


def update_side_light(device, config, mode=None, color=None, brightness=None, speed=None, write=None):
    if not _side_values_known(config):
        raise ValueError("Side-light settings have unexpected values")
    updated = bytearray(config)
    for name, value in (("mode", mode), ("color", color), ("brightness", brightness), ("speed", speed)):
        if value is None:
            continue
        offset, highest = SIDE_FIELDS[name]
        if name == "color":
            highest = len(SIDE_COLORS) - 1  # 7 turns the lights off
        if type(value) is not int or not 0 <= value <= highest:
            raise ValueError(f"Side-light {name} must be between 0 and {highest}")
        updated[offset] = value
    if updated == config:
        return config
    return (write or _write_config)(device, updated)


def describe_side_light(config):
    if not _side_values_known(config):
        return "Side lights: layout unverified"
    mode, color, brightness, speed = (config[offset] for offset, _ in SIDE_FIELDS.values())
    name = SIDE_COLORS[color] if color < len(SIDE_COLORS) else color
    return f"Side lights: mode {mode} ({SIDE_MODES[mode]}), color {name}, brightness {brightness}, speed {speed}"


def _device_values_known(config):
    return config[DEBOUNCE] <= 4 and config[SLEEP] * 30 in SLEEP_SECONDS


def update_device(device, config, sleep=None, debounce=None, write=None):
    if not _device_values_known(config):
        raise ValueError("Sleep or debounce settings have unexpected values")
    updated = bytearray(config)
    if sleep is not None:
        if sleep not in SLEEP_SECONDS:
            raise ValueError("Unsupported sleep time")
        updated[SLEEP] = sleep // 30
    if debounce is not None:
        if type(debounce) is not int or not 1 <= debounce <= 5:
            raise ValueError("Debounce must be between 1 and 5")
        updated[DEBOUNCE] = debounce - 1
    if updated == config:
        return config
    return (write or _write_config)(device, updated)


def describe_device(config):
    if not _device_values_known(config):
        return "Sleep and debounce: layout unverified"
    sleep = f"after {config[SLEEP] * 30} seconds" if config[SLEEP] else "never"
    return f"Wireless sleep: {sleep}, debounce level {config[DEBOUNCE] + 1}"


def _write_config(device, updated):
    request = bytearray(520)
    request[:136] = b"\x06\x04" + CONFIG_HEADER + updated
    return _write_verified(device, request, read_config, updated, "Configuration", "--read-config")


def backup(device):
    data = {
        "backup": 1,
        "settings": read_config(device).hex(),
        "colors": _read_color_table(device).hex(),
        "key_map": [read_key_layer(device, layer).hex() for layer in range(KEY_LAYERS)],
    }
    validate_backup(data)
    return data


def validate_backup(data):
    if not isinstance(data, dict) or data.keys() != {"backup", "settings", "colors", "key_map"} or data["backup"] != 1:
        raise ValueError("Expected an MK75 backup file")
    layers = data["key_map"]
    if not isinstance(layers, list) or len(layers) != KEY_LAYERS:
        raise ValueError(f"Expected {KEY_LAYERS} key layers")
    for name, text, size in (
        ("settings", data["settings"], 128), ("colors", data["colors"], 384), *(("key map", layer, 512) for layer in layers)
    ):
        if not isinstance(text, str) or not re.fullmatch(rf"[0-9a-f]{{{size * 2}}}", text):
            raise ValueError(f"Backup {name} must be {size} bytes")
        if name != "colors" and not text.endswith("5aa5"):
            raise ValueError(f"Backup {name} has no end marker")
    settings = bytes.fromhex(data["settings"])
    _active_effect(settings)
    if settings[CONNECTION] != 0 or not _side_values_known(settings) or not _device_values_known(settings):
        raise ValueError("Backup settings have unexpected values")


def restore_backup(device, config, data):
    validate_backup(data)
    if config[CONNECTION] != 0:
        raise ValueError("The keyboard did not return cable settings")
    table = _read_color_table(device)
    updated = bytearray.fromhex(data["colors"])
    updated[378:] = table[378:]
    if updated != table:
        _write_colors(device, updated)
    settings = bytearray.fromhex(data["settings"])
    if settings != config:
        config = _write_config(device, settings)
    for layer, saved in enumerate(map(bytes.fromhex, data["key_map"])):
        if read_key_layer(device, layer) != saved:
            write_key_layer(device, layer, saved)
    return config


def describe_lighting(config):
    effect = config[10]
    if effect == OFF:
        return "Effect 0: off"
    if config[9:12] == b"\x01\x15\x20":
        return "Effect 21: custom colors"
    offset = 0x3A + 2 * (effect - 1)
    # The first 19 entries are serialized by the Windows lighting code.
    if 1 <= effect <= 19 and config[offset] <= 4:
        verified = config[9] == EFFECT_MODES.get(effect)
        label = "brightness" if verified and effect in BRIGHTNESS_EFFECTS else "candidate brightness"
        description = f"Effect {effect}: {label} {config[offset]} (offset 0x{offset:02x})"
        if verified and effect in SPEED_EFFECTS:
            description += f", speed {config[offset + 1] >> 4}"
        color = config[offset + 1] & 0x0F
        if verified and effect in COLOR_EFFECTS and color < len(EFFECT_COLORS):
            description += f", color {EFFECT_COLORS[color]}"
        return description
    return f"Effect {effect}: brightness layout unverified"
