# Missing features and improvements

Compared in December 2026 with AULA F75 projects on GitHub and the text inside the MK75 Windows app. The F75 uses the same USB IDs. No official AULA feature list was found. Nothing here has been tested on the MK75 unless stated.

## Missing features

### 1. Medium

| Feature | What it does | What is known |
| --- | --- | --- |
| Any RGB color for effects | Goes beyond the 7 fixed colors | Separate 512-byte table: read `0x8a`, write `0x0a`. One report says reading it right after a settings write turns the lights off [1] |
| Full backup and restore | Saves settings, key colors and key map to a file | Needed before key remapping |
| Key colors over the receiver | Sets key colors without the cable | Listed as working on the F75 [2][3] |
| Music over wireless | Runs music modes without the cable | Works on the F75 at lower frame rates, with simpler effects over Bluetooth [4] |
| Battery level | Shows the charge | One MK75 project supports it [5]. The Windows profile hides it (`ShowPower=0`) |
| Win key lock, knob mode | Small device settings | Listed for the F75 [2]. Not checked on the MK75 |

### 2. Risky: a mistake can affect typing

| Feature | What it does | What is known |
| --- | --- | --- |
| Key remapping | Changes, swaps or disables keys, including the Fn layer | We can read the key map (`0x83`). Writing is `0x03` [1] |
| Macros | Stores key sequences on the keyboard | Write `0x05` [1]. An MK75 developer first held this back as unverified [1], but now lists it as supported [5] |

### 3. Optional

- Custom animations and typing effects
- Graphical app and tray icon

## Improvements to what we have

- **Device access:** add a udev rule so `setfacl` is not needed after every reconnect.
- **Device choice:** pick the keyboard automatically for writes when only one is connected.
- **Bluetooth reads:** one read failed during testing with no known cause. Find out why.
- **Music movement:** modes 5 and 10 move every 20 ms, but frames go out about every 60 ms, so movement may look jumpy.
- **Profiles:** work only over the cable. Effect and side-light profiles could also work over wireless.

## Still to check by eye

- Whether the sleep time is followed, and whether one set over the cable applies to wireless
- Music modes 2–10, one by one
- Music color, brightness and gentle options
- Typing during a music mode and right after Ctrl+C
- Delete, Fn, Win, End, Page Up, Page Down and `'` lighting the right keys
- Side lights through the receiver (not run yet)

## Suggested order

1. udev rule and automatic device choice
2. Full backup and restore
3. Key remapping
4. Macros

## Safety rules

- Read first, change only the needed bytes, then read back.
- Never write a settings block from one connection to another. This reportedly stopped a keyboard typing until it was reflashed [6].
- Projects for the F75 report that holding Fn+Esc for about 5 seconds resets that keyboard [7]. Check the MK75 manual before relying on it.

## Sources

1. [web-driver-mk75, issue 4](https://github.com/sazedur-siam/web-driver-mk75/issues/4)
2. [lumen75](https://github.com/anctbao/lumen75)
3. [openaula](https://github.com/veekk/openaula)
4. [aula-f75-macos](https://github.com/raghavt20/aula-f75-macos)
5. [web-driver-mk75](https://github.com/sazedur-siam/web-driver-mk75)
6. [keylux protocol notes](https://github.com/SibteProf/keylux/blob/main/docs/PROTOCOL.md)
7. [aula-f75-rea](https://github.com/matheusrmello/aula-f75-rea)
