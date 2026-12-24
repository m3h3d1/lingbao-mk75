# Roadmap

Based on December 2026 research of AULA F75 projects (same USB IDs) and the MK75 Windows app. Untested on the MK75 unless stated.

## Missing features

| Feature | Risk | What is known |
| --- | --- | --- |
| Media keys, shortcuts, mouse actions, Fn layer | Can affect typing | Normal keys already remap. Some codes are visible in the Fn layer |
| Macros | Can affect typing | Write command `0x05`; listed as supported by web-driver-mk75 [1] |
| Any RGB color for effects | Low | 512-byte table, read `0x8a`, write `0x0a`. Reading it right after a settings write may turn lights off [2] |
| Music over wireless | Low | Works on the F75 at lower frame rates [3] |
| Win key lock, knob mode | Low | Listed for the F75 [4] |
| Remapping and debounce on the page | Low | Command line only today |
| Mac: wireless | Low | The cable, including music, works on a Mac, tested with one MK75 on macOS 27.2 |
| Custom animations, tray icon, start at login | Low | Optional |

## Improvements

- Find why one Bluetooth read failed.
- Modes 5 and 10 move every 20 ms but frames go out about every 60 ms, so they may look jumpy.
- Tell the MK75 apart from other keyboards with the same USB ID.
- Command line profiles work only over the cable.

## Still to check on the keyboard

- Sleep time is followed, and applies to wireless when set by cable
- Music modes 2–10, and the color, brightness and gentle options
- Typing during music and after Ctrl+C
- Delete, Fn, Win, End, Page Up, Page Down and `'` light the right keys
- Side lights through the receiver
- Effect 1 speed
- Effect and speed survive reconnecting
- Typing ripples during music (the dark base is effect 7; effect 0 could replace it)

## Safety rules

- Read first, change only the needed bytes, then read back.
- Never write a settings block from one connection to another [5].
- F75 projects report that holding Fn+Esc for 5 seconds resets that keyboard [6]. Check the MK75 manual first.

## Sources

1. [web-driver-mk75](https://github.com/sazedur-siam/web-driver-mk75)
2. [web-driver-mk75, issue 4](https://github.com/sazedur-siam/web-driver-mk75/issues/4)
3. [aula-f75-macos](https://github.com/raghavt20/aula-f75-macos)
4. [lumen75](https://github.com/anctbao/lumen75)
5. [keylux protocol notes](https://github.com/SibteProf/keylux/blob/main/docs/PROTOCOL.md)
6. [aula-f75-rea](https://github.com/matheusrmello/aula-f75-rea)
