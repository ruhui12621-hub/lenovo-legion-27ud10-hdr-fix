# Lenovo Legion Pro 27UD-10 HDR firmware fixes

This repository provides two Windows firmware updaters for the tested **Lenovo Legion Pro 27UD-10** firmware build. Both skip the timed HDR dimming at 40:01 and select the brighter panel profile for HDR Auto.

## Downloads

| Release | Download | What it changes |
| --- | --- | --- |
| Dimming-Auto dual-v1.0.1 (original release) | [Windows EXE](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/download/dual-v1.0.1/Lenovo-27UD10-HDR-Dimming-Auto.exe) | Timed HDR dimming and the HDR Auto panel profile |
| HDR Auto Fix V8 | [Windows EXE](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/download/hdrauto-v8/Lenovo-27UD10-HDR-Select-V8.exe) | Adds the D65 white-point descriptor, routes the HDR colour calculation through the white-point path, and shares the factory linear Gamma table across the fallback configurations |

The V8 EXE has two targets. Choose `1` for the same Dual v1.0.1 firmware as the original release, or `2` for V8. A checked row (`[x]`) shows a change from factory. [V8 changes, supported sources, and verification](docs/v8-handoff.md)

## Flashing

Use Windows x64 and a direct HDMI connection from a supported AMD GPU with ADL. The updater verifies the monitor and the live Flash fingerprint before offering a write. It accepts the exact supported firmware fingerprints listed in the V8 handoff. Close HDRReset and other monitor utilities before starting.

1. Open the updater. In the V8 EXE, select a target and let the read-only check finish.
2. Check the displayed source and rewrite plan. Type `APPLY` to write, or press Enter to exit.
3. Keep the PC, monitor, and HDMI connection active through readback and the display reconnect.

The updater handles the known write sectors and does not create a backup. [Backup guide](docs/backup.md) · [Flash verification and recovery behaviour](docs/technical.md)

## Source and documentation

| Location | Contents |
| --- | --- |
| [src/](src/README.md) | Dual v1.0.1 and the shared Flash reader, writer, and verifier |
| [src/v8/](src/v8/README.md) | V8 firmware builder, two-target updater, and offline verification |
| [tools/](tools/README.md) | Read-only acquisition and diagnostics |
| [research/](research/) | Firmware reference, AEON emulator, and verification fixtures |
| [archive/](archive/README.md) | Earlier firmware, experimental scripts, and release history |

[Build the official releases](docs/build-release.md) · [V8 technical handoff](docs/v8-handoff.md) · [License](LICENSE)
