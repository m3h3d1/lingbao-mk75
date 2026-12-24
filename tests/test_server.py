import contextlib
import http.client
import io
import json
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from mk75 import cable, server
from mk75.hid import linux, lock


class FakeKeyboard(server.Keyboard):
    """Keeps settings in memory so tests never reach a connected keyboard."""

    def __init__(self, link="cable"):
        super().__init__()
        self.link, self.lossy = link, False
        self.config = bytearray(128)
        self.config[9:12] = 0, 12, 0x20
        self.config[0x50:0x52] = 3, 0x33
        self.config[0x12:0x16] = 3, 2, 4, 4
        self.config[-2:] = b"\x5a\xa5"
        self.table = bytearray(384)
        self.layers = [bytes([layer]) * 510 + b"\x5a\xa5" for layer in range(4)]
        self.writes = []
        self.name, self.known = "Keyboard", ["Keyboard"]

    @contextlib.contextmanager
    def open(self):
        device = unittest.mock.Mock()
        device.name, device.lossy, device.identity = "/dev/fake", self.lossy, 1
        yield device, self.link

    def write(self, _device, updated):
        self.writes.append("settings")
        self.config = bytearray(updated)
        return updated

    def write_colors(self, _device, table):
        self.writes.append("colors")
        self.table = bytearray(table)

    def write_layer(self, _device, layer, data):
        self.writes.append("keys")
        self.layers[layer] = data

    def patches(self):
        def read(_device):
            return bytearray(self.config)

        def colors(_device):
            return tuple(zip(self.table[:126], self.table[126:252], self.table[252:378]))

        key_map = {slot: b"key" for slot in (*server.KEY_SLOTS.values(), 23)}
        return (
            patch.object(server, "discover_devices", side_effect=AssertionError("real keyboard")),
            patch.object(server, "confirmed", side_effect=lambda name: name in self.known),
            patch.object(server, "confirm", side_effect=self.known.append),
            patch.object(server, "read_battery", return_value={"level": 80, "status": "charging"}),
            patch.object(server.wireless, "read_colors", lambda _device: bytes(self.table[:378])),
            patch.object(server.wireless, "write_colors", self.write_colors),
            patch.object(server.wireless, "read_battery", side_effect=ValueError("No battery reply")),
            patch.object(server, "read_config", read), patch.object(server.wireless, "read_config", read),
            patch.object(server, "read_colors", colors), patch.object(server, "read_key_map", return_value=key_map),
            patch.object(cable, "read_config", read), patch.object(cable, "read_key_map", return_value=key_map),
            patch.object(cable, "_read_color_table", lambda _device: bytearray(self.table)),
            patch.object(cable, "_write_config", self.write), patch.object(server.wireless, "write_config", self.write),
            patch.object(cable, "_write_colors", self.write_colors),
            patch.object(cable, "read_key_layer", lambda _device, layer: self.layers[layer]),
            patch.object(cable, "write_key_layer", self.write_layer),
        )


