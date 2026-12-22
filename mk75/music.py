"""Music lighting modes, ported from the Windows driver (see PROTOCOL.md)."""

import math
import random

RATE = 48000
BLOCK = 4096
TICK = 960  # samples per 20 ms frame
FREQUENCIES = (30, 60, 100, 160, 240, 300, 350, 400, 440, 500, 600, 800, 1000,
               1500, 2000, 2600, 3000, 4000, 6000, 8000, 10000, 14000, 16000)
# Dev/kb/MK75/ET/stream_h.txt: keyboard columns, used by the colour wave.
COLUMNS = """esc ~ tab caps shift ctrl win
f1 1 q a z alt
f2 2 w s x
f3 3 e d c
f4 4 r f v
5 t g b space
f5 6 y h n
f6 7 u j m
f7 8 i k <
f8 9 o l > ralt
f9 0 p ; ? fn
f10 - [ ' rctrl
f11 f12 = ] rshift left
back | enter up down
del end pgup pgdn right""".split("\n")
# Dev/kb/MK75/ET/audiobar.txt: one bar per line, segments from the bottom up.
BARS = """ctrl shift caps tab,q ~,1 esc,f1
win,alt z a,s w 2,3 f2,f3
x,c d e,r 4 f4
v f,g t 5,6 f5
space b,n h y,u 7 f6,f7
m j,k i 8,9 f8
ralt <,> l o,p 0 f9
fn ? ;,' [ -,= f10,f11
rctrl,left,down rshift,up enter ],| back f12
right pgdn pgup end del""".split("\n")
# Dev/kb/MK75/ET/happy.txt: three wide bars, same format as BARS.
GROUPS = """ctrl,win shift,alt caps,z tab,a,x ~,q,s,c esc,1,w,d,v
space,ralt,fn v,b,n,m,<,> g,h,j,k,l y,u,i,o 7,8,9 f7
right,pgdn down,pgup up,left end,enter,rshift,rctrl del,|,back,],',?,fn""".split("\n")
# Layout names that differ from the --set-color key names.
ALIASES = {"~": "`", "|": "\\", "<": ",", ">": ".", "?": "/", "back": "backspace",
           "caps": "caps lock", "shift": "left shift", "ctrl": "left ctrl",
           "alt": "left alt", "ralt": "right alt", "rctrl": "right ctrl",
           "rshift": "right shift", "del": "delete", "pgup": "page up", "pgdn": "page down"}
WAVE = ((200, 0, 0), (0, 0, 255), (0, 255, 0))
# Dev/kb/MK75/ET/flower.txt: rings from the centre of the keyboard outwards.
RINGS = """u
7 8 y i h j
f7 6 t g b n m k o 9 f8
f6 5 r f v space < l p 0 f9
f5 4 e d c > ; f10
f4 3 w s x ralt fn ? ' [ - f11 ] =
f3 2 q a z alt rctrl rshift enter | back f12
f2 1 tab caps shift win left up pgup end del""".split("\n")
RING_WAVE = ((255, 0, 0), (255, 0, 255), (255, 255, 0), (0, 255, 0), (0, 0, 255), (0, 255, 255))
SPARKS = (*RING_WAVE, (255, 128, 0), (0, 128, 0))
LOUDNESS_COLORS = ((40, (0, 0, 255)), (50, (0, 255, 255)), (60, (0, 255, 0)), (70, (255, 255, 0)),
                   (80, (255, 128, 0)), (90, (255, 0, 255)), (100, (255, 0, 0)))
