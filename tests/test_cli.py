import contextlib
import io
import json
import signal
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mk75 import cli


DISCOVER_DEVICES = cli.discover_devices


class ProbeTests(unittest.TestCase):
    def setUp(self):
        # Keeps tests away from a connected keyboard.
        discover = patch.object(cli, "discover_devices", return_value=[])
        discover.start()
        self.addCleanup(discover.stop)

    def test_effect_catalog_has_driver_names_and_controls(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), patch.object(cli, "discover_devices") as discover:
            self.assertEqual(cli.main(["--list-effects"]), 0)
        discover.assert_not_called()
        rows = output.getvalue().splitlines()
        self.assertEqual(len(rows), 20)
        self.assertIn("21  Key colors", rows[-1])
        self.assertIn(" 4  Flash away  (brightness 0–4, speed 0–4)", rows[4])
        self.assertIn(" 7  Ripples shining  (brightness 0–4, speed 0–4)", rows[7])
        self.assertIn(" 1  Fixed on  (brightness 0–4)", rows[1])
        self.assertIn(" 6  Rainbow wheel", rows[6])
        self.assertIn("13  Sine wave", rows[13])
        self.assertIn("15  Rotating windmill", rows[15])
        self.assertIn(" 0  Off  (no level controls)", rows[0])

    def test_operations_are_mutually_exclusive(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
            cli.main(["--list-effects", "--read-config"])
        self.assertEqual(raised.exception.code, 2)

    def test_selection_rejects_no_multiple_and_stale_devices(self):
        a, b = Path("/dev/hidraw1"), Path("/dev/hidraw2")
        with self.assertRaisesRegex(ValueError, "No matching"):
            cli.select_device([], None)
        with self.assertRaisesRegex(ValueError, "Multiple matching"):
            cli.select_device([(a, "one"), (b, "two")], None)
        with self.assertRaisesRegex(ValueError, "rerun discovery"):
            cli.select_device([(a, "one")], b)
        self.assertEqual(cli.select_device([(a, "one"), (b, "two")], b), b)

    def test_discovery_lists_settings_interfaces_only(self):
        with tempfile.TemporaryDirectory() as directory:
            entries = []
            for index, hid_id in enumerate([
                "0003:0000258A:0000010C", "0003:0000258A:0000010C",
                "0005:00003554:0000FA07", "0003:00003554:0000FA09", "0003:00003554:0000FA09",
            ]):
                entry = Path(directory) / f"hidraw{index}"
                (entry / "device").mkdir(parents=True)
                (entry / "device" / "uevent").write_text(f"HID_ID={hid_id}\nHID_NAME=Keyboard\n")
                (entry / "bInterfaceNumber").write_text("00" if index in (0, 4) else "01")
                entries.append(entry)
            with patch.object(Path, "glob", return_value=entries), contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(DISCOVER_DEVICES(), [
                    (Path("/dev/hidraw1"), "Keyboard"), (Path("/dev/hidraw2"), cli.BLUETOOTH_NAME),
                    (Path("/dev/hidraw3"), cli.RECEIVER_NAME),
                ])

    def test_stale_device_fails_even_for_discovery(self):
        with (
            patch.object(cli, "discover_devices", return_value=[(Path("/dev/hidraw2"), "MK75")]),
            patch.object(Path, "open") as opened,
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(cli.main(["--device", "/dev/hidraw1"]), 1)
        opened.assert_not_called()
        self.assertIn("rerun discovery", output.getvalue())

    def test_write_picks_a_lone_device_and_refuses_several(self):
        with tempfile.TemporaryDirectory() as directory:
            nodes = [(Path(directory) / name, "MK75") for name in ("hidraw1", "hidraw2")]
            for node, _name in nodes:
                node.touch()
            config = bytearray(128)
            output = io.StringIO()
            with (
                patch.object(cli, "discover_devices") as discover,
                patch.object(cli, "read_config", return_value=config),
                patch.object(cli, "update_lighting", return_value=config) as update,
                contextlib.redirect_stdout(output),
            ):
                discover.return_value = nodes
                self.assertEqual(cli.main(["--set-brightness", "3"]), 1)
                update.assert_not_called()
                self.assertIn("select one with --device", output.getvalue())
                discover.return_value = nodes[:1]
                self.assertEqual(cli.main(["--set-brightness", "3"]), 0)
                self.assertEqual(Path(update.call_args.args[0].name), nodes[0][0])

    def test_color_names_and_slots(self):
        node = Path("/dev/hidraw1")
        with (
            patch.object(cli, "discover_devices", return_value=[(node, "MK75")]) as discover,
            patch.object(Path, "open"),
            patch.object(cli.fcntl, "flock"),
            patch.object(cli, "set_color") as save,
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            args = ["--device", str(node), "--set-color"]
            for key in ("Home", "126", "-1", "F13"):
                with self.assertRaises(SystemExit):
                    cli.main(args + [key, "006000"])
            discover.assert_not_called()
            for key, slot in (("eSc", 0), ("A", 9), ("f1", 12), ("space", 35),
                              ("enter", 81),
                              ("W", 14), ("s", 15), ("D", 21), ("up", 88),
                              ("left", 83), ("down", 89), ("right", 95),
                              ("q", 8), ("9", 55), ("tab", 2), ("left shift", 4),
                              ("-", 67), ("\\", 80), ("35", 35),
                              ("'", 69), ("Win", 11), ("Fn", 59), ("Delete", 91), ("End", 92),
                              ("Page Up", 93), ("Page Down", 94)):
                self.assertEqual(cli.main(args + [key, "006000"]), 0)
                self.assertEqual(save.call_args.args[1:], (slot, (0, 96, 0)))

    def test_music_pulse_streams_frames_and_restores_effect(self):
        class Stream:
            def __init__(self):
                self.calls = 0
            def read(self, _size):
                self.calls += 1
                if self.calls == 1:
                    return b"\x00\x40" * 320
                raise KeyboardInterrupt
        class Process:
            def __init__(self, *_args, **_kwargs):
                self.stdout = Stream()
            def terminate(self): pass
            def wait(self): return 0
        config = bytearray(128)
        config[10] = 13
        quiet = config.copy()
        quiet[10] = 7
        with (
            patch.object(cli.subprocess, "Popen", Process),
            patch.object(cli.subprocess, "run", return_value=type("Result", (), {"stdout": "sink0"})()),
            patch.object(cli, "update_lighting") as update,
            patch.object(cli, "read_config", return_value=quiet),
            patch.object(cli.fcntl, "ioctl") as ioctl,
        ):
            device = object()
            cli.music_pulse(device, config)
        self.assertEqual(update.call_args_list[0].args, (device, config, None, None, 7))
        self.assertEqual(update.call_args_list[1].args, (device, quiet, None, None, 13))
        reports = [call.args[2] for call in ioctl.call_args_list]
        self.assertEqual([report[:8] for report in reports], [
            bytes.fromhex("06 08 00 00 01 00 05 00"),
            bytes.fromhex("06 08 00 00 01 00 05 00"),
        ])
        self.assertEqual(reports[-1][8:13], bytes.fromhex("00 00 00 01 00"))

    def test_second_interrupt_does_not_stop_the_restore(self):
        config = bytearray(128)
        config[10] = 13
        restored = []

        def update(_device, _config, _brightness, _speed, effect):
            if effect == 13:
                signal.raise_signal(signal.SIGINT)
                restored.append(effect)

        handler = signal.getsignal(signal.SIGINT)
        with (
            patch.object(cli.subprocess, "Popen"),
            patch.object(cli.subprocess, "run"),
            patch.object(cli, "update_lighting", update),
            patch.object(cli, "read_config"),
            patch.object(cli.fcntl, "ioctl"),
        ):
            with cli.host_audio(object(), config, bytes(3)):
                raise KeyboardInterrupt
        self.assertEqual(restored, [13])
        self.assertIs(signal.getsignal(signal.SIGINT), handler)

    def test_music_mode_spaces_frames_apart(self):
        clock = [100.0]
        sent = []

        class Process:
            def __init__(self, *_args, **_kwargs):
                self.stdout = self
                self.reads = 0
            def read(self, size):
                self.reads += 1
                if self.reads > 10:
                    raise KeyboardInterrupt
                clock[0] += 0.02
                return bytes(size)
            def terminate(self): pass
            def wait(self): return 0

        config = bytearray(128)
        config[10] = 7
        with (
            patch.object(cli.subprocess, "Popen", Process),
            patch.object(cli.subprocess, "run"),
            patch.object(cli, "update_lighting"),
            patch.object(cli, "send_frame", lambda *_: sent.append(clock[0])),
            patch.object(cli.time, "sleep"),
            patch.object(cli.time, "monotonic", lambda: clock[0]),
        ):
            cli.music_mode(object(), config, 1)
        # the last send is the closing blank frame
        gaps = [later - earlier for earlier, later in zip(sent, sent[1:-1])]
        self.assertTrue(gaps)
        self.assertGreaterEqual(min(gaps), cli.FRAME_GAP - 1e-9)

    def test_side_options_pass_one_setting(self):
        with tempfile.TemporaryDirectory() as directory:
            node = Path(directory) / "hidraw1"
            node.touch()
            config = bytearray(128)
            with (
                patch.object(cli, "discover_devices", return_value=[(node, "MK75")]),
                patch.object(cli, "read_config", return_value=config),
                patch.object(cli, "update_side_light", return_value=config) as update,
                contextlib.redirect_stdout(io.StringIO()) as output,
            ):
                self.assertEqual(cli.main(["--device", str(node), "--set-side-color", "blue"]), 0)
            self.assertEqual(
                update.call_args.kwargs, {"mode": None, "color": 2, "brightness": None, "speed": None, "write": None}
            )
            self.assertIn("Side lights:", output.getvalue())

    def test_wireless_allows_main_and_side_lighting_only(self):
        for name in cli.WIRELESS_NAMES:
            with self.subTest(name), tempfile.TemporaryDirectory() as directory:
                node = Path(directory) / "hidraw1"
                node.touch()
                config = bytearray(128)
                with (
                    patch.object(cli, "discover_devices", return_value=[(node, name)]),
                    patch.object(cli.wireless, "read_config", return_value=config),
                    patch.object(cli, "update_lighting", return_value=config) as update,
                    contextlib.redirect_stdout(io.StringIO()) as output,
                ):
                    self.assertEqual(cli.main(["--device", str(node), "--music-mode", "1"]), 1)
                    self.assertIn("Connect the USB cable", output.getvalue())
                    update.assert_not_called()
                    self.assertEqual(cli.main(["--device", str(node), "--set-brightness", "3"]), 0)
                self.assertEqual(update.call_args.args[1:], (config, 3, None, None, cli.wireless.write_config, None))
                with (
                    patch.object(cli, "discover_devices", return_value=[(node, name)]),
                    patch.object(cli.wireless, "read_config", return_value=config),
                    patch.object(cli, "update_side_light", return_value=config) as side,
                    contextlib.redirect_stdout(io.StringIO()),
                ):
                    self.assertEqual(cli.main(["--device", str(node), "--set-side-mode", "3"]), 0)
                self.assertIs(side.call_args.kwargs["write"], cli.wireless.write_config)

    def test_color_sleep_and_debounce_reach_the_right_update(self):
        with tempfile.TemporaryDirectory() as directory:
            node = Path(directory) / "hidraw1"
            node.touch()
            config = bytearray(128)
            for name, write in (("MK75", None), (cli.BLUETOOTH_NAME, cli.wireless.write_config)):
                with (
                    self.subTest(name),
                    patch.object(cli, "discover_devices", return_value=[(node, name)]),
                    patch.object(cli, "read_config", return_value=config),
                    patch.object(cli.wireless, "read_config", return_value=config),
                    patch.object(cli, "update_lighting", return_value=config) as lighting,
                    patch.object(cli, "update_device", return_value=config) as device,
                    contextlib.redirect_stdout(io.StringIO()),
                ):
                    base = ["--device", str(node)]
                    self.assertEqual(cli.main([*base, "--set-effect-color", "red"]), 0)
                    self.assertEqual(lighting.call_args.args[1:], (config, None, None, None, write, 0))
                    self.assertEqual(cli.main([*base, "--set-sleep", "0"]), 0)
                    self.assertEqual(device.call_args.args[1:], (config, 0, None, write))
                    self.assertEqual(cli.main([*base, "--set-debounce", "5"]), 0)
                    self.assertEqual(device.call_args.args[1:], (config, None, 5, write))

    def test_remap_names_and_protected_keys(self):
        self.assertEqual(cli.KEY_CODES.keys(), cli.KEY_SLOTS.keys() - {"fn"})
        self.assertEqual(len(set(cli.KEY_CODES.values())), len(cli.KEY_CODES))
        for key, code in (("a", "00000004"), ("z", "0000001d"), ("1", "0000001e"), ("0", "00000027"),
                          ("f12", "00000045"), ("win", "00080000"), ("right ctrl", "00100000"), ("right alt", "00400000")):
            self.assertEqual(cli.KEY_CODES[key].hex(), code)
        with tempfile.TemporaryDirectory() as directory:
            node = Path(directory) / "hidraw1"
            node.touch()
            with (
                patch.object(cli, "discover_devices", return_value=[(node, "MK75")]) as discover,
                patch.object(cli, "remap_key") as remap,
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()),
            ):
                for action, code in (("ESC", "00000029"), ("off", "00000000"), ("default", "00000039")):
                    self.assertEqual(cli.main(["--remap", "Caps Lock", action]), 0)
                    self.assertEqual(remap.call_args.args[1:], (3, bytes.fromhex(code)))
                remap.reset_mock()
                for key, action in (("fn", "a"), ("fn", "default"), ("a", "fn"), ("nope", "off"), ("a", "nope")):
                    with self.assertRaises(SystemExit):
                        cli.main(["--remap", key, action])
                discover.return_value = [(node, cli.RECEIVER_NAME)]
                self.assertEqual(cli.main(["--remap", "a", "b"]), 1)
                remap.assert_not_called()

    def test_backup_and_restore_commands(self):
        with tempfile.TemporaryDirectory() as directory:
            node, path = Path(directory) / "hidraw1", Path(directory) / "backup.json"
            node.touch()
            config = bytearray(128)
            output = io.StringIO()
            with (
                patch.object(cli, "discover_devices", return_value=[(node, "MK75")]) as discover,
                patch.object(cli, "read_config", return_value=config),
                patch.object(cli, "backup", return_value={"backup": 1}),
                patch.object(cli, "validate_backup") as validate,
                patch.object(cli, "restore_backup", return_value=config) as restore,
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()),
            ):
                self.assertEqual(cli.main(["--backup", str(path)]), 0)
                self.assertEqual(json.loads(path.read_text()), {"backup": 1})
                self.assertEqual(cli.main(["--backup", str(path)]), 1)
                self.assertEqual(cli.main(["--restore", str(path)]), 0)
                self.assertEqual(restore.call_args.args[1:], (config, {"backup": 1}))
                self.assertIn("Restored settings", output.getvalue())
                restore.reset_mock()
                discover.return_value = [(node, cli.BLUETOOTH_NAME)]
                self.assertEqual(cli.main(["--restore", str(path)]), 1)
                self.assertEqual(cli.main(["--backup", str(path) + "2"]), 1)
                validate.side_effect = ValueError("bad")
                with self.assertRaises(SystemExit):
                    cli.main(["--restore", str(path)])
                restore.assert_not_called()

    def test_music_settings_are_checked_before_discovery(self):
        with patch.object(cli, "discover_devices") as discover, contextlib.redirect_stderr(io.StringIO()):
            for args in (["--music-gentle"], ["--music-mode", "1", "--music-color", "red"]):
                with self.assertRaises(SystemExit):
                    cli.main(["--device", "/dev/hidraw1", *args])
        discover.assert_not_called()

    def test_invalid_profile_is_rejected_before_device_discovery(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.json"
            with patch.object(cli, "discover_devices") as discover:
                for raw in ('{', '{"version":true,"effect":7}', '{"version":1,"effect":4,"effect":7}'):
                    path.write_text(raw)
                    with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
                        cli.main(["--device", "/dev/hidraw1", "--load-profile", str(path)])
                    self.assertEqual(raised.exception.code, 2)
            discover.assert_not_called()

    def test_save_and_load_profile_preserve_existing_file(self):
        config = bytearray(128)
        config[10] = 15
        config[86:88] = b"\x02\x47"
        with tempfile.TemporaryDirectory() as directory:
            node = Path(directory) / "hidraw1"
            node.touch()
            path = Path(directory) / "profile.json"
            with (
                patch.object(cli, "discover_devices", return_value=[(node, "MK75")]),
                patch.object(cli, "read_config", return_value=config),
                patch.object(cli, "apply_profile", return_value=config) as update,
                contextlib.redirect_stdout(io.StringIO()) as output,
            ):
                self.assertEqual(cli.main(["--save-profile", str(path)]), 0)
                saved = path.read_text()
                side = {"mode": 0, "color": 0, "brightness": 0, "speed": 0}
                self.assertEqual(
                    json.loads(saved), {"version": 1, "effect": 15, "brightness": 2, "speed": 4, "side": side}
                )
                config[10] = 7
                self.assertEqual(cli.main(["--save-profile", str(path)]), 1)
                self.assertIn("File exists", output.getvalue())
                self.assertEqual(path.read_text(), saved)
                self.assertEqual(cli.main(["--device", str(node), "--load-profile", str(path)]), 0)
                update.assert_called_once()
                self.assertEqual(update.call_args.args[1:], (config, json.loads(saved)))

    def test_lock_is_acquired_before_hid_read(self):
        node = Path("/dev/hidraw1")
        events = []
        with (
            patch.object(cli, "discover_devices", return_value=[(node, "MK75")]),
            patch.object(Path, "open"),
            patch.object(cli.fcntl, "flock", side_effect=lambda *_: events.append("lock")),
            patch.object(cli, "read_config", side_effect=lambda _: events.append("hid") or bytes(128)),
            patch.object(cli, "read_battery", side_effect=ValueError("No battery reply")),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(cli.main(["--device", str(node), "--read-config"]), 0)
        self.assertEqual(events, ["lock", "hid"])

    def test_lock_failure_prevents_hid_requests(self):
        node = Path("/dev/hidraw1")
        with (
            patch.object(cli, "discover_devices", return_value=[(node, "MK75")]),
            patch.object(Path, "open"),
            patch.object(cli.fcntl, "flock", side_effect=OSError("disconnected")),
            patch.object(cli, "read_config") as read,
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(cli.main(["--read-config"]), 1)
        read.assert_not_called()
        self.assertIn(f"{node}: lock failed", output.getvalue())

    def test_denied_open_reports_path_and_operation_without_hid(self):
        node = Path("/dev/hidraw1")
        output = io.StringIO()
        with (
            patch.object(cli, "discover_devices", return_value=[(node, "MK75")]),
            patch.object(Path, "open", side_effect=PermissionError("denied")),
            patch.object(cli, "read_config") as read,
            contextlib.redirect_stdout(output),
        ):
            self.assertEqual(cli.main(["--device", str(node), "--read-config"]), 1)
        self.assertIn(f"{node}: open failed", output.getvalue())
        read.assert_not_called()

    def test_disconnect_during_readback_reports_unverified_write(self):
        node = Path("/dev/hidraw1")
        output = io.StringIO()
        config = bytearray(128)
        config[10] = 15
        with (
            patch.object(cli, "discover_devices", return_value=[(node, "MK75")]),
            patch.object(Path, "open"),
            patch.object(cli.fcntl, "flock"),
            patch.object(cli, "read_config", return_value=config),
            patch.object(cli, "update_lighting", side_effect=ValueError("Could not verify update. Run --read-config before retrying.")) as update,
            contextlib.redirect_stdout(output),
        ):
            self.assertEqual(cli.main(["--device", str(node), "--set-effect", "2"]), 1)
        update.assert_called_once()
        self.assertIn("Run --read-config before retrying", output.getvalue())


if __name__ == "__main__":
    unittest.main()
