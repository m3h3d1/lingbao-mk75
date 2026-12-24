import array
import contextlib
import io
import queue
import unittest
from unittest.mock import patch

from mk75.sound import mac


class MacSoundTests(unittest.TestCase):
    def listen(self, *blocks, rate=48000, channels=2):
        waiting = queue.SimpleQueue()
        for block in blocks:
            waiting.put(array.array("f", block).tobytes())
        return patch.object(mac, "_tap", lambda: contextlib.nullcontext((waiting, rate, channels)))

    def test_sound_is_converted_and_cut_into_equal_pieces(self):
        with self.listen([0.0, 0.5, 1.0, -1.0], [2.0, -2.0, 0.0, 0.0]), mac.capture(None, 48000, 2, 6) as read:
            self.assertEqual(array.array("h", read() + b""), array.array("h", (0, 16383, 32767)))
            self.assertEqual(array.array("h", read()), array.array("h", (-32767, 32767, -32767)))

    def test_other_rates_and_mono_keep_their_place_between_blocks(self):
        steps = [value / 100 for value in range(12)]
        with self.listen(steps[:5], steps[5:], rate=3, channels=1), mac.capture(None, 2, 1, 2) as read:
            heard = [array.array("h", read())[0] for _ in range(8)]
        self.assertEqual(heard, [int(steps[place] * 32767) for place in (0, 1, 3, 4, 6, 7, 9, 10)])

    def test_silence_is_explained_once_and_sound_is_not(self):
        for value, hints in ((0.0, 1), (0.1, 0)):
            with (
                self.listen(*[[value, value]] * 4), patch.object(mac.time, "monotonic", side_effect=range(0, 99, 4)),
                contextlib.redirect_stdout(io.StringIO()) as output, mac.capture(None, 48000, 2, 4) as read,
            ):
                for _ in range(4):
                    read()
            self.assertEqual(output.getvalue().count("Hint: No sound heard"), hints)

    def test_old_systems_are_refused(self):
        for version, allowed in (("14.1.2", False), ("14.2", True), ("27.2.1", True)):
            with patch.object(mac.platform, "mac_ver", return_value=(version, "", "")):
                if allowed:
                    mac.speaker_source()
                else:
                    self.assertRaisesRegex(ValueError, "14.2", mac.speaker_source)


if __name__ == "__main__":
    unittest.main()
