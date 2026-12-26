# LINGBAO MK75 lighting utility

Set up the MK75 keyboard on Linux and macOS, from a local web page or the command line. It works over USB, the 2.4 GHz receiver and Bluetooth. Windows is not supported yet.

![Lighting page](docs/images/lighting.png)

| Key colors | Music |
| --- | --- |
| ![Key colors page](docs/images/keys.png) | ![Music page](docs/images/music.png) |

## Download and start

### Linux (64-bit PC)

```sh
curl -fL -o mk75 https://github.com/m3h3d1/lingbao-mk75/releases/latest/download/mk75
chmod +x mk75
./mk75 setup    # once; then reconnect the keyboard
./mk75
```

### Mac (macOS 11 or later)

```sh
curl -fL -o mk75 "https://github.com/m3h3d1/lingbao-mk75/releases/latest/download/mk75-mac-$(uname -m)"
chmod +x mk75
./mk75
```

Then give your terminal access:

1. Open System Settings, Privacy & Security.
2. Allow your terminal in **Input Monitoring**.
3. For music (macOS 14.2 or later), also allow it in **Screen & System Audio Recording**.
4. Restart the terminal and run `./mk75` again.

### What happens next

Your browser opens `http://127.0.0.1:8075`, a page only this computer can see. Use it to change effects, side lights, key colors, music, profiles and sleep time, and to make backups. Its Manual tab lists the keyboard's own shortcuts, such as Fn+B for the battery level. Press Ctrl+C in the terminal to stop it.

**Check that your keyboard is an MK75.** Other keyboards use the same USB IDs, so the first change over each connection asks you to confirm.

## What works on each connection

| Feature | Cable | 2.4 GHz | Bluetooth |
| --- | --- | --- | --- |
| Effects, side lights, sleep, debounce | Yes | Yes | Yes |
| Key colors | Yes | Web page only | No |
| Music, backups, remapping | Yes | No | No |

Effect color, sleep and debounce are tested over the cable only.

To pair over Bluetooth, switch the keyboard to Bluetooth, hold Fn+1, 2 or 3 until that key flashes blue quickly, then choose "MK75-5.0" on the computer.

## Not working?

- **Not connected on Linux:** run `./mk75 setup`, then unplug the keyboard or receiver and plug it in again. For Bluetooth, reconnect it.
- **Not connected on a Mac:** check Input Monitoring (above), then restart the terminal.
- **macOS blocks the file:** this happens if you downloaded it with a browser. Click Open Anyway under Privacy & Security.
- **No reply over wireless:** press a key to wake the keyboard, then try again.
- **Slow over Bluetooth:** this is normal, most of all on a Mac, where the first read takes 10–20 seconds and a change 2–20.
- **No music:** connect the cable. On a Mac, check the audio permission above. On Linux, install `libpulse0` (`pulseaudio-libs` on Fedora, `libpulse` on Arch) if it is missing.
- **Several keyboards found:** on Linux, add `--device /dev/hidrawN`.

## Command line

```sh
./mk75 --help
./mk75 --list-effects
./mk75 --read-config        # settings and battery
./mk75 --read-key-map
./mk75 --read-colors
```

### Lights and settings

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

### Key colors

```sh
./mk75 --set-effect 21           # show key colors
./mk75 --set-color Esc 006000
./mk75 --set-color "page up" 0000ff
```

Use a key name or a slot number from `--read-key-map`. `000000` turns a key's light off.

### Key remapping

```sh
./mk75 --remap "caps lock" esc      # act as another key
./mk75 --remap "caps lock" off
./mk75 --remap "caps lock" default
```

The change is stored in the keyboard. Fn cannot be remapped. A key that is `off` cannot be colored.

### Backup

```sh
./mk75 --backup backup.json
./mk75 --restore backup.json
```

A backup holds settings, key colors and the key map, but not macros or the effect color table. It never overwrites a file. Restore it only to the keyboard it came from, keep a second keyboard within reach, and run it again if it stops partway.

Profiles are smaller and hold one lighting look: `--save-profile look.json` and `--load-profile look.json`. The page keeps its profiles in `~/.config/lingbao-mk75/profiles`.

### Music

```sh
./mk75 --music-mode 1       # 1–10, follows the computer's sound
./mk75 --music-mode 1 --music-color 00ffff --music-brightness 2 --music-gentle
```

Ctrl+C stops it and restores your effect.

The modes are: 1 audio dance, 2 dazzling, 3 clouds and snow, 4 light field, 5 gurgling stream, 6 blooming, 7 pearl on jade, 8 clouds and moon, 9 mountains and waters, 10 raining silk. Only mode 1 has been checked on the keyboard with the current code.

## Linux access rule

`./mk75 setup` adds `/etc/udev/rules.d/70-lingbao-mk75.rules`, which lets the logged-in desktop user's programs talk to the keyboard. Over Bluetooth, typing uses the same connection, so those programs could also read what you type. To avoid that, delete the rule's last line. To undo everything, delete the file. After either change, run `sudo udevadm control --reload` and reconnect.

## For developers

To run from source you need only Python 3. Use `python3 -m mk75` wherever this page says `./mk75`:

```sh
git clone https://github.com/m3h3d1/lingbao-mk75
cd lingbao-mk75
python3 -m mk75
```

- **Build:** `./build.sh` (needs [uv](https://docs.astral.sh/uv/)) makes the file for the system it runs on, in `dist/`.
- **Test:** `python3 -m unittest`, no keyboard needed.
- **Preview music:** `python3 -m mk75.preview` runs the modes without a keyboard and saves snapshots in `preview/`. Add mode numbers, or `--live` for the computer's sound.
- **Code:** in `mk75/`: keyboard messages (`cable.py`, `wireless.py`), names (`device.py`), access on each system (`hid/`), listening on each system (`sound/`), music (`music.py`, `player.py`, `preview.py`), command line (`cli.py`) and web page (`server.py`, `page.html`)
- **Notes:** [PROTOCOL.md](docs/PROTOCOL.md) explains how the keyboard is controlled, and [ROADMAP.md](docs/ROADMAP.md) lists what is missing or unchecked.

## License

[MIT](LICENSE)
