# Missing features and improvements

Compared in December 2026 with AULA F75 projects on GitHub and the text inside the MK75 Windows app. The F75 uses the same USB IDs. No official AULA feature list was found. Nothing here has been tested on the MK75 unless stated.

## Missing features

### 1. Medium

| Feature | What it does | What is known |
| --- | --- | --- |
| Any RGB color for effects | Goes beyond the 7 fixed colors | Separate 512-byte table: read `0x8a`, write `0x0a`. One report says reading it right after a settings write turns the lights off [1] |
| Music over wireless | Runs music modes without the cable | Works on the F75 at lower frame rates, with simpler effects over Bluetooth [4] |
| Win key lock, knob mode | Small device settings | Listed for the F75 [2]. Not checked on the MK75 |

### 2. Risky: a mistake can affect typing

| Feature | What it does | What is known |
| --- | --- | --- |
| More remapping | Media keys, shortcuts such as Ctrl+C, mouse actions and the Fn layer | Normal keys work with `--remap`. Codes for media keys and shortcuts are visible in the Fn layer |
| Macros | Stores key sequences on the keyboard | Write `0x05` [1]. An MK75 developer first held this back as unverified [1], but now lists it as supported [5] |

### 3. Optional

- Custom animations and typing effects
- Remapping and debounce on the web page
- Tray icon and starting at login

## Improvements to what we have

- **Bluetooth reads:** one read failed during testing with no known cause. Find out why.
- **Music movement:** modes 5 and 10 move every 20 ms, but frames go out about every 60 ms, so movement may look jumpy.
- **Finding the keyboard:** other models share its USB ID, and a lone match is picked automatically. Look for a safe way to tell them apart.
- **Profiles:** on the command line they work only over the cable. The web page can also load them over wireless.

## Still to check by eye

- Whether the sleep time is followed, and whether one set over the cable applies to wireless
- Music modes 2–10, one by one
- Music color, brightness and gentle options
- Typing during a music mode and right after Ctrl+C
- Delete, Fn, Win, End, Page Up, Page Down and `'` lighting the right keys
- Side lights through the receiver (not run yet)
- Whether effect 1 responds to speed
- Whether effect and speed stay the same after reconnecting
- Whether typing during a music mode causes ripples. Music uses effect 7 as its dark base; effect 0 could replace it

## Suggested order

1. More remapping
2. Macros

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
