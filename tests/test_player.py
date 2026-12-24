import contextlib
import signal
import unittest
from unittest.mock import patch

from mk75 import audio, player


class PlayerTests(unittest.TestCase):
    def setUp(self):
        source = patch.object(player.audio, "speaker_source", return_value=b"speakers.monitor")
        source.start()
        self.addCleanup(source.stop)

    def listen(self, read):
        @contextlib.contextmanager
        def capture(source, _rate, _channels, size):
            self.assertEqual(source, b"speakers.monitor")
            yield lambda: read(size)
        return patch.object(player.audio, "capture", capture)

    def test_missing_sound_library_leaves_the_keyboard_alone(self):
        player.audio.speaker_source.side_effect = lambda: audio.library("libmissing.so", {})
        with patch.object(player, "update_lighting") as update, self.assertRaisesRegex(ValueError, "Install libpulse0"):
            player.music_mode(object(), bytearray(128), 1)
        update.assert_not_called()

    def test_music_pulse_streams_frames_and_restores_effect(self):
        reads = iter([b"\x00\x40" * 320])

        def read(_size):
            for samples in reads:
                return samples
            raise KeyboardInterrupt

        config = bytearray(128)
        config[10] = 13
        quiet = config.copy()
        quiet[10] = 7
        with (
            self.listen(read),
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
            self.listen(bytes),
            patch.object(player, "update_lighting", update),
            patch.object(player, "read_config"),
            patch.object(player.fcntl, "ioctl"),
        ):
            with player.host_audio(object(), config, bytes(3), 8000, 1, 800):
                raise KeyboardInterrupt
        self.assertEqual(restored, [13])
        self.assertIs(signal.getsignal(signal.SIGINT), handler)

    def test_music_mode_spaces_frames_apart(self):
        clock = [100.0]
        sent = []

        reads = iter(range(10))

        def read(size):
            for _ in reads:
                clock[0] += 0.02
                return bytes(size)
            raise KeyboardInterrupt

        config = bytearray(128)
        config[10] = 7
        with (
            self.listen(read),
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
