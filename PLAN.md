# LINGBAO MK75 Linux compatibility plan

## Current status

- **Completed on wired USB** — effect catalog, safer device selection, serialized reads and writes, profile backup and restore, and custom mode 21. Esc, A, and Space were confirmed visually with normal typing. The CLI restored both the 128-byte settings block and the 384-byte color table. See the [verified sequence](PROTOCOL.md#effect-21-catalog-entry) and [usage](README.md).
- **Remaining on wired USB** — visual checks of the ported music modes (see [README](README.md#host-audio-lighting)), the typing stall when a mode stops, and further visual checks. All 74 CLI key names match the Windows profile, with Esc, A, F1, Enter, Space, WASD and all four arrow keys visually confirmed. Custom color persistence across reconnect passed. Hardware side shortcuts work. Software side-light reports remain unidentified.
- **Wireless** — detection only. Bluetooth was seen previously. The receiver ID comes from the Windows profile. Neither transport has a verified settings command.

## Implementation queue

Tasks 1–4 passed the checks below. Continue with tasks 5–7 as each device or observation becomes available.

| Order | Implementation task | Prerequisite and completion check |
| --- | --- | --- |
| 1 | Add a device-free `--list-effects` command in `probe.py`. Match names to the shipped MK75 profile and derive supported controls from `protocol.py`. | Compare every row with the profile and the existing control ranges. Label names as driver names and verify the command works without a keyboard. |
| 2 | Improve errors in `probe.py` for ambiguous matches, stale paths, missing permissions, and disconnects. Keep explicit selection and hold the lock from request through readback. | Exercise those failures with simulated devices. Document whether the read-only USB and HID metadata distinguish this model. Verify that concurrent requests to one device run in order. |
| 3 | Add `--save-profile FILE` and `--load-profile FILE` for the active effect and its verified brightness and speed. Validate the whole file before any device write. Build the update from the live configuration under one lock, then verify the result by readback. | Test valid and invalid profiles, unsupported controls, and preservation of unrelated settings. On hardware, save a baseline, apply a different profile, then restore and verify the baseline. Add palette support after its restore procedure is verified. |
| 4 | Add key names to the working per-key command using a table of visually verified LED slots. | Depends on the per-key implementation above. Check Esc, A, and Space on hardware, reject unknown names before writing, and verify numeric slots still work. |
| 5 | Implement side lighting in small steps. Use the manual shortcuts one at a time with before-and-after snapshots, then add mode, color, brightness, and speed controls for the fields that can be verified. | Confirm the report and field for each control on the wired MK75. A write must change the intended side lighting, preserve main lighting, and allow restoration. |
| 6 | Implement one music mode first. Trace whether the Windows app selects a firmware mode or streams audio-driven frames. Add host audio input only if the verified path requires it, then verify and add the remaining modes. | Confirm one mode responds to a known audio sample and that stopping restores the previous lighting. Record which of the 10 documented modes pass the same check. |
| 7 | Add transport detection for Bluetooth and the 2.4 GHz receiver after identifying each interface. Implement one verified settings read on each transport before adding its supported writes. | Test using each transport with the wired cable disconnected. Verify replies and restoration independently for Bluetooth and the receiver. |

For each wired feature, update the usage in `README.md`, record the hardware observations in `PROTOCOL.md`, and run `python3 -m unittest -v` after implementation. Keep packet checks and visual observations explicit in the results.

## Implementation handoff for Luna

Work in `lingbao-mk75/`. Use Python's standard library and the existing CLI and HID helpers. A–C are complete. Keep their checks as regression tests. Use mocks for HID operations in unit tests and report live hardware results separately.

### A. Effect catalog

1. In the extracted Windows package, read `Dev/kb/MK75/KB.ini` and `Text/en/text.xml` (UTF-16). Pair the first field of each `LedOpt` entry with the `tc_kb_ledN` translation selected by its second field. Record the source in `PROTOCOL.md`.
2. Add `--list-effects` to the mutually exclusive options in `probe.py`. Handle it before scanning sysfs. Print one row per ID in `EFFECT_MODES` with the driver name and the supported brightness and speed controls. Use `BRIGHTNESS_EFFECTS` and `SPEED_EFFECTS` directly.
3. Test through the CLI with no device access. Expect 18 regular rows followed by verified custom mode 21 in ID order, 4 labeled Self-define, 7 labeled Off, brightness only for 1, and no brightness or speed for 4 and 7. Check that combining it with another operation exits with status 2.

### B. Device selection and errors

1. In `probe.py`, validate the explicit `--device` requirement before discovery for all writes. Keep the current USB ID and interface filters. If discovery returns several candidates, require a selection. If an explicit path is absent from the candidates, tell the user to rerun discovery.
2. Handle permission failures and a disappearing node at open, lock, and HID operations. Include the selected path and operation in errors. Keep one exclusive lock from the first HID request through the final readback. After a write with failed readback, report that the result could not be verified and let the user read the current state before retrying.
3. Mock discovery and the device handle to check zero matches, two matches, stale paths, denied access, and a disconnect during readback. Assert no HID calls on selection or open failures, and assert lock acquisition precedes HID calls. Exercise two local processes with a temporary file if checking lock ordering without hardware.
4. Compare USB metadata from the MK75 with the shared model IDs already listed in `PROTOCOL.md`. Use a stronger filter only if evidence establishes a distinguishing field. Add a README walkthrough for USB connection, access, discovery, and rediscovery after unplugging.

### C. Save and restore a lighting profile

1. Add mutually exclusive `--save-profile FILE` and `--load-profile FILE` options. Use JSON with `version: 1`, `effect`, and `brightness` and `speed` only where supported for that effect. Save reads the current active effect under the device lock. Reject unknown mode bytes and unsupported level values when exporting. For effect 21 include a map of colors keyed by populated slot. Create the output file exclusively so an existing backup is preserved.
2. On load, validate the whole file before opening the device. Compare the validated custom slot list with the connected keyboard before writing. Reject malformed JSON, wrong object shape or version, missing or extra fields, boolean values in integer fields, unknown effects, and levels outside 0–4. Require `--device` and validate the live configuration as for a normal write.
3. In `protocol.py`, reuse the configuration update path to build one report from the live block. Set bytes 9–10 for the target effect, use offset `0x3a + 2 * (effect - 1)` for its brightness, and preserve the low nibble of the speed byte. Use the target effect's control ranges. Keep existing individual CLI commands working, skip an identical update, and verify the full block after the single write.
4. Test malformed and valid profiles, a different starting and target effect, effect 1 without speed, effects 4 and 7 without levels, existing output files, identical profiles, preserved byte fields, and failed readback. On USB hardware, save the starting state, change a supported setting, reload the profile, and compare the entire configuration to the baseline.

### D. Hardware tasks

| Feature | Procedure and checks |
| --- | --- |
| Per-key rendering | **Complete.** See the [visual experiment](PROTOCOL.md#effect-21-catalog-entry). Record the exact report ID, command, address, payload length, mode changes, and operation order. Capture a baseline, observe a distinct color on the intended key and normal typing, then restore and compare both blocks. Add a packet fixture from the verified sequence and test invalid slots and restoration failures before exposing the CLI. |
| Key names | **Complete: 74 names cross-checked against the MK75 profile.** Esc, A, F1, Enter, Space, WASD and four arrows were also visually checked. Numeric slots remain available. |
| Side lighting | Hardware shortcuts confirmed for brightness, speed, color cycling and mode. The verified Linux config read did not track individual changes consistently, and Fn + Right Ctrl also changed the main effect. No software write is exposed until a separate report is identified. |
| Music lighting | **Ten modes ported.** `--music-pulse` captures the default speaker monitor with `parec` and `pactl`, then streams the audio peak as a red Esc frame. With Spotify, pausing playback turned Esc off and resuming lit it. Ctrl+C restored effect 15 and verified the saved configuration. `--music-mode 1`–`10` port the Windows modes; most still need a look on the keyboard. |
| Wireless | Test Bluetooth and 2.4 GHz separately with the USB cable disconnected. Record IDs and report descriptors and confirm normal typing. Establish a settings read and validate its reply on each transport before using any configuration write. Verify one reversible setting change before exposing that write. |

Run `python3 -m unittest -v` and `git diff --check` from the repository after each code batch. Record the tested device and actual observations in `PROTOCOL.md`. A simulated report test establishes the behavior of the code. Visible lighting and reconnect persistence require a hardware result.

## Wired verification checklist

| Effects | Evidence | Next check |
| --- | --- | --- |
| 2–3, 5–6, 8–18 | Switching, brightness, and speed passed device readback. | Confirm visible behavior where pending and test effect and speed persistence. |
| 1 | Switching and brightness passed device readback. | Verify the visible brightness change and whether the effect responds to speed. |
| 4, 7 | Switching passed device readback. The app labels them Self-define and Off. | Mode 21 displays saved colors. Confirm Off visually. |
| 21 | Group 0 displayed requested colors on Esc, A, F1, Space, Enter, WASD and the arrows. | Custom color on Esc persisted across reconnect. |

| Task | Done when |
| --- | --- |
| Publish the wired effect catalog | Match IDs and names against `LedOpt` and the shipped translations. List the controls verified for each effect and distinguish settings readback from visible behavior. |
| Verify visible behavior and persistence | On the wired MK75, observe effect selection, brightness, speed, and Off where supported. Compare the 16 hardware shortcut modes to the driver's catalog, check normal typing, and compare effect and speed before and after reconnect. Restore the starting configuration. |
| Check driver music modes | Identify the report or settings for the 10 music submodes. Verify each only if the interface and audio behavior are understood. Record whether host audio input is required. |
| Check side lighting | Identify the separate side-light report and verify mode, color, brightness, and speed independently from main-key lighting. Confirm that updates preserve main-key settings. |
| Harden device selection | Look for a read-only identifier that distinguishes the MK75 from other models using `258a:010c`. Verify what happens with multiple matches or a stale device path after reconnect. Require an explicit device path for writes. |
| Handle common failures | Check permission errors, disconnects during an operation, short or unexpected replies, and two utility processes targeting one device. Errors identify the failed operation, and writes stay serialized through readback. |
| Document Linux setup | Add a connect, detect, read, and write walkthrough. Check the instructions after reconnecting and document the narrowest access rule the verified device identifiers support. |

## Regression and transport checks

| Task | Depends on | Done when |
| --- | --- | --- |
| Address LEDs by key name | Visible per-key lighting | Verify the physical LED slots used by names such as Esc, A, and Space. Reject unknown names before writing and keep numeric slots available. |
| Save and restore a lighting profile | Verified writable settings | Save effect and supported settings locally. Validate the profile and device before applying it, report partial failures, and confirm a round trip by readback. Include palette data only once its restore path is verified. |
| Document a wired smoke test | Wired setup and error handling | A second run from a fresh checkout can discover the device, read settings, make one reversible change, and verify restoration. Record the keyboard variant and what was checked. |
| Assess Bluetooth and the 2.4 GHz receiver | Access to each transport | Identify each interface and document any confirmed read operation or concrete blocker. Add controls only after transport-specific commands and restoration are verified. |

Wired USB is the current target. Bluetooth and 2.4 GHz expose different reports and require separate verification.
