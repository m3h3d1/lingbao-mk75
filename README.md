# LINGBAO MK75 lighting utility

Set up the MK75 keyboard on Linux and macOS, from a local web page or the command line. It works over USB, the 2.4 GHz receiver and Bluetooth.

![Lighting page](docs/images/lighting.png)

| Key colors | Music |
| --- | --- |
| ![Key colors page](docs/images/keys.png) | ![Music page](docs/images/music.png) |

## Download

**Linux** (64-bit PC):

```sh
curl -fL -o mk75 https://github.com/m3h3d1/lingbao-mk75/releases/latest/download/mk75
chmod +x mk75
./mk75 setup    # once; then reconnect the keyboard
./mk75
```

**Mac** (macOS 11 or later, music needs 14.2):

```sh
curl -fL -o mk75 "https://github.com/m3h3d1/lingbao-mk75/releases/latest/download/mk75-mac-$(uname -m)"
chmod +x mk75
./mk75
```

Under System Settings, Privacy & Security, allow your terminal in Input Monitoring, and for music in Screen & System Audio Recording, then restart the terminal. If you download with a browser instead, macOS also blocks the first start until you click Open Anyway there.

The downloaded file takes the same options as `probe.py` below, for example `./mk75 --read-config`.

## Run from source

This needs only Python 3. On Linux, install the access rule once:

```sh
sudo cp udev/70-lingbao-mk75.rules /etc/udev/rules.d/
sudo udevadm control --reload
```

Reconnect the keyboard afterwards. The rule lets the logged-in desktop user's programs talk to it. Over Bluetooth, typing uses the same connection, so those programs could also read what you type; leave out the rule's last line to avoid that. To undo, delete the file, reload and reconnect.

Other keyboards share the MK75's USB IDs, so make sure the connected one is an MK75. With several matches, add `--device /dev/hidrawN`.

## Web page

```sh
python3 web.py
```

Opens `http://127.0.0.1:8075`, visible only to this computer: effects, side lights, key colors, music, profiles, sleep time and backups. Ctrl+C stops it and any music.

## Command line

```sh
python3 probe.py                  # find the keyboard
python3 probe.py --list-effects
python3 probe.py --read-config    # settings and battery
python3 probe.py --read-key-map
python3 probe.py --read-colors
```

These change stored settings, so take a [backup](#backup) first:

```sh
python3 probe.py --set-effect 15
python3 probe.py --set-brightness 3    # 0–4
python3 probe.py --set-speed 2         # 0–4
python3 probe.py --set-effect-color cyan
python3 probe.py --set-side-mode 3     # 0 off, 1 rainbow, 2 changing, 3 steady, 4 breathing
python3 probe.py --set-side-color blue
python3 probe.py --set-side-brightness 4
python3 probe.py --set-side-speed 2
python3 probe.py --set-sleep 300       # seconds: 0 (never), 30, 60, 90, 120, 180, 240, 300, 600, 900, 1200
python3 probe.py --set-debounce 3      # 1–5; raise it if keys repeat
```

- Effects: 0 (off), 1–18, and 21 (key colors). Brightness works on 1–18, speed on 2–18.
- Effect colors: red, green, blue, yellow, purple, cyan, white, rainbow. Side colors have no rainbow and apply to modes 3 and 4.
- The page hides effects 6, 9, 14 and 18: their names do not match what the keyboard shows.
- A side light change made with Fn keys is not reported by the keyboard, so a later save may replace it.

## What works on each connection

| Feature | Cable | 2.4 GHz | Bluetooth |
| --- | --- | --- | --- |
| Effects, side lights, sleep, debounce | Yes | Yes | Yes |
| Key colors | Yes | Web page | No |
| Music, backups, remapping | Yes | No | No |

Effect color, sleep and debounce are tested over the cable only. Bluetooth can be slow, most of all on a Mac: the first read takes 10–20 seconds and a change 2–20, because macOS drops most of the replies. With no reply, press a key to wake the keyboard and retry.

## Key colors

```sh
python3 probe.py --set-effect 21           # show key colors
python3 probe.py --set-color Esc 006000
python3 probe.py --set-color "page up" 0000ff
```

Use a key name or a slot number from `--read-key-map`. `000000` turns a key off.

## Key remapping

```sh
python3 probe.py --remap "caps lock" esc      # act as another key
python3 probe.py --remap "caps lock" off
python3 probe.py --remap "caps lock" default
```

The change is stored in the keyboard. Fn cannot be remapped. A key that is `off` cannot be colored.

## Backup

```sh
python3 probe.py --backup backup.json
python3 probe.py --restore backup.json
```

A backup holds settings, key colors and the key map, but not macros or the effect color table. It never overwrites a file. Restore it only to the keyboard it came from, keep a second keyboard within reach, and run it again if it stops partway.

Profiles are smaller and hold one lighting look: `--save-profile look.json` and `--load-profile look.json`. The page keeps its profiles in `~/.config/lingbao-mk75/profiles`.

## Music

```sh
python3 probe.py --music-mode 1       # 1–10, follows desktop audio
python3 probe.py --music-mode 1 --music-color 00ffff --music-brightness 2 --music-gentle
python3 probe.py --music-pulse        # Esc pulses red
```

Music uses the PulseAudio library, which most desktops already have, also with PipeWire. If it is missing, install `libpulse0` (`pulseaudio-libs` on Fedora, `libpulse` on Arch). On a Mac it needs macOS 14.2 and the Screen & System Audio Recording permission for your terminal. Ctrl+C stops it and restores your effect.

The modes are: 1 audio dance, 2 dazzling, 3 clouds and snow, 4 light field, 5 gurgling stream, 6 blooming, 7 pearl on jade, 8 clouds and moon, 9 mountains and waters, 10 raining silk. Only mode 1 has been checked on the keyboard with the current code.

`python3 -m mk75.preview` runs the modes without a keyboard and saves snapshots in `preview/`. Add mode numbers, or `--live` for desktop audio.

## Build

`./build.sh` (needs [uv](https://docs.astral.sh/uv/)) makes the file for the system it runs on, in `dist/`.

The first change over each connection asks you to confirm that the keyboard is an MK75.

## Project

- `mk75/`: keyboard messages (`cable.py`, `wireless.py`), names (`device.py`), access on each system (`hid/`), listening on each system (`sound/`), music (`music.py`, `player.py`, `preview.py`), command line (`cli.py`) and web page (`server.py`, `page.html`)
- `tests/`: run with `python3 -m unittest`, no keyboard needed
- [PROTOCOL.md](docs/PROTOCOL.md): how the keyboard is controlled
- [ROADMAP.md](docs/ROADMAP.md): what is missing or unchecked

## License

[MIT](LICENSE)
