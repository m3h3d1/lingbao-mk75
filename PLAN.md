# LINGBAO MK75 Linux compatibility plan

The wired Python utility switches between effects 1–18. Brightness and speed writes passed readback for the effects listed below. A controlled USB reconnect confirmed brightness persistence. Writes require an explicit device path and hold one locked handle through readback. See the [protocol notes](PROTOCOL.md) for build details and observations.

## Next milestone: visible per-key lighting

The wired MK75 accepts and returns saved colors using commands `0x06` and `0x86`. With effect 4 selected, slot 0 read back as green, but the user saw Esc continue showing the same effect as the other keys. Reading 378 bytes returned a prefix of the 384-byte table. The render mode, any preview command, and the physical LED mapping are still open. The supplied manual describes 16 built-in main-key modes plus Off, driver music modes, custom colors, and a separate side-light zone. Those claims are documented in [protocol notes](PROTOCOL.md#user-manual-observations).

1. **Trace Preview and Apply separately.** Static tracing shows the 378-byte path builds three 126-byte channel planes and sends one `0x06` device operation per configured group. The color code runs under update flags `0x10` and `0x20`; `0x10` is gated by active effect 18 on this model. The seven-byte `0x08` operation uses the same 520-byte Feature report builder, but its UI meaning is unresolved. See [protocol notes](PROTOCOL.md#custom-color-apply-path). Confirm the UI entry points and flag sources before reusing either operation.
2. **Run one reversible visual test.** Pending a confirmed per-key command. Capture current configuration and saved palette, then apply one traced change to a known slot while someone watches. Record the intended key, neighboring LEDs, and typing behavior. Restore the mode and colors and verify by readback.
3. **Record the result.** Add the confirmed report bytes, required mode, visible result, and restoration check to [PROTOCOL.md](PROTOCOL.md). Use that record to implement the smallest working command below.

## Next implementation

Assume wired USB and one color change at a time. The current `--set-color SLOT RRGGBB` command updates the saved table. Keep its existing behavior unless the hardware test shows that the same operation also renders the color.

| Order | Change | Done when |
| --- | --- | --- |
| 1 | **Complete.** In `probe.py`, make the current `--set-color` success message say that the color was saved. In `test_protocol.py`, cover an unchanged color and a mismatched readback. | The message describes the verified result, an unchanged value sends no write, and a mismatch produces an error. |
| 2 | In `protocol.py`, implement the verified rendering sequence. Reuse the existing report and readback functions where the wire formats match. Keep the operation on one locked device handle. | The report matches the traced sequence, unrelated settings stay intact, and a failed write or readback produces an actionable error. If the sequence temporarily changes saved settings, use the captured baseline to restore them and report any restoration failure. |
| 3 | In `probe.py`, expose the verified operation by numeric slot. Add a command only if rendering requires an action distinct from saving. Keep `--device` required for writes. | The CLI validates inputs and reports the outcome the device can verify. A wired test confirms that one intended LED changes, surrounding LEDs and typing behave normally, and the original state can be restored. |
| 4 | In `test_protocol.py`, cover the new report bytes and any restoration path. In `README.md`, document the verified command and whether its result survives reconnect. | `python3 -m unittest -v` passes. The README matches the observed behavior. Key names can follow after the physical LED mapping is verified. |

Steps 2–4 depend on the reversible visual test above. If it fails, record the observed behavior and leave the saved-color command available while the rendering sequence is investigated.

## Other wired work

| Effects | Evidence | Next check |
| --- | --- | --- |
| 2–3, 5–6, 8–18 | Switching, brightness, and speed passed device readback. | Confirm visible behavior where pending and test effect and speed persistence. |
| 1 | Switching and brightness passed device readback. | Verify the visible brightness change and whether the effect responds to speed. |
| 4, 7 | Switching passed device readback. The app labels them Self-define and Off. | Check the custom lighting path for effect 4. Treat effect 7 as lighting off. |
| 21 | `LedOpt19=21,0,0,0,0,0,0`; its English translation entry is empty. The Windows UI disables its listed controls. | No wired support is exposed by this driver entry. Leave it disabled unless hardware evidence identifies a separate mode. |

| Task | Done when |
| --- | --- |
| Publish the wired effect catalog | Match IDs and names against `LedOpt` and the shipped translations. List the controls verified for each effect and distinguish settings readback from visible behavior. |
| Verify visible behavior and persistence | On the wired MK75, observe effect selection, brightness, speed, and Off where supported. Compare the 16 hardware shortcut modes to the driver's catalog, check normal typing, and compare effect and speed before and after reconnect. Restore the starting configuration. |
| Check driver music modes | Identify the report or settings for the 10 music submodes. Verify each only if the interface and audio behavior are understood. Record whether host audio input is required. |
| Check side lighting | Identify the separate side-light report and verify mode, color, brightness, and speed independently from main-key lighting. Confirm that updates preserve main-key settings. |
| Harden device selection | Look for a read-only identifier that distinguishes the MK75 from other models using `258a:010c`. Verify what happens with multiple matches or a stale device path after reconnect. Require an explicit device path for writes. |
| Handle common failures | Check permission errors, disconnects during an operation, short or unexpected replies, and two utility processes targeting one device. Errors identify the failed operation, and writes stay serialized through readback. |
| Document Linux setup | Add a connect, detect, read, and write walkthrough. Check the instructions after reconnecting and document the narrowest access rule the verified device identifiers support. |

## Later milestones

| Task | Depends on | Done when |
| --- | --- | --- |
| Address LEDs by key name | Visible per-key lighting | Verify the physical LED slots used by names such as Esc, A, and Space. Reject unknown names before writing and keep numeric slots available. |
| Save and restore a lighting profile | Verified writable settings | Save effect and supported settings locally. Validate the profile and device before applying it, report partial failures, and confirm a round trip by readback. Include palette data only once its restore path is verified. |
| Document a wired smoke test | Wired setup and error handling | A second run from a fresh checkout can discover the device, read settings, make one reversible change, and verify restoration. Record the keyboard variant and what was checked. |
| Assess Bluetooth and the 2.4 GHz receiver | Access to each transport | Identify each interface and document any confirmed read operation or concrete blocker. Add controls only after transport-specific commands and restoration are verified. |

Wired USB is the current target. Bluetooth and 2.4 GHz expose different reports and require separate verification.
