# LINGBAO MK75 Linux lighting utility

Configure the MK75 over USB, Bluetooth or the 2.4 GHz receiver using Python 3 and the Linux HID device. The utility uses the Python standard library.

## Usage

Connect the MK75 by USB in wired mode. From this repository, list the Windows driver names offline, then find USB interface 01 and check access.

```sh
python3 probe.py --list-effects
python3 probe.py
```

Several keyboards share USB ID `258a:010c`. Confirm which path appears when you plug in the MK75. Run discovery again after reconnecting. Other models share the receiver ID too. See [Without the cable](#without-the-cable) for what works over Bluetooth and the receiver.

Install the access rule once, then reconnect the keyboard:

```sh
sudo cp udev/70-lingbao-mk75.rules /etc/udev/rules.d/
sudo udevadm control --reload
```

The rule lets programs run by the logged-in desktop user talk to the keyboard. Over Bluetooth, typing uses the same connection, so those programs could also read what you type. Leave out the last line of the rule if you do not want that. To undo it, delete `/etc/udev/rules.d/70-lingbao-mk75.rules`, reload and reconnect.

The tool picks the keyboard by itself when only one match is connected. With several, it stops and lists them; add `--device /dev/hidrawN` to choose.

```sh
python3 probe.py --read-config
python3 probe.py --read-key-map
python3 probe.py --read-colors
```

The following commands change stored settings. To take a backup first, see [Full backup](#full-backup).

```sh
python3 probe.py --set-effect 15
python3 probe.py --set-brightness 3
python3 probe.py --set-speed 2
python3 probe.py --set-effect-color cyan
```

| Control | Effects verified by USB readback |
| --- | --- |
| Selecting an effect | 0 (off), 1–18, 21 (key colors) |
| Brightness, levels 0–4 | 1–18 |
| Speed, levels 0–4 | 2–18 |
| Color | 4, 7, 12 (allowed on 1–2, 4–14, 18) |

Effect colors are red, green, blue, yellow, purple, cyan, white and rainbow. Saved profiles do not include the effect color.

These controls passed settings readback. Visible effects can differ from driver labels. Each operation locks the device through verification. If a write cannot be verified, read the current state before retrying.

## Single file

`./build.sh` packs everything into `dist/mk75`, which runs on 64-bit PC Linux without Python. It needs [uv](https://docs.astral.sh/uv/) to build.

```sh
./mk75 setup          # once: access rule, asks for your password
./mk75                # the web page
./mk75 --read-config  # same options as probe.py
```

Music also needs `pactl` and `parec`, from the package `pulseaudio-utils` (`libpulse` on Arch).

Other keyboards share the MK75's USB IDs, so the first change over each connection asks you to confirm that it is an MK75. The answer is kept in `~/.config/lingbao-mk75/keyboards`.

## Web page

```sh
python3 web.py
```

This opens `http://127.0.0.1:8075` with effects, side lights, key colors, music modes, profiles, sleep time and backups. Press Ctrl+C in the terminal to stop it; music stops too and your effect comes back. It needs nothing beyond Python and works offline in any modern browser. Only this computer can open the page.

The page leaves out effects 6, 9, 14 and 18. The Windows app hides them for the MK75, and their names do not match what the keyboard shows.

The keyboard picture imitates the current effect. In a music mode it shows the lights actually being sent, and before you start one it plays a test sound through the same code.

Key colors work over the cable and the 2.4 GHz receiver, but not Bluetooth. Music needs the cable. With several connections plugged in, add `--device /dev/hidrawN`. Backups need the cable. Profiles saved on the page are files in `~/.config/lingbao-mk75/profiles`, which `--load-profile` can also read. Remapping and debounce are only on the command line.

## Without the cable

With the cable unplugged, `python3 probe.py` lists the Bluetooth or 2.4 GHz receiver connection. Then:

```sh
python3 probe.py --read-config
python3 probe.py --set-effect 15
python3 probe.py --set-brightness 3
python3 probe.py --set-speed 2
```

These, `--set-effect-color`, the [side light](#side-lights) commands and [sleep and debounce](#sleep-and-debounce) are all that the command line does without the cable. The [web page](#web-page) can also change key colors through the receiver. Effect color, sleep and debounce have only been tested over the cable. Bluetooth can take several seconds because replies often get lost. If there is no reply, press a key on the keyboard to wake it and retry.

## Side lights

Saved profiles include the side lights, so `--load-profile` restores them too. Older profile files still load and leave the side lights unchanged.

```sh
python3 probe.py --set-side-mode 3
python3 probe.py --set-side-color blue
python3 probe.py --set-side-brightness 4
python3 probe.py --set-side-speed 2
```

| Mode | Look |
| --- | --- |
| 0 | Off |
| 1 | Rainbow |
| 2 | Changing colors |
| 3 | Steady color |
| 4 | Breathing |

Colors are red, green, blue, yellow, purple, cyan and white. They apply to modes 3 and 4. Brightness and speed run from 0 to 4; brightness 0 is off. `--read-config` shows the stored side-light settings. A change made with an Fn shortcut does not appear there, so a later command that saves settings may replace it.

## Battery

`python3 probe.py --read-config` and the web page show the charge and whether the keyboard is charging. Tested over the cable and the 2.4 GHz receiver.

## Sleep and debounce

```sh
python3 probe.py --set-sleep 300
python3 probe.py --set-debounce 3
```

`--set-sleep` is the idle time in seconds before the keyboard sleeps when wireless: 0 (never), 30, 60, 90, 120, 180, 240, 300, 600, 900 or 1200. Never sleeping drains the battery faster. It is not yet known whether a time set over the cable also applies over Bluetooth and the receiver.

`--set-debounce` runs from 1 to 5. Lower levels react faster but can cause double presses. Raise it if keys repeat.

## Key remapping

Take a [full backup](#full-backup) first, and use the cable.

```sh
python3 probe.py --remap "caps lock" esc
python3 probe.py --remap "caps lock" off
python3 probe.py --remap "caps lock" default
```

The first name is the key on the keyboard, the second is what it should do: act as another key, `off`, or `default` for its original action. The change is stored in the keyboard. Fn cannot be remapped, and Fn shortcuts stay as they are.

While a key is `off`, its color cannot be set, and a custom color profile saved before that will not load. Use `default` on the key first.

## Full backup

```sh
python3 probe.py --backup backup.json
python3 probe.py --restore backup.json
```

A backup holds all settings, all key colors and the full key map including the Fn layers. It needs the cable and never overwrites a file. Restoring puts all of these back, writing only the parts that differ and checking each one. The effect color table and macros are not saved, and this tool never changes them.

Restore a backup only to the keyboard it came from: a key map from another model could stop keys working. Keep a second keyboard within reach. If a restore stops partway, run it again. [Profiles](#profiles-and-a-reversible-usb-check) are smaller: they save one lighting look.

## Profiles and a reversible USB check

Save the active effect and its supported levels to a new file. For example, effect 15 could produce `{"version":1,"effect":15,"brightness":3,"speed":2}`. Effects with a color setting also save it. Effect 1 omits speed. Effect 0 (off) omits both levels. Only a custom mode 21 profile includes saved colors, as a map from populated slot numbers to six-digit RGB values. Loading it requires the same keyboard matrix. Existing backup files are never overwritten. A profile does not save the levels of other effects.

Change only the effect, then restore it. If effect 0 is already active, use 15 for the temporary change. Check that both configuration lines match. Stop if the backup fails.

```sh
python3 probe.py --read-config
python3 probe.py --save-profile original.json &&
  python3 probe.py --set-effect 0 &&
  python3 probe.py --load-profile original.json
python3 probe.py --read-config
```

## Per-key lighting

Select custom mode 21 to display the saved palette. Save a backup in this mode before editing colors. The CLI names all letters, digits, F1–F12, common punctuation, modifiers, and arrow keys. Names ignore case. Numeric populated slots from `--read-key-map` also work. A color of `000000` turns that key off.

```sh
python3 probe.py --set-effect 21
python3 probe.py --save-profile colors.json
python3 probe.py --set-color Esc 006000
python3 probe.py --set-color A 000060
python3 probe.py --set-color F1 600060
python3 probe.py --set-color Enter 0000ff
python3 probe.py --set-color 35 600000
```

Every key has a name, including `delete`, `fn`, `win`, `end`, `page up`, `page down` and `'`. Quote names with spaces or symbols, such as `"page up"`.

Visual checks confirmed Esc, A, F1, Enter, Space, WASD, and the arrow keys. Other colors stay unchanged. Restore the palette with `python3 probe.py --load-profile colors.json`, then reselect the original effect.

Colors can also be saved while effect 4 (Flash away) is active, but that effect does not display them. Older versions decoded green and blue at incorrect offsets. Read the current colors again before editing.

## Host audio lighting

Run a red pulse on Esc using Linux audio capture. The `parec` and `pactl` commands from PulseAudio are required. It listens to the default speaker output monitor. Press Ctrl+C to stop. The command turns the pulse off and restores the effect that was active when it started.

```sh
python3 probe.py --music-pulse
```

This mode uses live audio peak level. With Spotify playing, Esc lit red. Pausing playback turned Esc off, and resuming lit it again. Ctrl+C restored effect 15 and the full configuration readback showed the original settings.

`--music-mode N` ports the ten Windows music modes, which follow desktop audio. Press Ctrl+C to stop.

| N | Mode | Look | On the keyboard |
|---|---|---|---|
| 1 | Audio dance | Coloured bars | Lights spread across the keyboard |
| 2 | Dazzling | Rings from the centre | Not yet checked |
| 3 | Clouds rise and snow fly | One bar per row | Not yet checked |
| 4 | Light field change | Whole keyboard changes colour with loudness | Not yet checked |
| 5 | The gurgling stream | Bass pulses moving left to right | Not yet checked |
| 6 | Blooming | Circles on each beat, small squares between | Not yet checked |
| 7 | Pearl falling jade plate | Three wide bars | Not yet checked |
| 8 | Clouds follow the moon | Drops along rows, flash on beats | Not yet checked |
| 9 | Mountains and flowing waters | Ripples from the middle of each row | Not yet checked |
| 10 | Raining like silk | Scrolling wave | Not yet checked |

An earlier frame format made every mode look like a left-to-right sweep, so the modes need checking again. Frames are sent at most every 50 ms. An earlier typing stall after Ctrl+C is not yet confirmed fixed.

```sh
python3 probe.py --music-mode 1
```

## Debugging music modes

`mk75.preview` runs the modes without the keyboard. It prints how much of each keyboard row is lit and writes six snapshots per mode to `preview/`.

```sh
python3 -m mk75.preview            # all modes, built-in test tone
python3 -m mk75.preview 1 9 --live # chosen modes, current desktop audio
```

It shows what the program sends, not what the keyboard does with it.

Three options change how a mode looks:

```sh
python3 probe.py --music-mode 1 --music-color 00ffff --music-brightness 2 --music-gentle
```

`--music-color` uses one color, `--music-brightness` runs from 1 to 4, and `--music-gentle` keeps bars lower. Without them a mode looks as before.

## Project files

- [probe.py](probe.py) and [web.py](web.py) start the command line and the web page.
- [build.sh](build.sh) makes the single file.
- [mk75](mk75) holds the program:
  - [cable.py](mk75/cable.py) and [wireless.py](mk75/wireless.py) talk to the keyboard.
  - [device.py](mk75/device.py) finds the keyboard and names its keys and effects.
  - [cli.py](mk75/cli.py) is the command line.
  - [player.py](mk75/player.py) listens to desktop audio and sends music to the keyboard.
  - [music.py](mk75/music.py) builds the music mode frames, and [preview.py](mk75/preview.py) shows them without the keyboard.
  - [server.py](mk75/server.py) and [page.html](mk75/page.html) are the local web page.
- [tests](tests) runs with `python3 -m unittest`, without a keyboard.
- [udev](udev/70-lingbao-mk75.rules) holds the rule that gives the desktop user access to the keyboard.
- [PROTOCOL.md](docs/PROTOCOL.md) records the Windows build analysis and hardware evidence.
- [ROADMAP.md](docs/ROADMAP.md) lists missing features, improvements and remaining checks.