# Dev/kb/MK75/KB.ini key rectangles, as slot:left,top,right,bottom.
RECTS = {int(slot): tuple(map(int, rect.split(","))) for slot, rect in (
    item.split(":") for item in """
0:26,28,51,55 1:26,77,51,104 2:26,113,70,140 3:26,149,78,176 4:26,185,98,212 5:26,221,61,248
7:62,77,87,104 8:81,113,106,140 9:90,149,115,176 10:108,185,133,212 11:72,221,107,248
12:89,28,114,55 13:98,77,123,104 14:117,113,142,140 15:126,149,151,176 16:144,185,169,212
17:117,222,152,249 18:125,28,150,55 19:135,77,160,104 20:153,114,178,141 21:162,149,187,176
22:180,185,205,212 24:161,28,186,55 25:171,77,196,104 26:189,113,214,140 27:198,150,223,177
28:216,185,241,212 30:197,28,222,55 31:207,77,232,104 32:225,113,250,140 33:235,149,260,176
34:253,186,278,213 35:162,222,378,249 36:243,28,268,55 37:244,77,269,104 38:262,113,287,140
39:271,149,296,176 40:288,185,313,212 42:279,28,304,55 43:280,77,305,104 44:298,113,323,140
45:307,149,332,176 46:325,185,350,212 48:316,28,341,55 49:316,77,341,104 50:334,113,359,140
51:343,149,368,176 52:361,185,386,212 53:388,222,414,249 54:352,28,377,55 55:352,77,377,104
56:370,113,395,140 57:379,149,404,176 58:398,185,423,212 59:424,222,450,249 60:398,28,423,55
61:388,77,413,104 62:407,113,432,140 63:416,149,441,176 64:434,185,459,212 65:461,222,486,249
66:434,28,459,55 67:425,77,450,104 68:443,113,468,140 69:452,149,477,176 72:470,28,495,55
73:460,77,485,104 74:479,113,504,140 78:507,28,532,55 79:497,77,557,104 80:515,113,559,140
81:487,149,557,176 82:470,185,526,212 83:505,228,530,255 88:541,192,566,219
89:542,228,567,255 91:585,77,610,104 92:586,113,611,140 93:586,150,611,177 94:586,186,611,213
95:577,228,602,255
""".split())}
# Keys that pick out the six keyboard rows: F1, 1, Q, A, X, Space.
ROW_KEYS = (12, 7, 8, 9, 16, 35)
BLACK = (0, 0, 0)
BOOST, GENTLE_BOOST = 1.8, 1.2  # auto gain for bands above the average


def rows():
    """Slots of each keyboard row, left to right."""
    result = []
    for anchor in ROW_KEYS:
        middle = (RECTS[anchor][1] + RECTS[anchor][3]) // 2
        inside = [slot for slot, rect in RECTS.items() if rect[1] <= middle <= rect[3]]
        result.append(sorted(inside, key=RECTS.get))
    return result


def key_at(x, y):
    for slot, (left, top, right, bottom) in RECTS.items():
        if slot == 35:  # the driver only counts an Esc-wide strip of the space bar
            left += (right - left - 25) // 2
            right = left + 25
        if left <= x < right and top <= y < bottom:
            return slot
    return None


