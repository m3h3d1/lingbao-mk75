# MK75 protocol notes

Addresses refer to `OemDrv.exe` from the Windows driver. Facts were checked on a real MK75 unless marked otherwise. See the [roadmap](ROADMAP.md) for open checks.

## Sources

- Installer `LINGBAO Keyboard Driver Setup v2.0 20250716.exe`, SHA-256 `0cd15d0b0aa3ae3409ba377ecce4b76555b231b0e2e4fb4381a423e7b1b53d97`
- `app/OemDrv.exe`, SHA-256 `ecc97d0c6a329fabb09ae9014a197bf985c24e53a9ce3b0e9db5e5c37accba25`
- Model file `app/Dev/kb/MK75/KB.ini`
- Extract without running it: `innoextract -d <dir> <installer>`
- The MK75 manual (not included) and [keylux protocol notes](https://github.com/SibteProf/keylux/blob/main/docs/PROTOCOL.md)

## Connections

| Connection | ID | Report |
| --- | --- | --- |
| Cable, interface 01 | `258a:010c` | Feature `0x06`, 520 bytes (also `0x05`, 5 bytes) |
| 2.4 GHz receiver, interface 01 | `3554:fa09` | `0x13`, 20 bytes |
| Bluetooth (`MK75 5.0`) | `3554:fa07` | `0x13`, 20 bytes |

K75, K87 and K98 share the cable and receiver IDs, and no stronger filter is known. The tested unit has USB revision `2008` and no serial number.

**Never write a settings block read over one connection to another.** Byte 14 differs (`00` cable, `01` receiver, `02` Bluetooth), and keylux reports a keyboard that stopped typing and needed new firmware.

## Cable

Header: `06 cmd group 00 chunks index len_lo len_hi`. The Windows report builder is at `0x498f70` (method table `0x6235cc`, firmware `Fw=24`).

| Data | Read / write | Size |
| --- | --- | --- |
| Settings, ending `5a a5` | `0x84` / `0x04` | 128 bytes |
| Key colors | `0x86` / `0x06` | read 384, write 378 |
| Key map layer | `0x83` / `0x03` | 512 bytes, ending `5a a5` |
| Music frame | write `0x08` | 378 bytes |
| Battery | `06 87 02 00 01 00 02 00` | percent, state |

Battery state: `01` on battery, `10` charging (not seen here), `11` full.

keylux reports that writes closer than about 45 ms block typing, and that 400 ms is needed after a settings write.

## Wireless

Packet: `13`, command, package count, package index, length, 14 data bytes, sum of bytes 0–18.

| Data | Read / write | Packets |
| --- | --- | --- |
| Settings (128 bytes) | `0x44` / `0x04` | 10 |
| Key colors (378 bytes) | `0x42` / `0x02` | 27, receiver only |
| Battery | `0x4a` | receiver only |

- Replies are often lost: repeat the request and combine parts by index. A sleeping keyboard does not answer.
- Wait for a reply to each written packet. A color write takes 0.7 s.
- The Windows driver sends `0x07` and `0x06` before reading (`0x40c2c3`, `0x40c36f`); they are not needed.
- Over Bluetooth, macOS passes on about one packet per 15 ms, so 4–6 of the 10 settings packets arrive per request. Which ones varies; a larger report queue does not help.
- Windows app support for Bluetooth is unverified.

## Settings block

| Offset | Field | Values |
| --- | --- | --- |
| `0x03` | Debounce | 0–4, shown as 1–5 |
| `0x09`–`0x0a` | Mode byte, effect ID | mode 1 for effects 18 and 21, else 0 |
| `0x0b` | Custom color group | `0x20` |
| `0x12` | Side mode | 0 off, 1 rainbow, 2 changing, 3 steady, 4 breathing |
| `0x13` | Side color | 0–6 as below; 7 is off |
| `0x14` | Side brightness | 0–4 |
| `0x15` | Side speed | 0–4 |
| `0x16` | Tap (unused here) | |
| `0x18` | Sleep | seconds / 30, 0 is never |
| `0x3a` onwards | Two bytes per effect from 1 | brightness; speed (high half) and color (low half) |

Colors: 0 red, 1 green, 2 blue, 3 yellow, 4 purple, 5 cyan, 6 white, 7 rainbow. Effect 15 uses bytes `0x56`–`0x57`. Effects 3, 15, 16 and 17 have no color.

Evidence: serializer `0x49b7b0`–`0x49b83e`, side lights `0x49b9e4`–`0x49ba19`, sleep choices `0x4119f0`. `ShowSideLED` is 0, so the Windows app hides side lights although the keyboard supports them. [web-driver-mk75 issue 4](https://github.com/sazedur-siam/web-driver-mk75/issues/4) swaps side brightness and speed, which did not match.

All effect, brightness and speed writes passed full readback and were restored.

## Effect names

In `KB.ini`, the first field of `LedOptN` is the effect ID and its name is `tc_kb_ledN` (same N, counters at `0x42ebc0` and `0x455300`). Row 19 (ID 21) is Self-define and row 20 (ID 0) is Off. `LedMask=0x22120` hides rows 6, 9, 14 and 18, counting from 0.

The manual lists 16 effects plus Off; the driver lists 18 plus Self-define and Off.

## Key colors and key map

- Colors are three 126-byte planes: red at 0, green at 126, blue at 252. The last 6 bytes of a read are left unchanged.
- Custom mode writes colors first, then settings (`0x49bfda`, `0x4998a0`).
- The tested keyboard has 91 keys in slots up to 95, including 0 Esc, 9 A, 12 F1, 35 Space, 81 Enter.
- Layers 0 (91 entries) and 1 (Fn, 41) are used; 2 and 3 are empty. Layer 4 is not a layer. The driver waits 50 ms between layer writes (`0x49bdb3`, `0x4991b0`).
- Key codes (`0x49a881`): `00 00 00 usage` for a key, `00 bits 00 00` for a modifier (bits 0–3 left Ctrl, Shift, Alt, Win; 4–7 right), all zero for off, `0d 00 00 00` for Fn.

## Music

The frame holds R, G, B for each of 126 slots (`0x48ccca`). The `R G B count slot…` format in the same program is for other devices.

- **Capture:** loopback, FFT of the left channel without a window, about 60 ms blocks (4096 frames at 48 kHz). `0x490350` takes power at 23 frequencies (`0x6190f0`) as `20*log10(power / 32767²)`.
- **Levels** (`0x458f20`, Auto Gain): threshold is the mean of the first 10 values; louder bands ×1.8, others ×0.5, capped at 100, averaged over 3 blocks.
- **Menu order:** stored at `0x44af00`, drawn by `0x48c360`, on a 20 ms tick.
- **Layout files:** mode 2 uses `flower.txt`, others `stream_h.txt`; modes 1 and 5 add `audiobar.txt`, mode 7 adds `happy.txt`.

| Mode | Code | Behaviour |
| --- | --- | --- |
| 1 | `0x48c9cc` | Ten bars from bands 1–8 (last two reuse band 1); color wave every 5th tick |
| 2 | `0x48da3a` | Rings open with band 1, falling at most 5 per tick |
| 3 | `0x48d8b5` | One bar per row, bands 1–6, 13 keys wide |
| 4 | `0x48d6da` | Band 2 (or 12) picks color and brightness, falling at most 10 per tick |
| 5 | `0x48cf8a` | Band 1 history of 23 values moves along the bars |
| 6 | `0x48d20c` | Circles on beats, random squares between |
| 7 | `0x48ccf0` | Three bars from bands 1, 1, 2 with a partly lit top |
| 8 | `0x48dbf4` | Row segments by band; all flash on a band 2 beat |
| 9 | `0x48e022` | Rows ripple from the middle |
| 10 | `0x48e514` | Sine wave scrolling 20° per tick |

All ten are ported in `mk75/music.py`, except that a circle test replaces the Windows ellipse drawing.

## Manual shortcuts

Fn + backslash changes the main effect. For side lights: Fn + Right Alt brightness, Fn + Right Ctrl speed, Fn + /? color, Fn + Right Shift mode. A settings read did not change after Fn + Right Alt.
