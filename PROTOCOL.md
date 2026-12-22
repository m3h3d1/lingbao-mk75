# MK75 protocol and investigation notes

## Build and evidence

- Installer: `LINGBAO Keyboard Driver Setup v2.0 20250716.exe` under `~/Downloads/dl/lingbao/17_driver_v2.0_win_1775879544404/`.
- Installer SHA-256: `0cd15d0b0aa3ae3409ba377ecce4b76555b231b0e2e4fb4381a423e7b1b53d97`.
- Extracted `app/OemDrv.exe` SHA-256: `ecc97d0c6a329fabb09ae9014a197bf985c24e53a9ce3b0e9db5e5c37accba25`.
- REA identified the installer as a Windows PE. Use `innoextract -d <scratch-directory> <installer>` to reproduce the Inno Setup extraction without running the installer.

| Finding | Evidence |
| --- | --- |
| The MK75 entry lists wired USB ID `258a:010c` and wireless ID `3554:fa09`. | `app/Dev/kb/MK75/KB.ini:2–10`. K75, K87, and K98 entries share these IDs, so the IDs alone cannot identify the model. |
| The MK75 entry defines five lighting levels, numbered 0 through 4. | `Light` and `LightHW` in `app/Dev/kb/MK75/KB.ini:27–28`. Effect brightness and speed fields passed wired USB readback. |
| The package ships a language setting in the local app-data directory. | `Appdir=BYCOMBO4` in `app/Cfg.ini` and bundled `localappdata/BYCOMBO4/lang.ini`. |
| The executable can read and write HID feature reports. | The imports in `app/OemDrv.exe` include `HidD_GetFeature` and `HidD_SetFeature`. Wired settings, color and music commands have separate evidence below. |

## Experiment 1: Brightness persistence

**Question:** Does one brightness change go to a Windows file, the keyboard itself, or both?

1. Connect the MK75 over USB with wireless mode off. Record the current lighting mode and brightness, then snapshot filenames and file hashes under `%LOCALAPPDATA%\BYCOMBO4`.
2. In the Windows app, change brightness by one step and apply it if prompted. Keep the lighting mode and other settings fixed. Compare files and hashes again after closing the app.
3. Power-cycle the keyboard and connect it to a host that is not running the LINGBAO app. Record whether the new brightness persists. Restore the original setting afterward.

**Status:** The listed package facts were checked against local files. Linux hardware results are recorded below. No Windows application test was run.

## Linux compatibility

See the [Linux compatibility plan](PLAN.md) for implementation steps and success checks.

Run `python3 lingbao-mk75/probe.py` from the workspace root to locate wired USB interface 1 and check access to its device node. With no options, the probe reads Linux device metadata only and needs no Python packages. For writes, use `--device` with the current path shown by the probe. This is an explicit selection because multiple keyboards share the USB ID.

