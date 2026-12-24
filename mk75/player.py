"""Listen to desktop audio and send music frames to the keyboard."""

import array
import contextlib
import fcntl
import signal
import time

from . import audio
from .cable import read_config, update_lighting
from .device import KEY_SLOTS
from .music import MODES, RATE, TICK, frame

FRAME_GAP = 0.05


def send_frame(device, payload):
    report = bytearray(520)
    report[:8] = bytes.fromhex("06 08 00 00 01 00") + len(payload).to_bytes(2, "little")
    report[8:8 + len(payload)] = payload
    fcntl.ioctl(device, 0xC2084806, report)


@contextlib.contextmanager
def host_audio(device, config, off, rate, channels, size):
    """Capture desktop audio with the built-in effect off, then restore it."""
    source = audio.speaker_source()
    original_effect = config[10]
    try:
        update_lighting(device, config, None, None, 7)
        time.sleep(0.4)  # the firmware repaints after a config write
        with audio.capture(source, rate, channels, size) as read:
            yield read
    except KeyboardInterrupt:
        pass
    finally:
        handler = signal.signal(signal.SIGINT, signal.SIG_IGN)
        time.sleep(0.5)  # writing while Ctrl+C is still held stalls typing
        try:
            send_frame(device, off)
        finally:
            if original_effect != 7:
                update_lighting(device, read_config(device), None, None, original_effect)
            signal.signal(signal.SIGINT, handler)


def music_pulse(device, config):
    with host_audio(device, config, bytes((0, 0, 0, 1, 0)), 8000, 1, 800) as read:  # 50 ms per frame
        while True:
            samples = read()
            peak = max(
                (abs(int.from_bytes(samples[i:i + 2], "little", signed=True))
                 for i in range(0, len(samples) - 1, 2)),
                default=0,
            )
            send_frame(device, bytes((min(255, peak // 128), 0, 0, 1, 0)))


def music_mode(device, config, number, color=None, brightness=4, gentle=False, show=False):
    mode = MODES[number](KEY_SLOTS)
    mode.style(color, brightness, gentle)
    with host_audio(device, config, frame({}), RATE, 2, TICK * 4) as read:
        sent = 0.0
        pending = None
        while True:
            left = array.array("h", read())[::2]
            pending = mode.tick(left) or pending
            # Frames closer than 45 ms apart make the keyboard drop key presses.
            if pending and time.monotonic() - sent >= FRAME_GAP:
                send_frame(device, pending)
                if show:
                    print("frame", pending.hex(), flush=True)
                sent, pending = time.monotonic(), None