def levels(samples):
    """Return the 23 band levels in dB for BLOCK samples of one channel."""
    result = []
    for frequency in FREQUENCIES:
        coefficient = 2 * math.cos(2 * math.pi * (BLOCK * frequency // RATE) / BLOCK)
        first = second = 0.0
        for sample in samples:
            first, second = sample + coefficient * first - second, first
        power = first * first + second * second - coefficient * first * second
        result.append(int(20 * math.log10(power / 32767 ** 2)) if power > 0 else 0)
    return result


def auto_gain(raw, boost=BOOST):
    threshold = sum(raw[:10]) // 10
    return [min(100, int(max(0, value) * (boost if max(0, value) > threshold else 0.5)))
            for value in raw]


def segments_lit(level, count):
    """Return how many of count segments light, and how full the last one is."""
    full, rest = divmod(level * count, 100)
    share = rest // count
    return full + (share > 0), share


def scale(color, share, whole=100):
    return tuple(value * share // whole for value in color)


def frame(colors):
    """Encode {slot: (r, g, b)} as RGB triples for all slots; unlisted keys are off."""
    payload = bytearray(378)
    for slot, color in colors.items():
        payload[slot * 3:slot * 3 + 3] = color
    return bytes(payload)


class Mode:
    """Turns audio into band levels and moves colour waves across a layout."""

    wave_ticks = 5  # None for modes without a wave
    units = COLUMNS
    palette, hold, blend = WAVE, 120, 450
    sparks, loudness = SPARKS, LOUDNESS_COLORS
    brightness, boost = 4, BOOST

    def __init__(self, key_slots, rng=None):
        self.key_slots = key_slots
        self.random = rng or random.Random()
        self.wave_keys = [[self.slot(key) for key in line.split()] for line in self.units]
        # [phase, fade step] per unit
        self.wave = [[self.start_phase(i), 0] for i in range(len(self.units))]
        self.colors = {}
        self.samples = []
        self.history = [[0] * len(FREQUENCIES)] * 3
        self.level = self.history[0]
        self.ticks = 0

    def style(self, color=None, brightness=4, gentle=False):
        """Use one colour, a brightness of 1-4 or a weaker level boost."""
        if color:
            self.palette = (color,) * len(self.palette)
            self.sparks = (color,) * len(SPARKS)
            self.loudness = tuple((limit, color) for limit, _ in LOUDNESS_COLORS)
        self.brightness = brightness
        self.boost = GENTLE_BOOST if gentle else BOOST

    def slot(self, name):
        return self.key_slots.get(ALIASES.get(name, name))

    def color(self, slot):
        return self.colors.get(slot, BLACK)

    def start_phase(self, index):
        return (len(self.units) - index) * 120 % 1800

    def tick(self, samples):
        """Take 20 ms of audio and return the next frame, or None to send nothing."""
        self.samples.extend(samples)
        if len(self.samples) >= BLOCK:
            self.history = self.history[1:] + [auto_gain(levels(self.samples[:BLOCK]), self.boost)]
            self.level = [sum(band) // 3 for band in zip(*self.history)]
            del self.samples[:BLOCK]
        self.ticks += 1
        if self.wave_ticks and self.ticks % self.wave_ticks == 0:
            self._advance_wave()
        lit = self.draw()
        if lit is None:
            return None
        return frame({slot: scale(color, self.brightness, 4) for slot, color in lit.items()})

    def _advance_wave(self):
        period = self.hold + self.blend
        for keys, state in zip(self.wave_keys, self.wave):
            phase, step = state
            if phase >= period * len(self.palette):
                phase = 0
            index, position = divmod(phase, period)
            if position < self.hold:
                color, state[1] = self.palette[index], 0
            else:
                start = self.palette[index]
                end = self.palette[(index + 1) % len(self.palette)]
                color = tuple(int(a + (b - a) * min(step, self.blend) / self.blend)
                              for a, b in zip(start, end))
                state[1] = step + 30
            state[0] = phase + 30
            self.colors.update(dict.fromkeys(keys, color))


class AudioDance(Mode):
    """Ten bars that grow from the bottom row."""

    layout = BARS

    def __init__(self, key_slots, rng=None):
        super().__init__(key_slots, rng)
        self.bars = [[[self.slot(key) for key in segment.split(",")] for segment in line.split()]
                     for line in self.layout]

    def heights(self):
        return [self.level[i + 1 if i < len(self.bars) - 2 else 1] for i in range(len(self.bars))]

    def draw(self):
        lit = {}
        for segments, level in zip(self.bars, self.heights()):
            for segment in segments[:segments_lit(level, len(segments))[0]]:
                for key in segment:
                    lit[key] = self.color(key)
        return lit


class Dazzling(Mode):
    """Rings that open from the centre with the bass and close slowly."""

    wave_ticks = 2
    units = RINGS
    palette, blend = RING_WAVE, 240
    peak = 0

    def start_phase(self, index):
        return (len(self.units) - index) * 135

    def draw(self):
        level = self.level[1]
        self.peak = level if level >= self.peak else max(0, self.peak - min(5, self.peak - level))
        height, share = segments_lit(self.peak, len(self.wave_keys))
        lit = {}
        for index, ring in enumerate(self.wave_keys[:height]):
            for key in ring:
                color = self.color(key)
                if share and index == height - 1:
                    color = scale(color, share, 100 // len(self.wave_keys))
                lit[key] = color
        return lit


class Snow(Mode):
    """One horizontal bar per keyboard row."""

    def draw(self):
        keyboard = rows()
        width = len(keyboard[0])  # the driver limits every row to the first row's length
        lit = {}
        for row, level in zip(keyboard, self.level[1:]):
            for key in row[:segments_lit(level, width)[0]]:
                lit[key] = self.color(key)
        return lit


class LightField(Mode):
    """The whole keyboard takes a colour and brightness from the loudness."""

    wave_ticks = None
    peak = 0
    tint = BLACK

    def draw(self):
        level = self.level[2] if self.level[2] > 0 else self.level[12]
        if level > 0 and level >= self.peak:
            self.tint = next(color for limit, color in self.loudness if level <= limit)
            self.peak = level
        else:
            self.peak = max(0, self.peak - min(10, self.peak - level))
            level = self.peak
        return dict.fromkeys(RECTS, scale(self.tint, level))


class GurglingStream(AudioDance):
    """The second band scrolls across the bars, one bar per tick."""

    wave_ticks = 2

    def __init__(self, key_slots, rng=None):
        super().__init__(key_slots, rng)
        self.trail = [0] * len(self.bars)

    def heights(self):
        self.trail = [self.level[1], *self.trail[:-1]]
        return self.trail


class Beat(Mode):
    """Reports when a rising band turns down while still loud."""

    previous = 0
    rising = False

    def beat(self, level, threshold):
        rising = level > self.previous
        hit = self.rising and not rising and level >= threshold
        self.previous, self.rising = level, rising
        return hit


class Blooming(Beat):
    """Circles that grow on each beat, with small squares in between."""

    wave_ticks = None
    size = radius = waited = 0

    def draw(self):
        level = self.level[1]
        if self.beat(level, 50):
            self.size = level * 4
            self.tint = self.sparks[self.random.randrange(8)]
            self.centre = ((self.random.randrange(56) + 5) * 10,
                           self.random.randrange(81) - 40 + 155)
            self.radius = 0
            self.step = max(1, self.size // 5)
        if not self.size:
            self.waited += 1
            return self._squares() if self.waited % 3 == 0 else None
        self.radius += self.step
        radius = self.radius // 2
        lit = {}
        for key, (left, top, right, bottom) in RECTS.items():
            corners = sum((x - self.centre[0]) ** 2 + (y - self.centre[1]) ** 2 <= radius ** 2
                          for x in (left, right) for y in (top, bottom))
            lit[key] = scale(self.tint, (0, 20, 40, 70, 100)[corners])
        if self.radius >= self.size:
            self.size = 0
        return lit

    def _squares(self):
        lit = {}
        for level in self.level[1:3]:
            side = level * 3
            x = (self.random.randrange(60) + 1) * 10
            y = (self.random.randrange(23) + 2) * 10
            color = self.sparks[self.random.randrange(8)]
            for key, (left, top, right, bottom) in RECTS.items():
                if left >= x and top >= y and right <= x + side and bottom <= y + side:
                    lit[key] = color
        return lit


class PearlFall(AudioDance):
    """Three wide bars whose top segment is dimmed by how full it is."""

    layout = GROUPS

    def draw(self):
        lit = {}
        for segments, level in zip(self.bars, (self.level[1], self.level[1], self.level[2])):
            height, share = segments_lit(level, len(segments))
            for index, segment in enumerate(segments[:height]):
                for key in segment:
                    color = self.color(key)
                    if share and index == height - 1:
                        color = scale(color, share, 100 // len(segments))
                    lit[key] = color
        return lit


class CloudsMoon(Beat):
    """Drops fill parts of each row, and a beat flashes the whole keyboard."""

    wave_ticks = 2
    flash = 0
    skip = False

    def __init__(self, key_slots, rng=None):
        super().__init__(key_slots, rng)
        self.drops = [None] * len(ROW_KEYS)  # [kind, start, length, shown]

    def draw(self):
        if self.beat(self.level[2], 60) and not self.flash:
            self.flash = 2
        self.skip = not self.skip
        if self.skip:
            return None
        if self.flash:
            self.flash -= 1
            return {key: self.color(key) for key in RECTS}
        keyboard = rows()
        for i, row in enumerate(keyboard):
            level = self.level[i + 1]
            if self.drops[i] is None and level > 0:
                start = self.random.randrange(len(row) // 3 + 1)
                length = len(row) * level // 100 + 1
                if start + length > len(row):
                    length = len(row) - start - 1
                self.drops[i] = [self.random.randrange(3) + 1, start, length, 0]
        lit = {}
        for i, row in enumerate(keyboard):
            if self.drops[i] is None:
                continue
            kind, start, length, shown = self.drops[i]
            if kind == 3:
                lit.update((key, self.color(key)) for key in row)
                self.drops[i] = None
                continue
            for key in row[start:start + min(shown, length)]:
                lit[key] = self.color(key)
            self.drops[i][3] += 2 if length > 6 else 1
            if self.drops[i][3] > length:
                self.drops[i] = None
                break  # as in the driver, later rows wait for the next frame
        return lit


class Mountains(Beat):
    """Rows flicker from the middle and ripple outwards when loud."""

    flash = 0
    skip = False

    def __init__(self, key_slots, rng=None):
        super().__init__(key_slots, rng)
        self.ripples = [None] * len(ROW_KEYS)  # how far each ripple has travelled

    def draw(self):
        if self.beat(self.level[1], 60) and not self.flash:
            self.flash = 2
        if self.flash:
            self.flash -= 1
            return {}
        self.skip = not self.skip
        if self.skip:
            return None
        lit = {}
        for i, row in enumerate(rows()):
            half = len(row) // 2
            level = self.level[i + 1]
            reach = segments_lit(min(100, int(level * 1.3)), half)[0]
            if level >= 50 and self.ripples[i] is None:
                self.ripples[i] = 0
            travelled = self.ripples[i]
            if travelled is None:
                if reach <= 0 or self.random.randrange(3) != 2:
                    continue
                travelled = reach
            for side in (row[half::-1], row[half + 1:]):
                for key in side[:travelled + 1]:
                    lit[key] = self.color(key)
            if self.ripples[i] is not None:
                self.ripples[i] += 2 if len(row) > 15 and travelled < half - 2 else 1
                if self.ripples[i] > half:
                    self.ripples[i] = None
        return lit


class SilkRain(Mode):
    """A scrolling sine wave whose height follows the bass."""

    phase = 360

    def draw(self):
        level = self.level[1]
        height = level * 154 // 100
        if level > 0:
            height = max(height, 27)
        if height <= 0:
            return {}
        lit = {}
        for step in range(0, 721, 13):
            key = key_at(int(step * 611 / 720) + 31,
                         int(height * math.sin(math.radians(self.phase + step))) + 155)
            if key is not None:
                lit[key] = self.color(key)
        self.phase = self.phase - 20 if self.phase >= 20 else 720
        return lit


# Numbered as in the Windows menu.
MODES = {1: AudioDance, 2: Dazzling, 3: Snow, 4: LightField, 5: GurglingStream,
         6: Blooming, 7: PearlFall, 8: CloudsMoon, 9: Mountains, 10: SilkRain}
NAMES = ("Audio dance", "Dazzling", "Clouds rise and snow fly", "Light field change",
         "The gurgling stream", "Blooming", "Pearl falling jade plate", "Clouds follow the moon",
         "Mountains and flowing waters", "Raining like silk")
