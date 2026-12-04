# Lenovo Legion Pro 27UD-10 HDR dimming firmware repair

This tool **writes a persistent patch to the monitor's SPI Flash** to skip the routine that lowers HDR brightness after about 40 minutes. HDRReset sends display-control commands from Windows while the monitor is running.

> [!CAUTION]
> **Unofficial firmware flashing can brick the monitor.** The app has no automatic backup or recovery. A failed or interrupted write can leave the monitor unable to start, and recovery may require board-level service. Damage caused by the modification may affect warranty coverage. [Risks and recovery](docs/technical.md#risks-and-recovery) · [Lenovo warranty information](https://iknow.lenovo.com.cn/detail/431230)

> [!IMPORTANT]
> **Only one verified firmware build is supported.** To flash, the monitor's checked 1.82 MiB Flash range must match the reference exactly by SHA-256. Even another 27UD-10 can have different firmware. Any mismatch stops the program before erase, so compatibility may be limited to a subset of units. [Verified Flash range and hashes](docs/technical.md#image-hashes)
>
> **Requires 64-bit Windows and direct HDMI from an AMD GPU.** NVIDIA and Intel display outputs are unsupported. The repair uses fixed AMD driver indices (`adapter=0`, `display=4`). [Check the HDMI route](docs/backup.md#check-the-hdmi-route)

[Download Lenovo-27UD10-HDR-Fix.exe](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/download/v0.2.0/Lenovo-27UD10-HDR-Fix.exe) · [Release and download checksum](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/v0.2.0)

## Quick start

1. **Open the app.** Close HDRReset and other monitor control apps. Double-click the EXE. No backup file is required.
2. **Wait for `Read-only check passed.`** The app reads ten Flash sectors twice and matches them against the reference. The display may go dark or reinitialize.
3. **Choose whether to flash.** Press Enter to exit. If you accept the risk, type `APPLY` and press Enter. Before the first erase, the app checks the SHA-256 of the whole 1.82 MiB region covered by the firmware checksums and nearby guard sectors. This pass can take several minutes. Keep the PC and monitor powered and the HDMI cable connected until the app finishes.

| What you see | What it means |
| --- | --- |
| `The ten audited Flash sectors already match the repair.` | The checked sectors match the installed patch. There is nothing to flash. |
| `Programming and sector readback passed.` | The app wrote the patch and read it back successfully. |
| `Stopped.` | Save the log at the path shown after `Journal:`. If the app says `Keep the monitor powered and connected`, leave power and HDMI connected. Do not rerun the app or restart the monitor until the log has been reviewed. |

The download is a single executable with Python bundled. Logs are saved in `%LOCALAPPDATA%\Lenovo27UD10HDRFix\logs`. An [optional full Flash backup](docs/backup.md) is a separate procedure and cannot guarantee recovery.

## What changes after 40 minutes

In the HDR Photo and HDR TB400 simulations, the original firmware starts at **1023**, first drops to **1019 at 40:01**, and reaches **578 at 41:51**. The patched firmware holds **1023** throughout the same timed test. Ordinary HDR and SDR brightness controls passed separate simulator checks.

### Gain timeline

The table shows the original firmware's internal gain (0–255) alongside simulated values for OLED panel register **`0x005E`**. **Held** means the timer left the previous register value in effect.

| Time in stable HDR | Original internal gain (0–255) | Original `0x005E` | Patched `0x005E` |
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

### Function chain and register

The timed dimming path and ordinary brightness controls use the same panel writer. The flowchart shows where the original and patched firmware diverge.

```mermaid
flowchart TD
    accTitle: Original and patched HDR gain paths
    accDescr: The one-second timer leads to a call that lowers panel gain in the original firmware. The patch skips that call, while ordinary brightness controls can still reach the shared OLED register writer.
    tick["Tick · 0x397165<br/>1 s flag · RAM 0x48AD6F"]
    callsite["Handler · 0x3814E7<br/>Timed call · 0x38190F"]
    ramp["Timed ramp · 0x3851FE<br/>Gain RAM · 0x48418A"]
    resume["Resume · 0x381913<br/>No timed write"]
    scale["8-bit wrapper · 0x341E4A<br/>10-bit scaling · 0x3DD694"]
    normal["Ordinary brightness<br/>Setter · 0x341E71"]
    writer["Panel writer · 0x38142E<br/>I²C send · 0x3503AF"]
    panel["OLED I²C · 0x30<br/>Gain register · 0x005E"]

    tick --> callsite
    callsite -->|Original| ramp
    callsite -.->|Patched| resume
    ramp --> scale --> writer
    normal --> writer
    writer --> panel
```

The function labels describe observed behavior in the AEON firmware. `OLEDAdjustBrightness` and `BrightnessReg` are diagnostic strings from the converter at `0x3DD694`. [Full call trace and captured I²C bytes](docs/research-record.md#firmware-map-and-patch)

### What the patch changes

**Decoded AEON instruction at `0x38190F`** — `E4 00 71 DE` → `80 01 80 01`. The original `b.jal 0x3851FE` calls the timed dimming routine. The two replacement NOP instructions let execution continue at `0x381913` without that call.

The instruction is stored inside a compressed firmware image. The actual changes in SPI Flash are as follows. CRC32 byte sequences are shown in their stored order.

| SPI Flash offsets | Original → patched bytes | Meaning |
| --- | --- | --- |
| `0x010014–0x010017` | `C9 3B DC E6` → `46 2C 3A 0C` | Main image CRC32, stored little-endian. Its value changes from `0xE6DC3BC9` to `0x0C3A2C46`. |
| `0x145983–0x145998` | 22-byte sequence below | Same-length DEFLATE rewrite. After decompression, the only byte changes are the four instruction bytes above. |
| `0x1D0C40–0x1D0C43` | `81 67 08 74` → `28 FC FD B3` | Package CRC32, stored big-endian. It covers the updated main image and its checksum field. |

```text
0x145983 original  2D 47 3C 7F 31 38 B2 E3 88 B1 54 B4 F6 E6 62 4D 57 96 8A CF 1F E6
0x145983 patched   AD 9E D4 93 C1 CD CD 71 C4 58 2A 5A 7B 73 B1 A6 2B 4B 05 5E 2E E4
```

The images differ by **30 stored bytes** across three 4 KiB sectors. The updater erases and rewrites those sectors because some changed bits must go from `0` to `1`. [Checksum coverage and write checks](docs/technical.md#repair-design)

[Technical notes](docs/technical.md) explain the exact firmware image, instruction patch, and Flash checks. The [research handoff](docs/research-record.md) preserves the evidence, findings that did not pan out, and steps to reproduce the offline tests.
