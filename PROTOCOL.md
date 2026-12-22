# MK75 protocol and investigation notes

## Build and evidence

- Installer: `LINGBAO Keyboard Driver Setup v2.0 20250716.exe` under `~/Downloads/dl/lingbao/17_driver_v2.0_win_1775879544404/`.
- Installer SHA-256: `0cd15d0b0aa3ae3409ba377ecce4b76555b231b0e2e4fb4381a423e7b1b53d97`.
- Extracted `app/OemDrv.exe` SHA-256: `ecc97d0c6a329fabb09ae9014a197bf985c24e53a9ce3b0e9db5e5c37accba25`.
- REA identified the installer as a Windows PE. Use `innoextract -d <scratch-directory> <installer>` to reproduce the Inno Setup extraction without running the installer.

| Finding | Evidence |
| --- | --- |
| The MK75 entry lists wired USB ID `258a:010c` and wireless ID `3554:fa09`. | `app/Dev/kb/MK75/KB.ini:2–10`. K75, K87, and K98 entries share these IDs, so the IDs alone cannot identify the model. |
| The MK75 entry defines five lighting levels, numbered 0 through 4. | `Light` and `LightHW` in `app/Dev/kb/MK75/KB.ini:27–28`. The relationship between these fields and saved brightness still needs verification. |
| The package ships a language setting in the local app-data directory. | `Appdir=BYCOMBO4` in `app/Cfg.ini` and bundled `localappdata/BYCOMBO4/lang.ini`. |
| The executable can read and write HID feature reports. | The imports in `app/OemDrv.exe` include `HidD_GetFeature` and `HidD_SetFeature`. The brightness code path remains unverified. |

## Experiment 1: Brightness persistence

**Question:** Does one brightness change go to a Windows file, the keyboard itself, or both?

1. Connect the MK75 over USB with wireless mode off. Record the current lighting mode and brightness, then snapshot filenames and file hashes under `%LOCALAPPDATA%\BYCOMBO4`.
2. In the Windows app, change brightness by one step and apply it if prompted. Keep the lighting mode and other settings fixed. Compare files and hashes again after closing the app.
3. Power-cycle the keyboard and connect it to a host that is not running the LINGBAO app. Record whether the new brightness persists. Restore the original setting afterward.

**Status:** Static inspection complete for the entries above. The Windows test is pending.

## Linux compatibility

See the [Linux compatibility plan](PLAN.md) for implementation steps and success checks.

Run `python3 lingbao-mk75/probe.py` from the workspace root to locate wired USB interface 1 and check access to its device node. With no options, the probe reads Linux device metadata only and needs no Python packages. For writes, use `--device` with the current path shown by the probe. This is an explicit selection because multiple keyboards share the USB ID.

