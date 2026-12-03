# Lenovo Legion Pro 27UD-10 HDR dimming repair

This tool skips a firmware timer that lowers HDR panel gain after about 40 minutes. It supports one verified firmware image for the Lenovo Legion Pro 27UD-10.

> [!IMPORTANT]
> **Requires 64-bit Windows and a monitor connected directly to an AMD GPU by HDMI.** NVIDIA and Intel display outputs are unsupported. If your PC has more than one GPU, the HDMI port you use must be wired to the AMD GPU.

[Download Lenovo-27UD10-HDR-Fix.exe](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/download/v0.1.0/Lenovo-27UD10-HDR-Fix.exe) · [Release and download checksum](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/v0.1.0)

> [!CAUTION]
> This is an unofficial firmware repair. If flashing is interrupted, the monitor may no longer start and may need hardware service. Damage caused by the modification may affect warranty coverage. [Lenovo warranty information](https://iknow.lenovo.com.cn/detail/431230)

## Quick start

1. **Get your original backup.** You need the original **8 MiB `.bin` file saved from this monitor before flashing**. Stop here if you do not have it. This executable checks a backup you supply. [Read an original backup](docs/backup.md)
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

### Function chain and register

The addresses are from the verified AEON firmware. The names describe each function's observed role. `OLEDAdjustBrightness` and `BrightnessReg` are strings printed by the gain conversion function.

```text
0x397165  Millisecond timer sets the one-second flag at RAM 0x48AD6F
0x3814E7  The periodic display handler consumes that flag
0x38190F  The call patched out by this repair
0x3851FE  The timed gain ramp lowers the value in RAM at 0x48418A
0x341E4A  The 8-bit gain wrapper passes the gain to the converter
0x3DD694  OLEDAdjustBrightness converts the gain to 10 bits
0x38142E  The panel writer prepares register 0x005E and the 16-bit payload
0x3503AF  The I²C transfer sends it to OLED panel address 0x30 (7-bit)
```

**The patch changes the instruction at `0x38190F`.** It replaces the four-byte call to `0x3851FE` with two NOPs and resumes at `0x381913`. `0x005E` is the panel register the skipped routine would have written. The ordinary brightness setter at `0x341E71` can still write to it. [Full call trace and captured I²C bytes](docs/research-record.md#firmware-map-and-patch)

### Gain timeline

The firmware starts with an internal 8-bit gain of `255`. Each ramp step subtracts `1`, down to `144`. The converter multiplies by `1023`, adds `127` for rounding, then divides by `255` using integer division. So `255 → 1023`, `254 → 1019`, and `144 → 578`.

```text
panel_gain = (internal_gain * 1023 + 127) // 255
```

This is the **simulated gain**, in firmware units. It does not convert to measured luminance or a percentage on the monitor's menu. “Held” means there was no new timed write at that point.

| Time in stable HDR | Original internal gain (0–255) | Original panel gain (0–1023) | Patched panel gain |
| --- | ---: | ---: | ---: |
| 30:00 | 255 | 1023, held | 1023, held |
| 35:00 | 255 | 1023, held | 1023, held |
| 39:59 | 255 | 1023, held | 1023, held |
| 40:00 | 255 | 1023, held | 1023, held |
| **40:01** | **254** | **1019, first reduction** | **1023, held** |
| 40:10 | 245 | 983 | 1023, held |
| 40:30 | 225 | 903 | 1023, held |
| 41:00 | 195 | 782 | 1023, held |
| 41:30 | 165 | 662 | 1023, held |
| **41:51** | **144** | **578, final reduction** | **1023, held** |
| 41:52–45:01 | 144 | 578, held | 1023, held |

**What was verified on hardware.** One monitor was flashed, restarted, and worked at HDMI 240 Hz in 10-bit HDR. Its Flash was read back in a separate session. Physical brightness after 40 minutes, a cold boot after disconnecting power, and long-term OLED wear remain unverified.

[Technical notes](docs/technical.md) explain the exact firmware image, instruction patch, and Flash checks. The [research handoff](docs/research-record.md) preserves the evidence, findings that did not pan out, and steps to reproduce the offline tests.
