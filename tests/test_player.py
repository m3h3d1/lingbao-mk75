import signal
import unittest
from unittest.mock import patch

from mk75 import player


class PlayerTests(unittest.TestCase):
    def setUp(self):
        which = patch.object(player.shutil, "which", return_value="/usr/bin/tool")
        which.start()
        self.addCleanup(which.stop)

    def test_missing_sound_tools_leave_the_keyboard_alone(self):
        with (
            patch.object(player.shutil, "which", return_value=None), patch.object(player, "update_lighting") as update,
            self.assertRaisesRegex(ValueError, "Install pulseaudio-utils"),
        ):
            player.music_mode(object(), bytearray(128), 1)
        update.assert_not_called()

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
            patch.object(player.subprocess, "Popen", Process),
            patch.object(player.subprocess, "run", return_value=type("Result", (), {"stdout": "sink0"})()),
            patch.object(player, "update_lighting") as update,
            patch.object(player, "read_config", return_value=quiet),
            patch.object(player.fcntl, "ioctl") as ioctl,
        ):
            device = object()
            player.music_pulse(device, config)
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
            patch.object(player.subprocess, "Popen"),
            patch.object(player.subprocess, "run"),
            patch.object(player, "update_lighting", update),
            patch.object(player, "read_config"),
            patch.object(player.fcntl, "ioctl"),
        ):
            with player.host_audio(object(), config, bytes(3)):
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
            patch.object(player.subprocess, "Popen", Process),
            patch.object(player.subprocess, "run"),
            patch.object(player, "update_lighting"),
            patch.object(player, "send_frame", lambda *_: sent.append(clock[0])),
            patch.object(player.time, "sleep"),
            patch.object(player.time, "monotonic", lambda: clock[0]),
        ):
            player.music_mode(object(), config, 1)
        # the last send is the closing blank frame
        gaps = [later - earlier for earlier, later in zip(sent, sent[1:-1])]
        self.assertTrue(gaps)
        self.assertGreaterEqual(min(gaps), player.FRAME_GAP - 1e-9)
