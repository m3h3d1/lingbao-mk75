"""Serve a local web page that controls the MK75."""

import argparse
import contextlib
import functools
import hmac
import json
import re
import secrets
import signal
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import preview, wireless
from .cable import (
    BRIGHTNESS_EFFECTS, COLOR_EFFECTS, COLOR_SLOTS, CUSTOM_EFFECT, EFFECT_COLORS, EFFECT_MODES, SIDE_FIELDS,
    SIDE_MODES, SLEEP, SLEEP_SECONDS, SPEED_EFFECTS, apply_profile, backup, lighting_profile, read_battery, read_colors,
    read_config, read_key_map, restore_backup, update_device, update_lighting, update_side_light, validate_profile,
)
from .device import BLUETOOTH_NAME, EFFECT_NAMES, KEY_SLOTS, RECEIVER_NAME, confirm, confirmed, select_device
from .hid import discover_devices, open_device
from .music import MODES, NAMES, RECTS

PORT = 8075
HERE = Path(__file__).resolve().parent
PROFILES = Path.home() / ".config/lingbao-mk75/profiles"
LINKS = {BLUETOOTH_NAME: "bluetooth", RECEIVER_NAME: "receiver"}

HIDDEN_EFFECTS = {6, 9, 14, 18}  # LedMask in the Windows app hides these for the MK75

PAGE_DATA = {
    "effects": [
        {"id": effect, "name": EFFECT_NAMES[effect], "brightness": effect in BRIGHTNESS_EFFECTS,
         "speed": effect in SPEED_EFFECTS, "color": effect in COLOR_EFFECTS}
        for effect in EFFECT_MODES if effect not in HIDDEN_EFFECTS
    ],
    "colors": EFFECT_COLORS,
    "sideModes": SIDE_MODES,
    "sleep": SLEEP_SECONDS,
    "music": NAMES,
    "keys": [{"slot": slot, "name": name, "rect": RECTS[slot]} for name, slot in KEY_SLOTS.items()],
}


def only(data, *names):
    if not data or data.keys() - set(names):
        raise ValueError(f"Expected only: {', '.join(names)}")
    return data


def music_options(data):
    only(data, "mode", "color", "brightness", "gentle")
    mode, color = data.get("mode"), data.get("color")
    brightness, gentle = data.get("brightness", 4), data.get("gentle", False)
    if type(mode) is not int or mode not in MODES or type(brightness) is not int or not 1 <= brightness <= 4:
        raise ValueError("Expected music mode 1-10 and brightness 1-4")
    if type(gentle) is not bool or color is not None and not (
        isinstance(color, str) and re.fullmatch(r"[0-9a-fA-F]{6}", color)
    ):
        raise ValueError("Expected a six-digit color and gentle on or off")
    return mode, color, brightness, gentle


@functools.lru_cache
def music_preview(mode, color, brightness, gentle):
    """Frames 60 ms apart of a music mode reacting to a test sound."""
    frames = preview.run(mode, preview.test_tone(4), color and tuple(bytes.fromhex(color)), brightness, gentle)
    return {"frames": [frame.hex() for frame in frames[::3]]}


def paint_wirelessly(device, painted):
    table = bytearray(wireless.read_colors(device))
    for slot, color in painted.items():
        if not isinstance(color, str) or not re.fullmatch(r"[0-9a-fA-F]{6}", color):
            raise ValueError("Expected six-digit colors")
        table[int(slot)::COLOR_SLOTS] = bytes.fromhex(color)
    wireless.write_colors(device, bytes(table))


