# LINGBAO MK75 Linux compatibility plan

The wired Python utility switches between effects 1–18. Brightness and speed writes passed readback for the effects listed below. A controlled USB reconnect confirmed brightness persistence. Writes require an explicit device path and hold one locked handle through readback. See the [protocol notes](PROTOCOL.md) for build details and observations.

## Next milestone: visible per-key lighting

The wired MK75 accepts and returns saved colors using commands `0x06` and `0x86`. With effect 4 selected, slot 0 read back as green, but the user saw Esc continue showing the same effect as the other keys. Reading 378 bytes returned a prefix of the 384-byte table. The render mode, any preview command, and the physical LED mapping are still open.

1. **Trace Preview and Apply separately.** Static tracing shows the 378-byte path builds three 126-byte channel planes and sends one `0x06` device operation per configured group. The color code runs under update flags `0x10` and `0x20`; `0x10` is gated by active effect 18 on this model. The seven-byte `0x08` operation uses the same 520-byte Feature report builder, but its UI meaning is unresolved. See [protocol notes](PROTOCOL.md#custom-color-apply-path). Confirm the UI entry points and flag sources before reusing either operation.
2. **Run one reversible visual test.** Pending a confirmed per-key command. Capture current configuration and saved palette, then apply one traced change to a known slot while someone watches. Record the intended key, neighboring LEDs, and typing behavior. Restore the mode and colors and verify by readback.
3. **Expose the verified operation.** Saved-color writes remain distinct from live rendering. Keep slot numbers until the physical LED mapping is confirmed. Only add preview or key-name controls after the visual test.

## Other wired work

| Effects | Evidence | Next check |
| --- | --- | --- |
| 2–3, 5–6, 8–18 | Switching, brightness, and speed passed device readback. | Confirm visible behavior where pending and test effect and speed persistence. |
| 1 | Switching and brightness passed device readback. | Verify the visible brightness change and whether the effect responds to speed. |
| 4, 7 | Switching passed device readback. The app labels them Self-define and Off. | Check the custom lighting path for effect 4. Treat effect 7 as lighting off. |
| 21 | `LedOpt19=21,0,0,0,0,0,0`; its English translation entry is empty. The Windows UI disables its listed controls. | No wired support is exposed by this driver entry. Leave it disabled unless hardware evidence identifies a separate mode. |

- **Confirm remaining onboard behavior.** Cross-check effect names and available controls against `LedOpt` and the translations. Test visible brightness and speed, normal typing, and whether effect and speed persist across a reconnect.
- **Verify identity and error handling.** Look for a read-only model identifier because other keyboards share `258a:010c`. Check disconnects, rejected replies, and no-op commands with the existing explicit device selection and single-handle locking.

Wired USB is the current target. Bluetooth and 2.4 GHz expose different reports and require separate verification.
