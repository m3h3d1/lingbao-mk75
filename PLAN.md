# LINGBAO MK75 Linux compatibility plan

The wired Python utility switches between effects 1–18. Brightness and speed writes passed readback for the effects listed below. A controlled USB reconnect confirmed brightness persistence. Writes require an explicit device path and hold one locked handle through readback. See the [protocol notes](PROTOCOL.md) for build details and observations.

## Remaining wired lighting work

| Effects | Evidence | Next check |
| --- | --- | --- |
| 2–3, 5–6, 8–18 | Switching, brightness, and speed passed device readback. | Confirm visible behavior where pending and test effect and speed persistence. |
| 1 | Switching and brightness passed device readback. | Verify the visible brightness change and whether the effect responds to speed. |
| 4, 7 | Switching passed device readback. The app labels them Self-define and Off. | Check the custom lighting path for effect 4. Treat effect 7 as lighting off. |
| 21 | Listed by `LedOpt19` with different option flags. | Determine what it represents before attempting selection or applying the normal effect layout. |

1. **Cross-check the effect catalog.** Review the shipped `LedOpt` flags and translation XML for effect names and available controls. Compare physical effect changes where the catalog or visible behavior is ambiguous.
2. **Add selection and controls in batches.** For each observed effect, test selecting it from a verified mode and restoring the original mode. Compare the full configuration before and after each operation. Confirm brightness and speed separately, since a firmware setting can read back correctly even if the active effect ignores it.
3. **Verify identity and error handling.** Explicit device selection and single-handle locking are implemented. Look for a read-only model identifier because other keyboards share `258a:010c`. Check disconnects, rejected replies, and no-op commands. Require any additional response fields only after confirming their values on hardware.
4. **Finish hardware checks.** Check visible changes, normal typing, and effect and speed persistence after reconnecting. Restore the starting settings after tests.

Wired USB is the current target. Bluetooth and 2.4 GHz expose different reports and require separate verification.
