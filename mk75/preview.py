#!/usr/bin/env python3
"""Preview music modes without the keyboard: numbers in the terminal, pictures as PNG."""

import argparse
import array
import math
import random
import struct
import subprocess
import zlib
from pathlib import Path

from . import music
from .cli import FRAME_GAP, KEY_SLOTS

WIDTH, HEIGHT, SHOTS = 640, 270, 6


def test_tone(seconds):
    """A bass beat twice a second under a slow rising sweep."""
    phase = 0.0
    samples = []
    for i in range(seconds * music.RATE):
        time = i / music.RATE
        phase += 2 * math.pi * (200 + 4000 * (time / seconds) ** 2) / music.RATE
        beat = max(0.0, 1 - (time % 0.5) * 4)
        samples.append(int(14000 * beat * math.sin(2 * math.pi * 80 * time) + 3000 * math.sin(phase)))
    return samples


def live_audio(seconds):
    sink = subprocess.run(["pactl", "get-default-sink"], check=True, capture_output=True, text=True)
    process = subprocess.Popen(
        ["parec", f"--device={sink.stdout.strip()}.monitor", "--format=s16le",
         f"--rate={music.RATE}", "--channels=2", "--latency-msec=20"], stdout=subprocess.PIPE)
    try:
        return array.array("h", process.stdout.read(seconds * music.RATE * 4))[::2]
    finally:
        process.terminate()
        process.wait()


def run(number, samples, *style):
    """Return what the keyboard shows after each 20 ms tick, with the same send limit as music_mode."""
    mode = music.MODES[number](KEY_SLOTS, random.Random(1))
    mode.style(*style)
    frames, current, pending, waited = [], bytes(378), None, FRAME_GAP
    for start in range(0, len(samples) - music.TICK + 1, music.TICK):
        pending = mode.tick(samples[start:start + music.TICK]) or pending
        waited += music.TICK / music.RATE
        if pending and waited >= FRAME_GAP - 1e-9:
            current, pending, waited = pending, None, 0.0
        frames.append(current)
    return frames


def summary(frames):
    """Share of lit keys per keyboard row, top row first, and how often the picture changes."""
    rows = [
        sum(any(f[slot * 3:slot * 3 + 3]) for f in frames for slot in row) / (len(row) * len(frames))
        for row in music.rows()
    ]
    changes = sum(a != b for a, b in zip(frames, frames[1:])) / (len(frames) * 0.02)
    return rows, changes


def picture(frame):
    pixels = bytearray([60]) * (WIDTH * HEIGHT * 3)
    for slot, (left, top, right, bottom) in music.RECTS.items():
        line = frame[slot * 3:slot * 3 + 3] * (right - left)
        for y in range(top, bottom):
            pixels[(y * WIDTH + left) * 3:(y * WIDTH + right) * 3] = line
    return bytes(pixels)


def write_png(path, width, pixels):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    stride = width * 3
    lines = b"".join(b"\0" + pixels[i:i + stride] for i in range(0, len(pixels), stride))
    header = struct.pack(">IIBBBBB", width, len(pixels) // stride, 8, 2, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                     + chunk(b"IDAT", zlib.compress(lines)) + chunk(b"IEND", b""))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("modes", type=int, nargs="*", choices=[*music.MODES, []], help="default: all")
    parser.add_argument("--live", action="store_true", help="use desktop audio, not the test tone")
    parser.add_argument("--seconds", type=int, default=6)
    parser.add_argument("--out", type=Path, default=Path("preview"))
    args = parser.parse_args(argv)
    samples = (live_audio if args.live else test_tone)(args.seconds)
    args.out.mkdir(exist_ok=True)
    print(f"audio peak {max(map(abs, samples))} of 32767")
    print("mode  lit % per row, top to bottom   changes/s  picture")
    for number in args.modes or music.MODES:
        frames = run(number, samples)
        rows, changes = summary(frames)
        path = args.out / f"mode{number}.png"
        step = len(frames) // SHOTS
        write_png(path, WIDTH, b"".join(map(picture, frames[step - 1::step][:SHOTS])))
        print(f"{number:4}  {' '.join(f'{share:3.0%}' for share in rows):30} {changes:9.1f}  {path}")


if __name__ == "__main__":
    main()
