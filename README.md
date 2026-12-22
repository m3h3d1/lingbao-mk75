# LINGBAO MK75 Linux lighting utility

Configure the wired MK75 over USB using Python 3 and the Linux HID device. The utility uses the Python standard library.

## Usage

Run from this repository:

```sh
python3 probe.py
python3 probe.py --read-config
python3 probe.py --read-key-map
python3 probe.py --read-colors
```

For writes, use the exact device path printed by the probe. Several keyboards share USB ID `258a:010c`, so confirm the selected device is your MK75. The path can change after reconnecting.

```sh
python3 probe.py --device /dev/hidraw2 --set-effect 15
python3 probe.py --device /dev/hidraw2 --set-brightness 3
python3 probe.py --device /dev/hidraw2 --set-speed 2
```

| Control | Effects verified by USB readback |
| --- | --- |
| Selecting an effect | 1–18 |
| Brightness, levels 0–4 | 1–3, 5–6, 8–18 |
| Speed, levels 0–4 | 2–3, 5–6, 8–18 |

The command environment must expose the device node, and your account needs read/write access. Writes keep one locked device handle through configuration readback.

To edit a saved RGB color, select Self-define (effect 4), then use a populated slot from `--read-key-map`:

```sh
python3 probe.py --device /dev/hidraw2 --set-effect 4
python3 probe.py --device /dev/hidraw2 --set-color 0 004000
```

The utility verifies the entire saved color table after writing. On the tested MK75, slot 0 read back as green while Esc continued showing the same effect as the other keys. Visible per-key color control still needs verification.

## Project files

- [probe.py](probe.py) provides device discovery and the command line.
- [protocol.py](protocol.py) handles wired HID reports and lighting settings.
- [PROTOCOL.md](PROTOCOL.md) records the Windows build analysis and hardware evidence.
- [PLAN.md](PLAN.md) tracks remaining work, including custom lighting and visual checks.
