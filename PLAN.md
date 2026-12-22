# LINGBAO MK75 Linux compatibility plan

The wired Python utility reads configuration, changes brightness and speed for effects 15, 17, and 18, and switches between those effects. Hardware readback verified these operations, and a controlled USB reconnect confirmed brightness persistence. Writes now require an explicit device path and hold one locked handle through readback. See the [project log](README.md) for build details and observations.

## Next milestone

Make the wired utility reliable on the intended keyboard, then add lighting effects that the MK75 confirms on hardware.

1. **Identify the keyboard before enabling writes.** Multiple models share USB ID `258a:010c`. Investigate a read-only model or firmware identifier and verify it on the MK75. If no unique identifier is available, require explicit selection of the intended device before writing. Verify that another model with the same USB ID cannot be selected automatically.
2. **Keep each update on one open device.** Read, write, and verify on the same file descriptor. Serialize utility operations on that device so two processes cannot overwrite each other's changes. Validate the response fields confirmed by a live trace, in addition to length and signature. Check that a disconnect or rejected response stops the operation and that a no-op sends no configuration write.
3. **Expand effect support from hardware evidence.** Record the active effect ID and configuration after selecting onboard effects with the keyboard controls. Confirm any display names against the Windows app's model data. Enable a new effect after verifying its selection and restoration, then verify its brightness and speed separately if supported.
4. **Finish user-facing verification.** Confirm visible brightness, speed, and effect changes, and type during and after a change. Check that the chosen effect and speed survive reconnecting. Keep the usage examples in the project log aligned with the verified commands.

Wired USB is the current target. Evaluate Bluetooth and 2.4 GHz separately if they become a priority because their descriptors expose different reports.
