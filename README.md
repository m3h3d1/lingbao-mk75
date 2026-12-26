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
./mk75 --read-config          # settings and battery
./mk75 --set-effect 15
./mk75 --music-mode 1         # 1–10, Ctrl+C stops it
./mk75 --backup backup.json
```

[COMMANDS.md](docs/COMMANDS.md) explains all of them, including key colors, remapping and restoring a backup.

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
