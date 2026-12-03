# Lenovo Legion Pro 27UD-10 HDR dimming repair

This tool skips a firmware timer that lowers HDR panel gain after about 40 minutes. It supports one verified firmware image for the Lenovo Legion Pro 27UD-10.

> [!IMPORTANT]
> **Requires 64-bit Windows and a monitor connected directly to an AMD GPU by HDMI.** NVIDIA and Intel display outputs are unsupported. If your PC has more than one GPU, the HDMI port you use must be wired to the AMD GPU.

[Download Lenovo-27UD10-HDR-Fix.exe](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/download/v0.1.0/Lenovo-27UD10-HDR-Fix.exe) · [Release and download checksum](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/v0.1.0)

> [!CAUTION]
> This is an unofficial firmware repair. If flashing is interrupted, the monitor may no longer start and may need hardware service. Damage caused by the modification may affect warranty coverage. [Lenovo warranty information](https://iknow.lenovo.com.cn/detail/431230)

## Quick start

1. **Get your original backup.** You need the original **8 MiB `.bin` file saved from this monitor before flashing**. Stop here if you do not have it. This executable checks a backup you supply. [Exact backup requirements and read-only reader source](docs/technical.md#supported-hardware-path)
2. **Open the app and pick the backup.** Close HDRReset and other monitor control apps. Double-click the downloaded `.exe` and select your `.bin`. The first check only reads the monitor's firmware. The screen may briefly go black and come back.
3. **Wait for `Read-only check passed.`** Press Enter without typing to close without flashing. To start flashing, type `APPLY` and press Enter. Keep the PC and monitor powered and the HDMI cable connected until the app finishes.

| What you see | What it means |
| --- | --- |
| `The audited Flash sectors already match the repair.` | The patch is already installed. There is nothing to flash. |
| `Programming and sector readback passed.` | The app wrote the patch and read it back successfully. |
| `Stopped.` | Save the log at the path shown after `Journal:`. If the app says `Keep the monitor powered and connected`, leave power and HDMI connected. Do not rerun the app or restart the monitor until the log has been reviewed. |

The download is a single executable. Python is bundled. Logs are saved in `%LOCALAPPDATA%\Lenovo27UD10HDRFix\logs`.

## What changes after 40 minutes

The original firmware starts lowering panel gain at **40:01** in both tested HDR presets, HDR Photo and HDR TB400. It writes a lower value once a second, for 111 writes total. The patch skips that specific routine. Normal HDR and SDR brightness controls passed the simulator checks.

### Gain timeline

These are **panel gain values from the simulator**, not measured brightness. “Held” means the timer sent no new value at that point.

| Time in stable HDR | Original gain | Patched gain |
| --- | ---: | ---: |
| 30:00 | 1023, held | 1023, held |
| 35:00 | 1023, held | 1023, held |
| 39:59 | 1023, held | 1023, held |
| 40:00 | 1023, held | 1023, held |
| **40:01** | **1019, first reduction** | **1023, held** |
| 40:10 | 983 | 1023, held |
| 40:30 | 903 | 1023, held |
| 41:00 | 782 | 1023, held |
| 41:30 | 662 | 1023, held |
| **41:51** | **578, final reduction** | **1023, held** |
| 41:52–45:01 | 578, held | 1023, held |

**What was verified on hardware.** One monitor was flashed, restarted, and worked at HDMI 240 Hz in 10-bit HDR. Its Flash was read back in a separate session. Physical brightness after 40 minutes, a cold boot after disconnecting power, and long-term OLED wear remain unverified.

[Technical notes](docs/technical.md) explain the exact firmware image, instruction patch, and Flash checks. The [research handoff](docs/research-record.md) preserves the evidence, findings that did not pan out, and steps to reproduce the offline tests.