Run `python3 lingbao-mk75/probe.py --read-config` from a host terminal that can open the HID node. The wired MK75 returned a validated 128-byte configuration ending in `5a a5` through the host execution environment. [Related wired protocol reference](https://github.com/SibteProf/keylux/blob/main/docs/PROTOCOL.md#config-block)

The tested MK75 appeared as `258a:010c BY Tech Gaming Keyboard` on `/dev/hidraw2`. Its USB revision was `2008`, with no serial number or HID unique ID. Other models share these IDs and there is no verified stronger filter. Interface 00 is a keyboard. Interface 01 advertises vendor Feature reports `0x05` (5 payload bytes) and `0x06` (519 payload bytes), excluding the report ID. The probe restricts wired operations to interface 01. Two processes using a temporary file confirmed that the second waited for the first to release its lock.

Linux detected the Bluetooth connection as `MK75 5.0` with ID `3554:fa07`, distinct from the configured wireless ID `3554:fa09`. Linux registered a keyboard input interface. Its HID descriptor also advertises a vendor-defined input/output report, ID `0x13`, with a 19-byte payload. This descriptor inspection sent no reports to the keyboard.

With the cable unplugged, settings reads on report `0x13` work: send `13 44 01`, zeros, then checksum `58`. The reply is the 128-byte settings block in 10 reports. Reports are often lost, so repeat the request and combine parts by index. A sleeping keyboard does not reply. Bytes 14 and 15 read `02 01` over Bluetooth, unlike the cable block, so never write one block over the other link.

A write also works by readback: send the block with command `0x04` in the same 10-report form and wait for a reply to each piece. One brightness byte was changed, read back and restored. The main lights were then seen going off at brightness 0 and coming back, with typing unaffected.

The 2.4 GHz receiver (`3554:fa09`, interface 01) accepts the same messages. It answered the first read in 0.1 seconds without commands `0x07` or `0x06`. A brightness write was seen turning the lights off, then restored. Byte 14 reads `01` there, against `00` on the cable and `02` over Bluetooth.

The request comes from the Windows receiver code. It sends 20-byte reports: `0x13`, command, package count, package index, length byte, 14 data bytes, then the sum of bytes 0–18. The log text in `OemDrv.exe` names `0x44` as `GetLED` and `0x04` as `SetLED` (`0x4941a0`, `0x494150`). Before reading settings over the receiver, the driver sends commands `0x07` and `0x06` (`0x40c2c3`, `0x40c36f`); reading over Bluetooth worked without them. Its "BT" label is set from a reply received through the receiver.

A search for the Bluetooth ID `fa07` found no text match in the extracted model INIs, translation XML, or printable strings in `OemDrv.exe`. The executable contains `VID_Wireless` and `PID_Wireless` strings, and imports `HidD_GetFeature` and `HidD_SetFeature`. The Bluetooth descriptor declares vendor input and output reports with no Feature report item. Windows app support over Bluetooth remains unverified. The probe reports Bluetooth and possible USB receiver matches from sysfs only. Neither wireless interface was present during wired testing. No receiver descriptor or wireless settings operation has been verified.

### Wired lighting code

Disassembly of `OemDrv.exe` links a lighting-related call site at `0x49967c` to the report-building function at `0x498f70`. The caller logs `SetLED failed` if the function fails. Inside that function, the branch at `0x499069` selects report ID `0x06` when the device field equals `0x18`, consistent with the MK75 configuration's `Fw=24`. The call to `HidD_SetFeature` at `0x4990df` passes 520 bytes, matching the wired descriptor's 519-byte payload plus the report ID. The device factory selects method table `0x6235cc` for this firmware at `0x40beea`.

Method `+0x6c` at `0x499650` passes the caller's length to the builder. The call at `0x49c631` supplies 128 bytes. At `0x498fb5` the builder reads the length, while `0x49903a` uses a separate delay argument. The constants 20 for command `0x04` and 7 for `0x08` are delays. The eight-byte header contains the report ID, command, group, zero, chunk count, chunk index and little-endian chunk length.

### Brightness mapping

The configuration loader passes the `LightHW` list to the parser at `0x411c61`, which fills the table at configuration offset `0x2e10`. The MK75 lists `0,1,2,3,4`, so adjacent levels 1 and 2 map to hardware values 1 and 2.

The serializer called at `0x49c5e6` looks up the per-effect brightness at `0x49b7ac` and writes it at `0x49b7cd`. The first value lands at offset `0x3a` in the larger settings block, with one brightness byte every two bytes. This serializer is chosen when `SubFw` is not 1. The MK75 configuration omits `SubFw` and the loader defaults it to 0 at `0x412220`. The serializer's loop also depends on a settings flag, so the offset alone does not establish the bytes sent for an actual brightness change.

The separate global-profile save call at `0x497238` reaches `0x495490`, which copies 254 profile bytes and passes report ID `0x06` to the writer at `0x495270`. The writer adds the report ID to a `0x407`-byte buffer and calls `HidD_SetFeature` with 1,032 bytes. That size differs from the connected wired MK75's 520-byte report, so this profile-save packet is unsuitable for a direct test on that interface. The remaining candidates are the delegated lighting method and the 520-byte report builder.

### Verified brightness command

The physical brightness change kept effect 15 active and changed configuration byte `0x56` from 1 to 4. The Linux command `python3 lingbao-mk75/probe.py --device /dev/hidraw2 --set-brightness 3` then changed that byte from 4 to 3 on the wired MK75. The full configuration readback matched the intended one-byte update, and a second write restored level 4. The user confirmed that the command works on the keyboard. It accepts levels 0–4 for effect 15 and verifies writes by reading back the entire block. Typing during the change is still unverified.

### Effect speed

The Windows configuration parser loads `SpeedHW` into the table at offset `0x2df0`. The serializer reads it at `0x49b7b3`, shifts it left four bits at `0x49b7c8`, and combines it with the existing lower four bits. For effect 15 this is configuration byte `0x57`. Run `python3 lingbao-mk75/probe.py --device /dev/hidraw2 --set-speed 2` to set speed, or `--read-config` to display the current level. On the wired MK75, setting speed from 4 to 3 changed the byte from `0x47` to `0x37`, and restoring speed 4 returned it to `0x47`. The full configuration readback matched each update. Brightness was 1 when read after reconnecting, whereas the earlier restored value was 4. Whether any physical setting changed between those reads is unknown, so brightness persistence is still unverified.

### Controlled reconnect test

On bus 003, USB device 015, the Linux command changed brightness from 1 to 2 and verified the full configuration. After a physical unplug and reconnect, Linux assigned USB device 016. The configuration still read brightness 2, effect 15, and speed 4. The reconnect check used a read command only. The function called immediately after the candidate Windows lighting write, `0x498720`, reads an in-memory member and performs no HID transfer on that path.

### Effect switching

Selecting effect 17 on the keyboard changed configuration byte `0x0a` from `0x0f` to `0x11`. The Linux utility switched from 17 to 15 and back to 17. Full readback matched a one-byte change in both directions. Use `python3 lingbao-mk75/probe.py --device /dev/hidraw2 --set-effect 15` or `--set-effect 17` from the workspace root.

Brightness and speed writes now support both effects. On effect 17, brightness at `0x5a` and speed in the high nibble at `0x5b` each passed a wired USB test from 4 to 3 and back to 4. Full readback matched on all four writes. Visual behavior for effect 17 still needs a manual check.

Effect 18 also passed live tests. Brightness at `0x5c` and speed in the high nibble at `0x5d` each changed from 4 to 3 and back to 4. Switching `18 → 17 → 18` changed and restored the mode-and-effect pair at `0x09–0x0a`. All six writes matched the full configuration readback using an explicit device path and one locked handle per operation. The original effect 18 configuration was restored.

Effects 1 and 12 both reported mode byte `0`. Switching `12 → 1 → 12` passed full readback. On effect 1, brightness at `0x3a` changed from 4 to 3 and back to 4, with full readback matching both writes. The starting effect 12 configuration was restored. Visual verification is pending.

All effects 1–18 passed full USB readback using mode byte 0 for 1–17 and 1 for 18. The mode byte used for 18 is historical. The Windows custom index refers to a different entry, as described below. Effect 13 brightness and speed each passed `4 → 3 → 4` readback. The starting effect 15 configuration was restored byte for byte. Visual verification is tracked separately.

Brightness and speed also passed full USB readback on effects 2, 3, 5, 6, 8–12, 14, and 16. Each setting was changed by one step and restored. The starting effect 15 configuration was restored byte for byte. Effects 4 (Flash away) and 7 (Ripples shining) later passed readback for brightness, speed and color, and effect 0 (Off) for selection, and effect 1 supports selection and brightness. Visual confirmation is tracked separately from settings readback.

### Catalog and profiles

The first field in each `Dev/kb/MK75/KB.ini` entry `LedOptN` is the device effect ID. The name is `tc_kb_ledN` with the same N: the driver builds these keys with a counter at `0x42ebc0` and `0x455300`. Row 19 (ID 21) is Self-define and row 20 (ID 0) is Off. An earlier version used the second field, an animation number, and so gave most effects the wrong name. A driver name alone does not establish visible behavior. `LedMask=0x22120` hides rows 6, 9, 14 and 18 (bits count from 0). The user saw that these four names do not match the keyboard and that the others do.

The wired profile test saved effect 7, loaded effect 15 with brightness 3 and speed 0, and saw only offsets `0x0a`, `0x56`, and `0x57` change. Reloading the original levels for effect 15 and then the saved effect 7 restored all 128 configuration bytes and 384 palette bytes. Profile version 1 stores one active effect and its supported levels.

### Key map for custom lighting

`python3 lingbao-mk75/probe.py --read-key-map` reads the wired keyboard matrix using command `0x83`. The MK75 returned a 520-byte report with four-byte slot records and a terminal `5a a5` signature. The utility prints populated slots and their raw records. The configuration matched before and after the query. Each LED name needs a separate visual check. [Related protocol reference](https://github.com/SibteProf/keylux/blob/main/docs/PROTOCOL.md#led-index-map)

The wired reply to `06 86 00 00 01 00 80 01` contains 384 bytes after its header. A 378-byte read returned the same prefix. Earlier Linux code split the 384 bytes into three 128-byte planes. A write under effect 4 read back as green slot 0 under that interpretation, but Esc continued showing the same effect as its neighbors. In custom mode a different key appeared green. The corrected layout places green slot 0 at offset 126, so the earlier write at offset 128 actually addressed slot 2.

The Windows matrix matches USB slot records at 0 (Esc), 9 (A), 12 (F1), 14 (W), 15 (S), 21 (D), 35 (Space), 81 (Enter), 83 (Left Arrow), 88 (Up Arrow), 89 (Down Arrow), and 95 (Right Arrow). The tested device has 91 populated records through slot 95. All 74 CLI key names were cross-checked against the MK75 profile's virtual-key and slot fields. Custom mode visually confirmed Esc, A, F1, Space, Enter, WASD, and all four arrow keys. The tests used separate colors, and the original profile and full palette were restored and verified each time.

### Key layers

Byte 2 of the `0x83` request selects the layer. The driver loops over layers 0–3 (`0x49bdb3`), and each returned a stable 512-byte block ending in `5a a5`. The tested keyboard has 91 entries on layer 0, 41 on layer 1 (Fn), and none on layers 2 and 3. Layer 4 returned changing data without the end marker, so it is not a layer. Reading them left settings and colors unchanged.

Command `0x03` writes one layer with the same header as the read: `06 03 LL 00 01 00 00 02`, then 512 bytes. The driver does this at `0x4991b0` and `0x49be19`, waiting 50 ms between layers. All four layers were written back unchanged and matched on readback.

### Key codes

Each layer has one four-byte code per slot: `00 00 00 usage` for a normal key, `00 bits 00 00` for a modifier (left Ctrl, Shift, Alt, Win are bits 0–3, the right-hand ones 4–7), and `00 00 00 00` for a disabled key (`0x49a881`). `0d 00 00 00` is Fn. All 80 remappable keys on the tested keyboard matched the standard USB usage codes. Changing Caps Lock to Esc, off and back changed only slot 3 of layer 0.

### Custom-color apply path

The Windows UI marks a group dirty when selecting custom mode at `0x430604` (update mask `0x12`). Changing a color at `0x4308dc` sets the group bit and queues `0x10` at `0x43091b`. Apply at `0x4312f3` uses `0x52` for the custom entry. At `0x49bfda` the device writer tests `0x20` or `0x10` with a matching custom index, then checks the dirty group. It sends colors before configuration when both change.

At `0x49c190`, device method `+0x74` resolves to `0x4998a0` and sends group 0 with command `0x06`. The Windows buffer uses three 126-byte planes in `GameRGBIndex=0,1,2` order. Linux reads all 384 bytes, writes only the first 378, then verifies all 384 including the six untouched trailing bytes.

### Effect 21 catalog entry

`GaoshouIndex=18` is a zero-based index. The loader at `0x412f82` reads the one-based `LedOpt19=21,0,0,0,0,0,0` and stores its first field at record offset 2. At `0x49b757` the serializer compares the index to set configuration byte 9. At `0x49b767` it copies the record's effect ID into byte 10. Byte 11 is the group base `0x20` plus zero. The Linux label for 21 comes from the live experiment. Its Windows translation is blank.

A wired test started at `00 07 20` in offsets 9–11. Selecting `01 15 20` by itself displayed only some keys. A second test sent the following 520-byte Feature reports, zero padded after the payload.

| Header | Payload |
| --- | --- |
| `06 06 00 00 01 00 7a 01` | 378 bytes. Offsets 35, 126 and 261 held `0x60`, all others zero. |
| `06 04 00 00 01 00 80 00` | Original 128-byte configuration with offsets 9–11 set to `01 15 20`. |

The user confirmed green Esc, blue A, red Space, purple F1, blue Enter, green Right Arrow, and distinct colors on WASD and all four arrows. They reported normal typing during the first test. Both blocks matched the original after restoration. In a separate CLI test `--set-color Esc 006060` in mode 21 turned Esc cyan immediately and left other keys unchanged. A temporary `#00cc00` on Esc persisted across unplug and reconnect. The saved custom and effect profiles were then reloaded. A final byte-for-byte check after that restore was interrupted by the device node disappearing.

### Music and side lighting

The MK75 sets `ShowRtEffect=1`. The loader at `0x412017` enables the renderer at `0x48f15a`. The audio worker at `0x48efd0` processes host audio in a loop with a 20 ms delay and a local exit flag.

One Windows renderer branch at `0x48ebde` packs three color bytes, a key count and that many one-byte slot numbers. Another at `0x48ec5c` sends three zero bytes. The call at `0x48e8af` uses method `+0x40`, which resolves to variable-length command `0x08` at `0x49a360` in the wired device table. The model omits `MusicRGBIndex`, so the loader at `0x412992` falls back to `RGBIndex=0,1,2`. A reversible wired test sent the single-key frame `06 08 00 00 01 00 05 00` with a five-byte payload `RR 00 00 01 00` to slot 0. A generated tone made Esc pulse red and silence turned it off. The Linux `--music-pulse` command captures the default speaker monitor through `parec` and `pactl`. With Spotify playing, Esc lit red. Pausing playback turned it off and resuming lit it again. Ctrl+C sent a zero-intensity frame and restored the starting effect. The MK75 package contains four audio key-group assets: `audiobar.txt`, `flower.txt`, `happy.txt`, and `stream_h.txt`. The Windows renderer selects among them by internal state, but a complete mapping to all ten UI labels is not yet established. The other nine submodes are not implemented.

The MK75 omits `ShowSideLED` (default 0, `0x4121a7`), so the Windows app hides the side-light menu. The keyboard still uses the settings block fields written by `0x49b9e4`–`0x49ba19` for other models. The log call at `0x49ba3a` names them.

| Offset | Field | Values |
| --- | --- | --- |
| `0x12` | mode | 0 off, 1 rainbow, 2 changing colors, 3 steady, 4 breathing |
| `0x13` | color | 0 red, 1 green, 2 blue, 3 yellow, 4 purple, 5 cyan, 6 white; 7 turns the lights off |
| `0x14` | brightness | 0 (off) to 4 |
| `0x15` | speed | 0 (slow) to 4 |

On the MK75, writing these with command `0x04` changed the side lights: all five modes, brightness 0, 2 and 4, speed 0 and 4, and color 7 were watched. [web-driver-mk75 issue 4](https://github.com/sazedur-siam/web-driver-mk75/issues/4) lists brightness and speed in the other order, which did not match.

After Fn + Right Alt, readbacks at 0, 5, 15 and 30 seconds were unchanged. Whether a later settings write replaces an Fn change has not been confirmed.

### Effect color, sleep and debounce

Taken from the settings serializer at `0x49b7b0`–`0x49b83e` and checked by cable readback.

| Setting | Offset | Values |
| --- | --- | --- |
| Effect color | Low half of the effect's speed byte | 0 red, 1 green, 2 blue, 3 yellow, 4 purple, 5 cyan, 6 white, 7 rainbow |
| Debounce | `0x03` | 0–4, shown as 1–5 by the Windows app (`0x4632cf` adds one) |
| Tap | `0x16` | Not used by this utility |
| Sleep | `0x18` | Seconds / 30, 0 for never |

The default sleep choices are built at `0x4119f0`: 30, 60, 90, 120, 180, 240, 300, 600, 900 and 1200 seconds. The Windows text says sleep applies in wireless mode only. The driver log names byte `0x16` Tap, so it is not a sleep switch as web-driver-mk75 issue 4 says. This serializer does not write byte `0x02`. The color order comes from other projects; the user checked it by eye on effect 12. Effects 3, 15, 16 and 17 have no color in the MK75 `KB.ini`.

### Battery

Feature report `06 87 02 00 01 00 02 00` returns two bytes: percent, then state (`01` on battery, `10` charging, `11` fully charged). The MK75 answered `64 11` over the cable and `64 01` through the receiver, where the request is `0x4a`. State `10` and Bluetooth are not confirmed here.

### Key colors through the receiver

Request `0x42` returns the 378 color bytes (126 red, 126 green, 126 blue) in 27 pieces, and `0x02` writes them in the same form. One key was changed, read back and restored; each write took 0.7 seconds. Effect 21 was selected by changing only bytes 9 and 10 of the block read through the receiver, then restored. Never send a block read over the cable: [keylux](https://github.com/SibteProf/keylux/blob/main/docs/PROTOCOL.md) reports a keyboard that stopped typing and needed new firmware.

### Music mode code

These findings come from reading `OemDrv.exe`. All ten modes are ported in `music.py`. With the current frame format, mode 1 spread across the keyboard. Observations made with the earlier grouped format do not apply.

- **Menu order.** `0x44af00–0x44afd7` stores each item's zero-based index, labelled `tc_music_mode<index+1>`, and `0x44a9f1` copies it to the mode variable `0x66f9ac`. The renderer `0x48c360` branches on it: 1 at `0x48c9cc`, 2 at `0x48da3a`, 3 `0x48d8b5`, 4 `0x48d6da`, 5 `0x48cf8a`, 6 `0x48d20c`, 7 `0x48ccf0`, 8 `0x48dbf4`, 9 `0x48e022`, 10 `0x48e514` (numbers are menu order).
- **Layouts.** Mode 2 loads `flower.txt`, all others `stream_h.txt`. Modes 1 and 5 add `audiobar.txt`, mode 7 adds `happy.txt` (`0x48c7bc–0x48c938`).
- **Capture.** WASAPI loopback, FFT of the left channel without a window, in blocks of the next power of two above 60 ms (4096 frames at 48 kHz). `0x490350` takes the power at the 23 frequencies listed at `0x6190f0` and converts it to `20*log10(power / 32767²)`.
- **Levels.** `0x458f20` with Auto Gain (on by default): the threshold is the mean of the first 10 raw values, louder bands are multiplied by 1.8 and others by 0.5, capped at 100, then averaged over 3 blocks.
- **Mode 1.** Ten bars of `audiobar.txt` use bands 1–8, and the last two reuse band 1. A bar lights `ceil(level*segments/100)` segments. Every fifth 20 ms tick, `0x48bf60` moves a red, blue, green wave across the `stream_h.txt` columns (multi-colour is the default).
- **Mode 5** (`0x48cf93`). Each tick shifts band 1 into a 23-entry history, and bar `i` of `audiobar.txt` shows entry `i`. The colour wave advances every second tick.
- **Mode 7** (`0x48ccf9`). The three bars of `happy.txt` use bands 1, 1 and 2. `0x48c2d0` gives the lit segments and the remainder, which scales the top segment's colour. The wave advances every fifth tick.
- **Mode 2** (`0x48da44`). `flower.txt` rings open with band 1, which falls by at most 5 per tick; the outer ring is dimmed. `0x48c0c0` gives a six-colour wave, advanced every second tick.
- **Mode 3** (`0x48d8c2`). One bar per keyboard row (rows found by `0x41e1e0`) using bands 1–6, every row limited to the first row's 13 keys.
- **Mode 4** (`0x48d6e3`). Band 2, or band 12 when silent, picks one of seven colours and its brightness for all keys; it falls by at most 10 per tick.
- **Mode 6** (`0x48d215`). When band 1 turns down at 50 or more, a circle of radius up to `band*2` grows from a random centre; a key's brightness follows how many corners are inside. Otherwise two random squares every third tick.
- **Mode 8** (`0x48dbfd`). Each row grows a segment sized by its band, or fills at once. When band 2 turns down at 60 or more, all keys flash for two frames.
- **Mode 9** (`0x48e02b`). Rows flicker outwards from the middle; a band of 50 or more starts a ripple. A beat on band 1 blanks two frames.
- **Mode 10** (`0x48e59c`). Lights the keys under a sine wave with height from band 1, scrolling 20 degrees per tick.
- **Not copied.** The single-colour and brightness settings, and GDI's exact ellipse edge (a circle test is used).
- **Frame.** Command `0x08` with 378 bytes: R, G, B for each of 126 slots. `0x48ccca` picks this when device field `+0x234` is 1, which the MK75 class sets at `0x498d4e`. The grouped `R G B count slot…` format belongs to other devices; sent here, its bytes painted slots in order from the left. [keylux](https://github.com/SibteProf/keylux/blob/main/docs/PROTOCOL.md) reports the same layout, a floor of about 45 ms between writes (faster writes block key input) and a 400 ms wait after a configuration write. On the MK75, the full frame spread mode 1 across the keyboard instead of only the left side.

### User manual observations

The supplied [MK75 user manual](../lingbao%20mk75%20manual.pdf) documents 16 built-in main-key RGB modes plus Off, selected by Fn + backslash. It describes driver-assisted music lighting with 10 selectable submodes and custom colors. It also says some dynamic modes may ignore color changes. These are user-facing claims and do not establish which Linux HID command implements them.

The manual describes decorative side lighting separately. Fn + Right Alt changes brightness in a five-step cycle, and the user confirmed all five steps. Fn + Right Ctrl changes side-light speed, Fn + /? changes its color, and Fn + Right Shift changes its mode. The host-side settings are described under Music and side lighting.

The manual lists 81 keys plus a knob. The wired key-map response has populated slots through 95, including gaps. Use numeric slots for keys without a verified name. The manual's built-in count (16 plus Off) also differs from the Windows driver list of 18 regular effects plus Self-define (21) and Off (0), so retain those as separate catalogs pending a hardware comparison.