class WebTests(unittest.TestCase):
    def start(self, link="cable"):
        self.keyboard = FakeKeyboard(link)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.profiles = Path(folder.name) / "profiles"
        profiles = patch.object(server, "PROFILES", self.profiles)
        profiles.start()
        self.addCleanup(profiles.stop)
        for item in self.keyboard.patches():
            item.start()
            self.addCleanup(item.stop)
        self.server = server.make_server(self.keyboard, 0)
        self.port = self.server.server_address[1]
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def request(self, path, data=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        body = None if data is None else data if isinstance(data, str) else json.dumps(data)
        connection.request("GET" if data is None else "POST", path, body, {"X-Token": self.server.token, **headers})
        response = connection.getresponse()
        text = response.read().decode()
        connection.close()
        return response.status, text if path == "/" else json.loads(text)

    def test_page_and_requests_need_the_right_host_and_token(self):
        self.start()
        status, page = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn(self.server.token, page)
        self.assertNotIn("/*DATA*/null", page)
        self.assertEqual(self.request("/", Host="evil.example")[0], 403)
        self.assertEqual(self.request("/api/state", Host=f"evil.example:{self.port}")[0], 403)
        for token in ("", "wrong", "\u00e9"):
            self.assertEqual(self.request("/api/state", **{"X-Token": token})[0], 403)
            self.assertEqual(self.request("/api/lighting", {"brightness": 1}, **{"X-Token": token})[0], 403)
        self.assertEqual(self.request("/api/nope")[0], 404)
        self.assertEqual(self.request("/api/nope", {"a": 1})[0], 404)
        self.assertEqual(self.keyboard.writes, [])
        self.assertEqual(self.server.server_address[0], "127.0.0.1")

    def test_effects_the_windows_app_hides_are_not_offered(self):
        self.assertEqual([effect["id"] for effect in server.PAGE_DATA["effects"]],
                         [0, 1, 2, 3, 4, 5, 7, 8, 10, 11, 12, 13, 15, 16, 17, 21])

    def test_lossy_change_is_fully_checked_afterwards(self):
        self.start("bluetooth")
        keyboard, reads, wrong = self.keyboard, [], []

        def read(_device, known=None, wanted=(), stop=None):
            reads.append("full" if known is None or wanted else "quick")
            return bytes(keyboard.config) + (b"wrong" if wanted and wrong else b"")

        keyboard.lossy = True
        def write(device, updated, wanted):
            self.assertEqual(wanted, {5})
            return keyboard.write(device, updated)

        with patch.object(server.wireless, "read_config", read), patch.object(server.wireless, "write_config", write):
            for level, bad in ((1, []), (2, [1])):
                reads.clear()
                wrong[:] = bad
                status, state = self.request("/api/lighting", {"brightness": level})
                self.assertEqual((status, state["brightness"], state["checking"]), (200, level, True))
                keyboard.checker.join()
                self.assertEqual(reads[-2:], ["quick", "full"] if bad else ["full", "full"])
                self.assertEqual("differ" in (self.request("/api/state")[1]["notice"] or ""), bool(bad))
            self.assertEqual(reads[-1], "full")

    def test_changes_wait_until_the_keyboard_is_confirmed(self):
        self.start()
        self.keyboard.known.clear()
        self.assertFalse(self.request("/api/state")[1]["confirmed"])
        with patch.object(server.subprocess, "Popen") as popen:
            for path, data in (("/api/lighting", {"brightness": 1}), ("/api/music", {"mode": 1}), ("/api/confirm", {"name": "Other"})):
                self.assertEqual(self.request(path, data)[0], 400)
            popen.assert_not_called()
        self.assertEqual(self.keyboard.writes, [])
        self.assertTrue(self.request("/api/confirm", {"name": "Keyboard"})[1]["confirmed"])
        self.assertEqual(self.request("/api/lighting", {"brightness": 1})[0], 200)

    def test_lighting_and_side_changes(self):
        self.start()
        status, state = self.request("/api/state")
        self.assertEqual((status, state["link"], state["effect"], state["brightness"], state["speed"], state["color"]),
                         (200, "cable", 12, 3, 3, 3))
        state = self.request("/api/lighting", {"color": 7})[1]
        self.assertEqual((state["color"], state["speed"]), (7, 3))
        state = self.request("/api/lighting", {"effect": 1})[1]
        self.assertEqual((state["effect"], state["speed"]), (1, None))
        self.assertEqual(self.request("/api/lighting", {"effect": 7, "color": 1})[1]["color"], 1)
        state = self.request("/api/lighting", {"effect": 0})[1]
        self.assertEqual((state["effect"], state["brightness"], state["color"]), (0, None, None))
        self.assertEqual(self.request("/api/lighting", {"color": 1})[0], 400)
        state = self.request("/api/side", {"mode": 4, "speed": 1})[1]
        self.assertEqual(state["side"], {"mode": 4, "color": 2, "brightness": 4, "speed": 1})

    def test_bad_values_are_refused_without_writing(self):
        self.start()
        for path, data in (
            ("lighting", {"brightness": 5}), ("lighting", {"brightness": "3"}), ("lighting", {"brightness": True}),
            ("lighting", {"effect": 99}), ("lighting", {"effect": [1]}), ("lighting", {"other": 1}), ("lighting", {}),
            ("lighting", {"color": 8}), ("lighting", {"effect": 15, "color": 1}), ("side", {"mode": 5}),
            ("side", {"write": 1}), ("side", {"color": 7}), ("colors", {"colors": {"0": "red"}}),
            ("colors", {"colors": {"23": "ffffff"}}), ("colors", {"colors": []}), ("music", {"mode": 11}),
            ("music", {"mode": 1, "color": "--help"}), ("music", {"mode": 1, "brightness": 0}),
            ("music", {"mode": 1, "gentle": "yes"}), ("lighting", "[1]"), ("lighting", "{"), ("lighting", "x" * 20001),
        ):
            with self.subTest(path=path, data=str(data)[:40]), patch.object(server.subprocess, "Popen") as popen:
                status, reply = self.request(f"/api/{path}", data)
                self.assertEqual(status, 400)
                self.assertTrue(reply["error"])
                popen.assert_not_called()
        self.assertEqual(self.keyboard.writes, [])

    def test_painting_keeps_other_keys_and_shows_key_colors(self):
        self.start()
        self.keyboard.table[9], self.keyboard.table[23] = 0x11, 0x22
        status, state = self.request("/api/colors", {"colors": {"0": "123456"}})
        self.assertEqual((status, state["effect"]), (200, server.CUSTOM_EFFECT))
        self.assertEqual((state["colors"]["0"], state["colors"]["9"]), ("123456", "110000"))
        self.assertEqual(self.keyboard.table[23], 0x22)
        self.assertEqual(self.keyboard.writes, ["colors", "settings"])

    def test_wireless_limits(self):
        self.start("bluetooth")
        self.assertIsNone(self.request("/api/state")[1]["colors"])
        self.assertEqual(self.request("/api/lighting", {"brightness": 1})[1]["brightness"], 1)
        self.assertEqual(self.keyboard.writes, ["settings"])
        for path, data in (("colors", {"colors": {"0": "ffffff"}}), ("music", {"mode": 1})):
            status, reply = self.request(f"/api/{path}", data)
            self.assertEqual(status, 400)
            self.assertIn("cable", reply["error"])
        self.assertEqual(self.keyboard.writes, ["settings"])

    def test_receiver_paints_only_the_chosen_keys(self):
        self.start("receiver")
        self.keyboard.table[9] = 7
        stored = bytes(self.keyboard.table[:378])
        for bad in ("12345", "gggggg", 5):
            self.assertEqual(self.request("/api/colors", {"colors": {"0": bad}})[0], 400)
        self.assertEqual(self.keyboard.writes, [])
        state = self.request("/api/colors", {"colors": {"0": "123456"}})[1]
        self.assertEqual((state["effect"], state["colors"]["0"], state["colors"]["9"]), (21, "123456", "070000"))
        self.assertEqual(self.keyboard.writes, ["colors", "settings"])
        self.assertEqual(sum(a != b for a, b in zip(stored, self.keyboard.table)), 3)
        self.assertEqual(self.request("/api/music", {"mode": 1})[0], 400)

    def test_sleep_time(self):
        self.start("receiver")
        self.assertEqual(self.request("/api/state")[1]["sleep"], 0)
        self.assertEqual(self.request("/api/sleep", {"seconds": 300})[1]["sleep"], 300)
        for bad in (45, 60.0, "60", True, None):
            self.assertEqual(self.request("/api/sleep", {"seconds": bad})[0], 400)
        self.assertEqual(self.keyboard.writes, ["settings"])

    def test_profiles_are_saved_loaded_and_deleted(self):
        self.start()
        self.assertEqual(self.request("/api/profile", {"save": "My look"})[1]["profiles"], ["My look"])
        self.assertEqual(self.request("/api/profile", {"save": "My look"})[0], 400)
        self.assertEqual(self.keyboard.writes, [])
        for link in ("cable", "bluetooth"):
            self.keyboard.link = link
            self.request("/api/lighting", {"effect": 12, "color": 5, "brightness": 1})
            self.request("/api/lighting", {"effect": 0})
            self.request("/api/side", {"mode": 1})
            state = self.request("/api/profile", {"load": "My look"})[1]
            self.assertEqual((state["effect"], state["brightness"], state["color"], state["side"]["mode"]), (12, 3, 3, 3))
        self.assertEqual(self.request("/api/profile", {"delete": "My look"})[1]["profiles"], [])
        for bad in ("", "../x", "a/b", ".x", "x" * 41, "a ", 5, None):
            for task in ("save", "load", "delete"):
                self.assertEqual(self.request("/api/profile", {task: bad})[0], 400)
        self.assertEqual(self.request("/api/profile", {"load": "missing"})[0], 400)
        self.assertEqual(list(self.profiles.iterdir()), [])

    def test_key_color_profile_works_through_the_receiver(self):
        self.start()
        self.request("/api/colors", {"colors": {"0": "123456"}})
        self.assertEqual(self.request("/api/profile", {"save": "Keys"})[0], 200)
        self.request("/api/colors", {"colors": {"0": "ffffff"}})
        self.keyboard.link = "receiver"
        self.assertEqual(self.request("/api/profile", {"load": "Keys"})[1]["colors"]["0"], "123456")
        self.assertIn("cable", self.request("/api/profile", {"save": "More"})[1]["error"])

    def test_backup_and_restore(self):
        self.start()
        saved = self.request("/api/backup", {})[1]
        cable.validate_backup(saved)
        self.assertEqual(self.keyboard.writes, [])
        config, layers = bytes(self.keyboard.config), list(self.keyboard.layers)
        self.request("/api/lighting", {"effect": 1})
        self.keyboard.layers[0] = b"\x09" * 510 + b"\x5a\xa5"
        self.keyboard.writes.clear()
        for bad in ({"backup": 1}, {**saved, "settings": "00"}, {**saved, "key_map": []}):
            self.assertEqual(self.request("/api/restore", bad)[0], 400)
        self.keyboard.link = "receiver"
        for path, data in (("restore", saved), ("backup", {})):
            self.assertIn("cable", self.request(f"/api/{path}", data)[1]["error"])
        self.assertEqual(self.keyboard.writes, [])
        self.keyboard.link = "cable"
        self.assertEqual(self.request("/api/restore", saved)[1]["effect"], 12)
        self.assertEqual((bytes(self.keyboard.config), self.keyboard.layers), (config, layers))
        self.assertEqual(self.keyboard.writes, ["settings", "keys"])

    def test_music_stops_before_another_change(self):
        self.start()
        real, children = subprocess.Popen, []
        waiting = "import signal,sys\ntry:\n print('Hint: no sound', flush=True); print('frame 000000', flush=True); signal.pause()\nexcept KeyboardInterrupt: sys.exit(0)"

        def popen(command, **options):
            children.append((command, real([sys.executable, "-c", waiting], **options)))
            return children[-1][1]

        with patch.object(server.subprocess, "Popen", side_effect=popen):
            state = self.request("/api/music", {"mode": 2, "color": "00ffff", "brightness": 2, "gentle": True})[1]
        self.assertEqual(state["music"], 2)
        command, child = children[0]
        self.assertEqual(command[2:], ["--device", "/dev/fake", "--music-mode", "2", "--music-brightness", "2",
                                       "--show-frames", "--music-color", "00ffff", "--music-gentle"])
        self.assertEqual(self.request("/api/state")[1]["music"], 2)
        self.assertIsNone(child.poll())
        for _ in range(100):
            if self.keyboard.frame:
                break
            time.sleep(0.02)
        self.assertEqual(self.request("/api/frame")[1], {"frame": "000000"})
        self.assertEqual(self.request("/api/state")[1]["notice"], "no sound")
        self.keyboard.follow(io.StringIO("frame 0a0b0c\n"))
        self.assertIsNone(self.request("/api/state")[1]["notice"])
        self.assertIsNone(self.request("/api/lighting", {"brightness": 1})[1]["music"])
        self.assertEqual(child.returncode, 0)
        self.assertEqual(self.request("/api/frame")[1], {"frame": None})

    def test_battery_is_shown_and_a_missing_reply_is_harmless(self):
        self.start()
        self.assertEqual(self.request("/api/state")[1]["battery"], {"level": 80, "status": "charging"})
        self.assertEqual(self.request("/api/side", {"mode": 1})[1]["battery"]["level"], 80)
        self.keyboard.link = "receiver"
        status, state = self.request("/api/state")
        self.assertEqual((status, state["battery"]), (200, None))

    def test_music_preview_never_touches_the_keyboard(self):
        self.start()
        with patch.object(self.keyboard, "open", side_effect=AssertionError):
            status, plain = self.request("/api/preview", {"mode": 1})
            red = self.request("/api/preview", {"mode": 1, "color": "ff0000"})[1]["frames"]
            self.assertEqual(self.request("/api/preview", {"mode": None})[0], 400)
        self.assertEqual((status, len(plain["frames"]), len(plain["frames"][0])), (200, 67, 756))
        self.assertGreater(len(set(plain["frames"])), 10)
        lit = bytes.fromhex("".join(red))
        self.assertTrue(any(lit[::3]))
        self.assertFalse(any(lit[1::3]) or any(lit[2::3]))

    def test_music_that_ends_by_itself_is_explained(self):
        self.start()
        real = subprocess.Popen
        with patch.object(server.subprocess, "Popen", side_effect=lambda _command, **options: real(
            [sys.executable, "-c", "print('no audio')"], **options
        )):
            self.request("/api/music", {"mode": 1})
        self.keyboard.music.wait()
        state = self.request("/api/state")[1]
        self.assertIsNone(state["music"])
        self.assertIn("no audio", state["notice"])

    def test_closing_the_server_stops_music(self):
        keyboard = FakeKeyboard()
        with (
            patch.object(server, "Keyboard", return_value=keyboard), patch.object(keyboard, "stop_music") as stop,
            patch.object(server, "make_server") as make, patch.object(server.signal, "signal"),
            patch.object(sys, "argv", ["web.py", "--no-browser"]), patch("builtins.print"),
        ):
            make.return_value.keyboard = keyboard
            make.return_value.serve_forever.side_effect = KeyboardInterrupt
            self.assertEqual(server.main(), 0)
        stop.assert_called_once_with()

    def test_busy_keyboard_does_not_hang(self):
        with (
            patch.object(server, "discover_devices", return_value=[(server.Path("/dev/null"), "MK75")]),
            patch.object(server, "open_device", linux.open_device), patch.object(lock.fcntl, "flock", side_effect=BlockingIOError),
            patch.object(lock.time, "sleep"), patch.object(lock.time, "monotonic", side_effect=range(9)),
            self.assertRaisesRegex(ValueError, "Another program"),
        ):
            server.Keyboard().state()


if __name__ == "__main__":
    unittest.main()