Run `python3 lingbao-mk75/probe.py --read-config` from a host terminal that can open the HID node. The wired MK75 returned a validated 128-byte configuration ending in `5a a5` through the host execution environment. The next comparison is to collect another snapshot after changing brightness by one step on the keyboard, then restore the original level. [Related wired protocol reference](https://github.com/SibteProf/keylux/blob/main/docs/PROTOCOL.md#config-block)

The host terminal probe found the wired MK75 at `/dev/hidraw2` and reported read/write permissions for the current user. Recheck the node after reconnecting. This confirms the probe's access check. No HID report was sent or received during the check.

With the MK75 connected by cable, Linux reports `258a:010c BY Tech Gaming Keyboard`, matching the wired ID in `KB.ini`. USB interface 0 has a standard keyboard descriptor. Interface 1 advertises vendor-defined HID Feature reports `0x05` (5-byte payload) and `0x06` (519-byte payload), with lengths excluding the report ID. This makes interface 1 a candidate for configuration. The descriptor does not identify a brightness command. Linux exposes the descriptors in sysfs, but the current command environment has no `/dev/hidraw*` nodes for sending reports.

Linux detected the Bluetooth connection as `MK75 5.0` with ID `3554:fa07`, distinct from the configured wireless ID `3554:fa09`. Linux registered a keyboard input interface. Its HID descriptor also advertises a vendor-defined input/output report, ID `0x13`, with a 19-byte payload. Its purpose is still unknown. This descriptor inspection sent no reports to the keyboard.

A search for the Bluetooth ID `fa07` found no text match in the extracted model INIs, translation XML, or printable strings in `OemDrv.exe`. The executable contains `VID_Wireless` and `PID_Wireless` strings, and imports `HidD_GetFeature` and `HidD_SetFeature`. The Bluetooth descriptor declares vendor input and output reports with no Feature report item. Windows app support over Bluetooth remains unverified. There is no visible `/dev/hidraw*` node in the current command environment, although the descriptor is readable through sysfs.

### Wired lighting code

Disassembly of `OemDrv.exe` links a lighting-related call site at `0x49967c` to the report-building function at `0x498f70`. The caller logs `SetLED failed` if the function fails. Inside that function, the branch at `0x499069` selects report ID `0x06` when the device field equals `0x18`, consistent with the MK75 configuration's `Fw=24`. The call to `HidD_SetFeature` at `0x4990df` passes 520 bytes, matching the wired descriptor's 519-byte payload plus the report ID. This identifies a candidate lighting path. The mapping from the UI brightness level to a payload byte is still unverified, so no report has been sent.

Focused decompilation in Ghidra 12.2 confirmed that the caller at `0x499650` passes a 20-byte settings buffer to the report builder and that the builder also calls `HidD_GetFeature` with the same report size. The remaining static task is to trace where that 20-byte buffer is populated.

The device method table at `0x6235cc` points to `0x499650` at offset `0x6c`. The report builder copies the 20-byte settings buffer into the report after its eight-byte header. This narrows the search to callers of that method-table slot that construct the settings buffer.

### Brightness mapping

The configuration loader passes the `LightHW` list to the parser at `0x411c61`, which fills the table at configuration offset `0x2e10`. The MK75 lists `0,1,2,3,4`, so adjacent levels 1 and 2 map to hardware values 1 and 2.

The serializer called at `0x49c5e6` looks up the per-effect brightness at `0x49b7ac` and writes it at `0x49b7cd`. The first value lands at offset `0x3a` in the larger settings block, with one brightness byte every two bytes. This serializer is chosen when `SubFw` is not 1. The MK75 configuration omits `SubFw` and the loader defaults it to 0 at `0x412220`. The serializer's loop also depends on a settings flag, so the offset alone does not establish the bytes sent for an actual brightness change.

**Implication:** Offset `0x3a` lies outside the 20 bytes copied by the candidate method at `0x499650`. The next trace needs to identify the concrete device method used for the MK75 when it sends the larger settings block. The observed offset is a settings-block offset, with no verified mapping to a wired USB report byte yet.

The device factory branches on firmware type `0x18` at `0x40bdb3` and assigns method table `0x6235cc` at `0x40beea`, consistent with the MK75 configuration. The lighting method at `0x499650` forwards to the same method slot on a secondary object when its pointer at offset `0x23c` is set. Trace when that pointer is assigned before treating the 20-byte fallback as the final wired command.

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

Effects 1 and 12 both reported mode byte `0`. Switching `12 → 1 → 12` passed full readback. On effect 1, brightness at `0x3a` changed from 4 to 3 and back to 4, with full readback matching both writes. The starting effect 12 configuration was restored. The utility currently enables selection only for effect 12 and selection plus brightness for effect 1. Visual verification is pending.

The loader stores `GaoshouIndex` at device configuration offset `0x2ea4` (store at `0x4129d8`). The serializer compares the active effect index to that value at `0x49b757` and writes the equality flag to configuration byte `0x09` at `0x49b764`. The MK75 sets `GaoshouIndex=18`. Selecting every effect from 1 through 18 passed full USB readback with this mapping. Effect 13 brightness and speed each passed `4 → 3 → 4` readback. The starting effect 15 configuration was restored byte for byte. Effect 21's disabled catalog entry is documented below; visual verification for the effects remains open.

Brightness and speed also passed full USB readback on effects 2, 3, 5, 6, 8–12, 14, and 16. Each setting was changed by one step and restored. The starting effect 15 configuration was restored byte for byte. Effects 4 (Self-define) and 7 (Off) support selection only, and effect 1 supports selection and brightness. Visual confirmation is tracked separately from settings readback.

### Key map for custom lighting

`python3 lingbao-mk75/probe.py --read-key-map` reads the wired keyboard matrix using command `0x83`. The MK75 returned a 520-byte report with four-byte slot records and a terminal `5a a5` signature. The utility prints populated slots and their raw records. The configuration matched before and after the query. This establishes the key map, while the mapping from keys to controllable LEDs still needs a hardware test. [Related protocol reference](https://github.com/SibteProf/keylux/blob/main/docs/PROTOCOL.md#led-index-map)

The color-table reader in `OemDrv.exe` sets command `0x86` at `0x499a24`. The wired MK75 accepted `06 86 00 00 01 00 80 01` and returned a 392-byte reply. The 384-byte payload is exposed by `--read-colors` as 128 RGB entries, using the separate channel planes documented for the related wired protocol. The lighting configuration matched before and after this query. The channel interpretation and slot-to-LED mapping still need visual confirmation on the MK75. [Related color protocol](https://github.com/SibteProf/keylux/blob/main/docs/PROTOCOL.md#three-colour-paths)

With effect 4 active, a 520-byte Feature report starting with `06 06 00 00 01 00 80 01` updated the saved color table. Slot 0 changed from `#ff0000` to `#004000` and every other slot matched the baseline. The full color table and original effect were restored and verified by readback.

A read-only comparison matched the Windows MK75 layout and the hardware key matrix at slots 0 (Esc), 9 (A), 12 (F1), 35 (Space), 81 (Enter), and 95 (Right Arrow). With effect 4 active, saved color slot 0 read back as `#004000` after the user ran the command. The matrix and configuration reads do not establish which physical LED rendered that color.

The user observed that Esc continued showing the same effect as the other keys with effect 4 and saved slot 0 set to green. This verifies storage only. The next trace is to follow the Windows per-key preview or apply action to determine which conditions cause the device to render the saved table. The executable has a separate path at `0x49a360` that passes command `0x08` to the report builder. Its relationship to the MK75 preview is still unverified. Keep writes addressed by numerical slot until rendering and the physical LED mapping are established.

Another Windows lighting path at `0x49c190` calls device method slot `0x74` with 378 bytes. For the MK75 method table, that slot resolves to `0x4998a0`, which uses command `0x06` when it handles the call directly. On the wired keyboard, reading 378 bytes via `0x86` returned the first 378 bytes of the existing 384-byte table exactly. The shorter read does not repack the channels. This rules out interpreting a successful short read as evidence of a different color layout. The configuration was identical before and after the comparison.

The 378-byte send is conditional. At `0x49bfda–0x49c006`, the app compares its active effect index with `GaoshouIndex` (18 on the MK75). It enters the color-group writer when the update mask has bit `0x20`, or when bit `0x10` is set and the index matches. The code around `0x49c14d` treats its outgoing buffer as three planes spaced 126 bytes apart. This is evidence about the Windows write buffer, independent of how the device returns stored data.

The operation at `0x49a360` passes a seven-byte payload for command `0x08`. A separate color-sized routine at `0x495b30` sends 382 bytes with report ID `0x08` to a different handle. Neither establishes a preview command for the wired MK75 interface, which advertises Feature reports `0x05` and `0x06`. Trace the source of the `0x10` and `0x20` update flags and the color-group index before choosing a hardware test.

### Custom-color apply path

Further static tracing of `OemDrv.exe` separates the two operations:

- The seven-byte operation at `0x49a360` calls the shared builder at `0x498f70` with command byte `0x08`. For the MK75 firmware path, that builder uses HID Feature report ID `0x06`; `0x08` is its internal command value, not the HID report ID. The operation's UI meaning is still unknown.
- The 378-byte path at `0x49c190` obtains and serializes configured color groups, then invokes device method slot `0x74` once per group. Its buffer has three 126-byte channel planes. The MK75 method table resolves the slot to `0x4998a0`, which uses internal command `0x06` through the same report builder and transfers one 520-byte Feature report per group. This grouped Windows operation has not been tested on the keyboard. Linux's tested save command writes and verifies the full 384-byte color table, so its readback does not prove this shorter grouped operation renders colors.
- The color-group path runs when update-mask bit `0x20` is set, or bit `0x10` is set while the active effect equals the MK75's `GaoshouIndex` (18). It also checks a per-group dirty bit before building a report. Static evidence does not identify which UI action sets these flags or whether the seven-byte operation is a preview.

**Result:** do not add a preview command or claim visible per-key control yet. Saved slot writes are verified as persistent table storage only. The next required evidence is the UI callback that marks a color group dirty and selects update flags, followed by a reversible visual test on the keyboard.

### Effect 21 catalog entry

The MK75 INI lists `LedOpt19=21,0,0,0,0,0,0`, and the English translation for `tc_kb_led21` is empty. The Windows driver therefore exposes no name or enabled controls for this entry. Keep effect 21 out of the Linux control range until separate device evidence shows that it is selectable.

### User manual observations

The supplied [MK75 user manual](../lingbao%20mk75%20manual.pdf) documents 16 built-in main-key RGB modes plus Off, selected by Fn + backslash. It describes driver-assisted music lighting with 10 selectable submodes and custom colors. It also says some dynamic modes may ignore color changes. These are user-facing claims and do not establish which Linux HID command implements them.

The manual describes decorative side lighting separately. Fn + Right Alt changes side-light brightness, Fn + Right Ctrl changes side-light speed, Fn + /? changes its color, and Fn + Right Shift changes its mode. The current Linux utility only addresses the wired configuration interface used for main lighting. Side-light commands and their reports remain unverified.

The manual lists 81 keys plus a knob. The wired key-map response has populated slots through 95, including gaps. Keep raw slot numbering until the LED mapping is visually checked. The manual's built-in count (16 plus Off) also differs from the Windows driver list of effects 1–18 plus Self-define and Off, so retain those as separate catalogs pending a hardware comparison.
