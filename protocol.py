"""Wired MK75 HID reports and lighting configuration."""

import fcntl
import time

CONFIG_HEADER = bytes.fromhex("00 00 01 00 80 00")
SET_FEATURE = 0xC2084806
GET_FEATURE = 0xC2084807
EFFECT_MODES = {effect: int(effect == 18) for effect in range(1, 19)}
BRIGHTNESS_EFFECTS = tuple(effect for effect in EFFECT_MODES if effect not in (4, 7))
SPEED_EFFECTS = BRIGHTNESS_EFFECTS[1:]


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
    if length < 136 or response[:2] != header[:2] or config[-2:] != b"\x5a\xa5":
        raise ValueError(f"Unexpected configuration reply ({length} bytes)")
    return config


def read_key_map(device):
    header = bytes.fromhex("06 83 00 00 01 00 00 02")
    response, length = query_report(device, header)
    if length != len(response) or response[:8] != header or response[-2:] != b"\x5a\xa5":
        raise ValueError(f"Unexpected key-map reply ({length} bytes)")
    entries = {}
    for index in range(127):
        entry = response[8 + index * 4:12 + index * 4]
        if any(entry):
            entries[index] = bytes(entry)
    return entries


def read_colors(device):
    header = bytes.fromhex("06 86 00 00 01 00 80 01")
    response, length = query_report(device, header)
    if length < 392 or response[:8] != header:
        raise ValueError(f"Unexpected color-table reply ({length} bytes)")
    return tuple(zip(response[8:136], response[136:264], response[264:392]))


def set_color(device, slot, rgb):
    if read_config(device)[9:11] != b"\x00\x04":
        raise ValueError("Select Self-define (effect 4) before changing a saved color")
    if slot not in read_key_map(device):
        raise ValueError(f"Slot {slot} is absent from the keyboard matrix")

    colors = list(read_colors(device))
    if colors[slot] == rgb:
        return
    colors[slot] = rgb

    report = bytearray(520)
    report[:8] = bytes.fromhex("06 06 00 00 01 00 80 01")
    report[8:392] = bytes(value for channel in zip(*colors) for value in channel)
    fcntl.ioctl(device, SET_FEATURE, report)
    time.sleep(0.5)
    if read_colors(device) != tuple(colors):
        raise ValueError("Color table readback differs from the requested update")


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
