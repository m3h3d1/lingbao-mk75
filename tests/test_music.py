import contextlib
import io
import math
import random
import tempfile
import unittest
from pathlib import Path

from mk75 import music, preview
from mk75.device import KEY_SLOTS


def tone(frequency, amplitude=8000):
    return [int(amplitude * math.sin(2 * math.pi * frequency * i / music.RATE))
            for i in range(music.BLOCK)]


class MusicTests(unittest.TestCase):
    def test_every_layout_key_has_a_slot(self):
        dance = music.AudioDance(KEY_SLOTS)
        keys = [key for column in dance.wave_keys for key in column]
        keys += [key for bar in dance.bars for segment in bar for key in segment]
        self.assertNotIn(None, keys)
        pearl = music.MODES[7](KEY_SLOTS)
        self.assertNotIn(None, [key for bar in pearl.bars for segment in bar for key in segment])
        self.assertEqual(len(dance.bars), 10)
        self.assertNotIn(None, [key for ring in music.MODES[2](KEY_SLOTS).wave_keys for key in ring])
        self.assertEqual(sorted(music.RECTS), sorted(KEY_SLOTS.values()))
        self.assertEqual([len(row) for row in music.rows()], [13, 15, 15, 14, 14, 10])

    def test_tone_peaks_in_its_band_and_silence_is_zero(self):
        result = music.levels(tone(1000))
        self.assertEqual(result.index(max(result)), music.FREQUENCIES.index(1000))
        self.assertEqual(music.levels([0] * music.BLOCK), [0] * 23)

    def test_auto_gain_boosts_loud_bands_and_caps(self):
        raw = [10] * 10 + [40, 90, 5, -3] + [0] * 9
        self.assertEqual(music.auto_gain(raw)[9:14], [5, 72, 100, 2, 0])

    def test_frame_holds_every_slot_and_clears_unlisted_keys(self):
        payload = music.frame({0: (1, 2, 3), 95: (4, 5, 6)})
        self.assertEqual(len(payload), 378)
        self.assertEqual(payload[:6], bytes((1, 2, 3, 0, 0, 0)))
        self.assertEqual(payload[285:288], bytes((4, 5, 6)))
        self.assertEqual(music.frame({}), bytes(378))

    def test_bars_light_with_sound_and_clear_in_silence(self):
        dance = music.AudioDance(KEY_SLOTS)
        samples = tone(1000)
        for _ in range(3):
            for start in range(0, music.BLOCK, music.TICK):
                payload = dance.tick(samples[start:start + music.TICK])
        self.assertTrue(any(payload))
        for _ in range(40):
            payload = dance.tick([0] * music.TICK)
        self.assertEqual(payload, bytes(378))

    def test_gurgling_stream_scrolls_one_bar_per_tick(self):
        stream = music.MODES[5](KEY_SLOTS)
        stream.level = [0, 80] + [0] * 21
        self.assertEqual(stream.heights()[:3], [80, 0, 0])
        stream.level = [0] * 23
        self.assertEqual(stream.heights()[:3], [0, 80, 0])

    def test_pearl_fall_dims_the_top_segment(self):
        pearl = music.MODES[7](KEY_SLOTS)
        pearl.colors = dict.fromkeys(range(126), (160, 0, 0))
        pearl.level = [0, 25, 0] + [0] * 20
        lit = pearl.draw()
        self.assertEqual(lit[KEY_SLOTS["left ctrl"]], (160, 0, 0))
        self.assertEqual(lit[KEY_SLOTS["left shift"]], (80, 0, 0))
        self.assertNotIn(KEY_SLOTS["caps lock"], lit)
        self.assertNotIn(KEY_SLOTS["right"], lit)

    def test_every_mode_draws_valid_frames(self):
        for number, mode_class in music.MODES.items():
            with self.subTest(mode=number):
                mode = mode_class(KEY_SLOTS, random.Random(1))
                drawn = []
                for tick in range(400):
                    mode.level = [(tick // 7 * 37 + band * 11) % 101 for band in range(23)]
                    drawn.append(mode.tick([]))
                frames = [payload for payload in drawn if payload is not None]
                self.assertTrue(any(any(payload) for payload in frames))
                self.assertTrue(all(len(payload) == 378 for payload in frames))

    def test_every_mode_goes_dark_in_silence(self):
        for number, mode_class in music.MODES.items():
            with self.subTest(mode=number):
                mode = mode_class(KEY_SLOTS, random.Random(1))
                drawn = [mode.tick([]) for _ in range(30)]
                self.assertEqual({payload for payload in drawn if payload is not None}, {bytes(378)})

    def test_dazzling_closes_slowly(self):
        mode = music.MODES[2](KEY_SLOTS)
        mode.level = [0, 100] + [0] * 21
        mode.draw()
        mode.level = [0] * 23
        mode.draw()
        self.assertEqual(mode.peak, 95)

    def test_debug_preview_writes_a_picture_per_mode(self):
        with tempfile.TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()):
            preview.main(["1", "--seconds", "1", "--out", directory])
            self.assertEqual((Path(directory) / "mode1.png").read_bytes()[:4], b"\x89PNG")

    def test_style_sets_one_color_brightness_and_gentle_levels(self):
        samples = preview.test_tone(1)
        for number, mode_class in music.MODES.items():
            mode = mode_class(KEY_SLOTS, random.Random(1))
            mode.style((200, 100, 0), brightness=2)
            frames = [mode.tick(samples[i:i + music.TICK]) for i in range(0, len(samples), music.TICK)]
            keys = [payload[i:i + 3] for payload in frames if payload for i in range(0, 378, 3)]
            self.assertTrue(any(any(key) for key in keys), number)
            self.assertTrue(all(red <= 100 and abs(red - 2 * green) <= 2 and not blue
                                for red, green, blue in keys), number)
        raw = [60] * 5 + [40] * 18
        self.assertLess(sum(music.auto_gain(raw, music.GENTLE_BOOST)), sum(music.auto_gain(raw)))



if __name__ == "__main__":
    unittest.main()
