"""Listen to desktop audio and send music frames to the keyboard."""

import array
import contextlib
import fcntl
import shutil
import signal
import subprocess
import time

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
def host_audio(device, config, off, *options):
    """Capture desktop audio with the built-in effect off, then restore it."""
    if not (shutil.which("pactl") and shutil.which("parec")):
        raise ValueError("Music needs pactl and parec. Install pulseaudio-utils (libpulse on Arch)")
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
