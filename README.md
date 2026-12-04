# Lenovo Legion Pro 27UD-10 HDR dimming repair

This tool skips a firmware timer that lowers HDR panel gain after about 40 minutes. It supports one verified firmware image for the Lenovo Legion Pro 27UD-10.

> [!IMPORTANT]
> **Requires 64-bit Windows and direct HDMI from an AMD GPU.** NVIDIA and Intel display outputs are unsupported. This release uses fixed AMD driver indices (`adapter=0`, `display=4`) and was tested on one Lenovo Legion Pro 27UD-10 with a matching firmware image. Check the route before reading a backup if you are unsure which GPU drives the port. [Check the HDMI route](docs/backup.md#check-the-hdmi-route)

[Download Lenovo-27UD10-HDR-Fix.exe](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/download/v0.1.0/Lenovo-27UD10-HDR-Fix.exe) · [Release and download checksum](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/v0.1.0)

> [!CAUTION]
> This is an unofficial firmware repair. If flashing is interrupted, the monitor may no longer start and may need hardware service. Damage caused by the modification may affect warranty coverage. [Lenovo warranty information](https://iknow.lenovo.com.cn/detail/431230)

## Quick start

1. **Get your original backup.** If you already have the original **8 MiB `.bin` saved from this monitor before flashing**, use it in step 2. You can [verify it offline](docs/backup.md#verify-an-existing-backup) first. If you need a backup, [read and verify one](docs/backup.md#read-an-original-backup) before continuing.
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

The table follows the OLED panel gain register **`0x005E`** on the panel's internal I²C bus (7-bit device address `0x30`). Values are simulated firmware gain units. **Write** marks a value sent by the timer. **Held** displays the last value still in effect with no new timed write. A light meter would be needed to measure physical luminance.

| Time in stable HDR | Original 8-bit gain | Original `0x005E` | Patched `0x005E` |
| --- | ---: | --- | --- |
| 30:00 | 255 | Held 1023 (`0x03FF`) | Held 1023 (`0x03FF`) |
| 35:00 | 255 | Held 1023 (`0x03FF`) | Held 1023 (`0x03FF`) |
| 39:59 | 255 | Held 1023 (`0x03FF`) | Held 1023 (`0x03FF`) |
| 40:00 | 255 | Held 1023 (`0x03FF`) | Held 1023 (`0x03FF`) |
| **40:01** | **254** | **First write 1019 (`0x03FB`)** | Held 1023 (`0x03FF`) |
| 40:10 | 245 | Write 983 (`0x03D7`) | Held 1023 (`0x03FF`) |
| 40:30 | 225 | Write 903 (`0x0387`) | Held 1023 (`0x03FF`) |
| 41:00 | 195 | Write 782 (`0x030E`) | Held 1023 (`0x03FF`) |
| 41:30 | 165 | Write 662 (`0x0296`) | Held 1023 (`0x03FF`) |
| **41:51** | **144** | **Final write 578 (`0x0242`)** | Held 1023 (`0x03FF`) |
| 41:52–45:01 | 144 | Held 578 (`0x0242`) | Held 1023 (`0x03FF`) |

The original timer subtracts 1 from its internal gain at each step, from `255` down to `144`. The converter scales the 8-bit range (0–255) to the panel's 10-bit range (0–1023) using integer division with rounding to the nearest value.

```text
panel_gain = (internal_gain * 1023 + 127) // 255
```

### Function chain and register

The timed dimming path and ordinary brightness controls use the same panel writer. The flowchart shows where the original and patched firmware diverge.

```mermaid
flowchart TD
    accTitle: Original and patched HDR gain paths
    accDescr: The one-second timer leads to a call that lowers panel gain in the original firmware. The patch skips that call, while ordinary brightness controls can still reach the shared OLED register writer.
    tick["Millisecond tick · 0x397165<br/>Sets the one-second flag at RAM 0x48AD6F"]
    handler["Periodic display handler · 0x3814E7"]
    callsite{"Timed call at 0x38190F"}
    ramp["Lower gain at RAM 0x48418A<br/>Timed ramp · 0x3851FE"]
    resume["Resume at 0x381913<br/>No timed panel write"]
    scale["8-bit gain wrapper · 0x341E4A<br/>10-bit gain conversion · 0x3DD694"]
    normal["Ordinary brightness setter<br/>0x341E71"]
    writer["Shared panel writer · 0x38142E<br/>I²C transfer · 0x3503AF"]
    panel["OLED at I²C address 0x30<br/>Gain register 0x005E"]

    tick --> handler --> callsite
    callsite -->|Original firmware| ramp
    callsite -.->|Patched firmware| resume
    ramp --> scale --> writer
    normal --> writer
    writer --> panel
```

**The patch replaces the four-byte call at `0x38190F` with two NOPs.** The function labels describe observed behavior in the AEON firmware. `OLEDAdjustBrightness` and `BrightnessReg` are diagnostic strings from the converter at `0x3DD694`. [Full call trace and captured I²C bytes](docs/research-record.md#firmware-map-and-patch)

**What was verified on hardware.** One monitor was flashed and reinitialized on ISP exit. HDMI 240 Hz and 10-bit HDR worked afterward, and the audited Flash sectors matched the patch in a separate readback session. Physical brightness after 40 minutes, a cold boot after disconnecting power, and long-term OLED wear remain unverified.

[Technical notes](docs/technical.md) explain the exact firmware image, instruction patch, and Flash checks. The [research handoff](docs/research-record.md) preserves the evidence, findings that did not pan out, and steps to reproduce the offline tests.