class Keyboard:
    def __init__(self, device=None):
        self.device = device
        self.name = None
        self.lock = threading.Lock()
        self.last = None
        self.battery = None
        self.music = None
        self.mode = None
        self.reader = None
        self.frame = None
        self.output = ""
        self.hint = None
        self.remembered = {}
        self.unchecked = False
        self.checker = None
        self.hurry = threading.Event()
        self.warning = None

    @contextlib.contextmanager
    def open(self):
        matches = discover_devices()
        node = select_device(matches, self.device)
        with open_device(node, patience=2) as device:
            self.name = dict(matches)[node]
            yield device, LINKS.get(self.name, "cable")

    def read(self, device, link):
        if link == "cable" or not device.lossy:
            return read_config(device) if link == "cable" else wireless.read_config(device)
        config = wireless.read_config(device, self.remembered.get(device.identity))
        self.remembered = {device.identity: config}
        return config

    def write_lossy(self, device, updated):
        """Check the changed settings now and leave the slow full check to check_rest()."""
        (before,), self.remembered = self.remembered.values(), {}
        changed = {i // wireless.CHUNK for i, (old, new) in enumerate(zip(before, updated)) if old != new}
        wireless.write_config(device, updated, changed)
        self.remembered = {device.identity: bytes(updated)}
        self.unchecked = True
        return bytes(updated)

    def check_later(self):
        if self.unchecked and not self.checking():
            self.checker = threading.Thread(target=self.check_rest, daemon=True)
            self.checker.start()

    def checking(self):
        return self.checker is not None and self.checker.is_alive()

    def check_rest(self):
        try:
            with self.lock, self.open() as (device, _link):
                if known := device.lossy and self.remembered.get(device.identity):
                    config = wireless.read_config(device, known, wireless.ALL_PARTS, stop=self.hurry.is_set)
                    if config is None:
                        return
                    if config != known:
                        self.remembered = {}
                        self.warning = "Some settings differ from what was saved. Check your lighting"
                self.unchecked = False
        except (OSError, ValueError) as error:
            self.remembered, self.unchecked = {}, False
            self.warning = f"The last change could not be fully checked: {error}"

    def check_battery(self, device, link):
        try:
            self.battery = read_battery(device) if link == "cable" else wireless.read_battery(device)
        except (OSError, ValueError):
            self.battery = None

    def describe(self, device, link, config):
        effect = config[10]
        offset = 0x3A + 2 * (effect - 1)
        colors = None
        if link == "cable":
            table = read_colors(device)
            colors = {str(slot): bytes(table[slot]).hex() for slot in KEY_SLOTS.values()}
        elif link == "receiver":
            table = wireless.read_colors(device)
            colors = {str(slot): table[slot::COLOR_SLOTS].hex() for slot in KEY_SLOTS.values()}
        self.last = {
            "link": link,
            "name": self.name,
            "confirmed": confirmed(self.name),
            "battery": self.battery,
            "sleep": config[SLEEP] * 30 if config[SLEEP] * 30 in SLEEP_SECONDS else None,
            "profiles": sorted((path.stem for path in PROFILES.glob("*.json")), key=str.lower),
            "effect": effect,
            "brightness": config[offset] if effect in BRIGHTNESS_EFFECTS else None,
            "speed": config[offset + 1] >> 4 if effect in SPEED_EFFECTS else None,
            "color": config[offset + 1] & 0x0F if effect in COLOR_EFFECTS else None,
            "side": {name: config[place] for name, (place, _) in SIDE_FIELDS.items()},
            "colors": colors,
            "music": None,
        }
        return self.last

    def state(self):
        if self.checking():
            return {**self.last, "checking": True}
        with self.lock:
            if self.music and self.music.poll() is None:
                return {**self.last, "music": self.mode, "notice": self.hint}
            notice, self.warning = self.warning, None
            if self.music:
                self.stop_music()
                notice = f"Music stopped. {self.output}".strip()
            with self.open() as (device, link):
                config = self.read(device, link)
                self.check_battery(device, link)
                return {**self.describe(device, link, config), "notice": notice}

    def confirm(self, data):
        with self.lock:
            with self.open():
                if data != {"name": self.name}:
                    raise ValueError("Another keyboard is connected now. Reload the page")
                if not confirmed(self.name):
                    confirm(self.name)
        return self.state()

    def check_confirmed(self):
        if not confirmed(self.name):
            raise ValueError("First confirm that this keyboard is an MK75. Reload the page")

    def change(self, action):
        self.hurry.set()
        with self.lock:
            self.hurry.clear()
            self.stop_music()
            try:
                with self.open() as (device, link):
                    self.check_confirmed()
                    config = self.read(device, link)
                    write = None if link == "cable" else self.write_lossy if device.lossy else wireless.write_config
                    state = self.describe(device, link, action(device, link, config, write))
            finally:
                self.check_later()
            return {**state, "checking": self.unchecked}

    def set_lighting(self, data):
        only(data, "effect", "brightness", "speed", "color")

        def action(device, link, config, write):
            return update_lighting(
                device, config, data.get("brightness"), data.get("speed"), data.get("effect"), write, data.get("color")
            )
        return self.change(action)

    def set_side(self, data):
        only(data, *SIDE_FIELDS)
        return self.change(lambda device, link, config, write: update_side_light(device, config, **data, write=write))

    def set_colors(self, data):
        painted = only(data, "colors").get("colors")
        if not isinstance(painted, dict) or painted.keys() - {str(slot) for slot in KEY_SLOTS.values()}:
            raise ValueError("Expected colors by key slot")

        def action(device, link, config, write):
            if link == "bluetooth":
                raise ValueError("Connect the cable or the 2.4 GHz receiver to change key colors")
            if link == "receiver":
                paint_wirelessly(device, painted)
                return update_lighting(device, config, None, None, CUSTOM_EFFECT, write)
            table = read_colors(device)
            colors = {str(slot): bytes(table[slot]).hex() for slot in read_key_map(device) if slot < COLOR_SLOTS}
            if painted.keys() - colors.keys():
                raise ValueError("A painted key is turned off. Set it back to default first")
            return apply_profile(device, config, {"version": 1, "effect": CUSTOM_EFFECT, "colors": colors | painted})
        return self.change(action)

    def set_sleep(self, data):
        seconds = only(data, "seconds").get("seconds")
        if type(seconds) is not int:
            raise ValueError("Expected a sleep time in seconds")
        return self.change(lambda device, link, config, write: update_device(device, config, seconds, write=write))

    def set_profile(self, data):
        only(data, "save", "load", "delete")
        (task, name), *more = data.items()
        if more or not isinstance(name, str) or not re.fullmatch(r"[\w-][\w -]{0,38}[\w-]|[\w-]", name):
            raise ValueError("Use letters, numbers, spaces and dashes for the name, up to 40")
        path = PROFILES / f"{name}.json"
        if task != "save" and not path.exists():
            raise ValueError(f"There is no profile called {name}")

        def action(device, link, config, write):
            if task == "delete":
                path.unlink()
            elif task == "load":
                return self.load_profile(json.loads(path.read_text(encoding="utf-8")), device, link, config, write)
            else:
                if path.exists():
                    raise ValueError(f"{name} already exists. Choose another name or delete it first")
                if link != "cable" and config[10] == CUSTOM_EFFECT:
                    raise ValueError("Connect the cable to save key colors in a profile")
                profile = lighting_profile(config, device)
                PROFILES.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(profile, indent=2) + "\n", encoding="utf-8")
            return config
        return self.change(action)

    def load_profile(self, profile, device, link, config, write):
        if link == "cable":
            return apply_profile(device, config, profile)
        validate_profile(profile)
        if profile["effect"] == CUSTOM_EFFECT:
            if link == "bluetooth":
                raise ValueError("Connect the cable or the 2.4 GHz receiver to load key colors")
            paint_wirelessly(device, profile["colors"])
        config = update_lighting(
            device, config, profile.get("brightness"), profile.get("speed"), profile["effect"], write, profile.get("color")
        )
        return update_side_light(device, config, **profile["side"], write=write) if "side" in profile else config

    def backup(self, _data):
        with self.lock:
            self.stop_music()
            with self.open() as (device, link):
                if link != "cable":
                    raise ValueError("Connect the cable to make a backup")
                return backup(device)

    def restore(self, data):
        def action(device, link, config, write):
            if link != "cable":
                raise ValueError("Connect the cable to restore a backup")
            return restore_backup(device, config, data)
        return self.change(action)

    def set_music(self, data):
        if data == {"mode": None}:
            return self.change(lambda device, link, config, write: config)
        mode, color, brightness, gentle = music_options(data)
        with self.lock:
            self.stop_music()
            with self.open() as (device, link):
                if link != "cable":
                    raise ValueError("Connect the cable for music")
                self.check_confirmed()
                self.describe(device, link, self.read(device, link))
                node = device.name
            command = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, str(HERE.parent / "probe.py")]
            command += ["--device", str(node), "--music-mode", str(mode), "--music-brightness", str(brightness), "--show-frames"]
            if color:
                command += ["--music-color", color]
            if gentle:
                command.append("--music-gentle")
            # Its own session keeps the terminal's Ctrl+C from reaching it twice.
            self.music = subprocess.Popen(
                command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True
            )
            self.mode, self.frame, self.output, self.hint = mode, None, "", None
            self.reader = threading.Thread(target=self.follow, args=(self.music.stdout,), daemon=True)
            self.reader.start()
            return {**self.last, "music": mode}

    def follow(self, output):
        with output:
            for line in output:
                if line.startswith("frame "):
                    self.frame = line.split()[1]
                    if self.frame.strip("0"):
                        self.hint = None
                elif line.startswith("Hint: "):
                    self.hint = line.removeprefix("Hint: ").strip()
                elif line.strip():
                    self.output = line.strip()

    def stop_music(self):
        if self.music:
            if self.music.poll() is None:
                self.music.send_signal(signal.SIGINT)
            try:
                self.music.wait(timeout=10)
            except subprocess.TimeoutExpired:
                raise ValueError("Music did not stop") from None
            self.reader.join()
            self.music = self.frame = None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def reply(self, status, content, kind="application/json"):
        body = content.encode() if isinstance(content, str) else json.dumps(content).encode()
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", (
            "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; "
            "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
        ))
        try:
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # the browser stopped waiting, for example on a reload

    def refused(self, needs_token):
        # The host check stops other sites that point their own name at 127.0.0.1.
        port = self.server.server_address[1]
        token = self.headers.get("X-Token", "").encode()
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            self.reply(403, {"error": "Wrong address"})
        elif needs_token and not hmac.compare_digest(token, self.server.token.encode()):
            self.reply(403, {"error": "This page is out of date. Reload it"})
        else:
            return False
        return True

    def answer(self, action, *args):
        try:
            result = 200, action(*args)
        except PermissionError:
            result = 400, {"error": "No access to the keyboard. Install the access rule from the README, then reconnect"}
        except (OSError, ValueError) as error:
            result = 400, {"error": str(error)}
        self.reply(*result)

    def do_GET(self):
        if self.refused(self.path != "/"):
            return
        if self.path == "/":
            data = json.dumps({**PAGE_DATA, "token": self.server.token}).replace("<", "\\u003c")
            self.reply(200, (HERE / "page.html").read_text(encoding="utf-8").replace("/*DATA*/null", data), "text/html")
        elif self.path == "/api/state":
            self.answer(self.server.keyboard.state)
        elif self.path == "/api/frame":
            self.reply(200, {"frame": self.server.keyboard.frame})
        else:
            self.reply(404, {"error": "Not found"})

    def do_POST(self):
        if self.refused(True):
            return
        keyboard = self.server.keyboard
        action = {
            "/api/confirm": keyboard.confirm, "/api/lighting": keyboard.set_lighting, "/api/side": keyboard.set_side,
            "/api/colors": keyboard.set_colors, "/api/music": keyboard.set_music,
            "/api/sleep": keyboard.set_sleep, "/api/profile": keyboard.set_profile,
            "/api/backup": keyboard.backup, "/api/restore": keyboard.restore,
            "/api/preview": lambda data: music_preview(*music_options(data)),
        }.get(self.path)
        if action is None:
            self.reply(404, {"error": "Not found"})
            return
        try:
            size = int(self.headers.get("Content-Length", ""))
            if not 0 < size <= 20000:
                raise ValueError
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            self.close_connection = True
            self.reply(400, {"error": "Unreadable request"})
            return
        self.answer(action, data)


def make_server(keyboard, port=PORT):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.keyboard = keyboard
    server.token = secrets.token_urlsafe(24)
    return server


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", type=Path, help="device path, needed only when several are connected")
    parser.add_argument("--no-browser", action="store_true", help="do not open the page")
    args = parser.parse_args(argv)
    url = f"http://127.0.0.1:{PORT}"
    try:
        server = make_server(Keyboard(args.device))
    except OSError as error:
        print(f"Cannot start on {url}: {error}. It may already be running.")
        return 1

    def stop(*_args):
        raise KeyboardInterrupt

    signals = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
    for number in signals:
        signal.signal(number, stop)
    print(f"MK75 page: {url}  (Ctrl+C to stop)", flush=True)
    try:
        if not args.no_browser:
            webbrowser.open(url)
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for number in signals:
            signal.signal(number, signal.SIG_IGN)
        with server.keyboard.lock:
            server.keyboard.stop_music()
    return 0
