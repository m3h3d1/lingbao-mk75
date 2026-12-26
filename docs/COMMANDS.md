# Command line

In a copy of the source code, use `python3 -m mk75` instead of `./mk75`.

```sh
./mk75 --help
./mk75 --list-effects
./mk75 --read-config        # settings and battery
./mk75 --read-key-map
./mk75 --read-colors
```

## Lights and settings

These change stored settings, so take a [backup](#backup) first:

```sh
./mk75 --set-effect 15
./mk75 --set-brightness 3    # 0–4
./mk75 --set-speed 2         # 0–4
./mk75 --set-effect-color cyan
./mk75 --set-side-mode 3     # 0 off, 1 rainbow, 2 changing, 3 steady, 4 breathing
./mk75 --set-side-color blue
./mk75 --set-side-brightness 4
./mk75 --set-side-speed 2
./mk75 --set-sleep 300       # seconds: 0 (never), 30, 60, 90, 120, 180, 240, 300, 600, 900, 1200
./mk75 --set-debounce 3      # 1–5; raise it if keys repeat
```

- Effects: 0 (off), 1–18, and 21 (key colors). Brightness works on 1–18, speed on 2–18.
- Effect colors: red, green, blue, yellow, purple, cyan, white, rainbow. Side colors have no rainbow and apply to modes 3 and 4.
- The page hides effects 6, 9, 14 and 18: their names do not match what the keyboard shows.
- A side light change made with Fn keys is not reported by the keyboard, so a later save may replace it.

## Key colors

```sh
./mk75 --set-effect 21           # show key colors
./mk75 --set-color Esc 006000
./mk75 --set-color "page up" 0000ff
```

Use a key name or a slot number from `--read-key-map`. `000000` turns a key's light off.

## Key remapping

```sh
./mk75 --remap "caps lock" esc      # act as another key
./mk75 --remap "caps lock" off
./mk75 --remap "caps lock" default
```

The change is stored in the keyboard. Fn cannot be remapped. A key that is `off` cannot be colored.

## Backup

```sh
./mk75 --backup backup.json
./mk75 --restore backup.json
```

A backup holds settings, key colors and the key map, but not macros or the effect color table. It never overwrites a file. Restore it only to the keyboard it came from, keep a second keyboard within reach, and run it again if it stops partway.

Profiles are smaller and hold one lighting look: `--save-profile look.json` and `--load-profile look.json`. The page keeps its profiles in `~/.config/lingbao-mk75/profiles`.

## Music

```sh
./mk75 --music-mode 1       # 1–10, follows the computer's sound
./mk75 --music-mode 1 --music-color 00ffff --music-brightness 2 --music-gentle
```

Ctrl+C stops it and restores your effect.

The modes are: 1 audio dance, 2 dazzling, 3 clouds and snow, 4 light field, 5 gurgling stream, 6 blooming, 7 pearl on jade, 8 clouds and moon, 9 mountains and waters, 10 raining silk. Only mode 1 has been checked on the keyboard with the current code.
