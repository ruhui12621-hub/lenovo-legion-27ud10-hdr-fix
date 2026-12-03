# Lenovo Legion Pro 27UD-10 HDR dimming repair

[Download Lenovo-27UD10-HDR-Fix.exe for 64-bit Windows](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/download/v0.1.0/Lenovo-27UD10-HDR-Fix.exe) · [Release notes and checksum](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/v0.1.0)

This tool patches one verified MST9U6 firmware image for the Lenovo Legion Pro 27UD-10 (`68CE`, EDID `LEN68CE`). It skips a firmware call that progressively lowers panel gain after about 40 minutes of HDR. The download is one executable with Python bundled in. You supply the original 8 MiB SPI Flash backup from your monitor.

> [!CAUTION]
> This is an unofficial hardware firmware modification. Flashing erases three sectors, including one that contains boot data. An interruption or incompatible device can leave the screen black and HDMI recovery unavailable. Related damage may be excluded from warranty coverage. The app starts with a read-only check and only begins flashing after you type `APPLY`.

## What the original firmware does

In the tested firmware, a one-second timer feeds the periodic display handler at `0x3814E7`. When HDR is active and the picture mode passes the guard, the handler calls the timed dimming routine at `0x3851FE` from `0x38190F`. In stable HDR, the first gain reduction occurs at **40:01**. The firmware then sends one lower gain per second to the OLED panel over I²C, using register `0x005E`. It sends **111** dimming commands and stops at **41:51** in the tested run.

### Gain timeline

The table applies to both **HDR Photo** and **HDR TB400** in the simulator. The HDR starting gain is `1023`. These numbers are the gain values the firmware sends to the panel. They are neither nits nor readings from a light meter. A row that says “held” reports the most recent gain value, without a new timed write.

| Elapsed stable HDR | Original firmware gain | Original timed write | Patched firmware in the same test |
| --- | ---: | --- | --- |
| 30:00 | 1023, held | No | 1023, held |
| 35:00 | 1023, held | No | 1023, held |
| 39:59 | 1023, held | No | 1023, held |
| 40:00 | 1023, held | No | 1023, held |
| **40:01** | **1019** | **First dimming write** | 1023, held |
| 40:10 | 983 | Yes | 1023, held |
| 40:30 | 903 | Yes | 1023, held |
| 41:00 | 782 | Yes | 1023, held |
| 41:30 | 662 | Yes | 1023, held |
| **41:51** | **578** | **Last dimming write** | 1023, held |
| 41:52 through 45:01 | 578, held | No further writes | 1023, held |

The routine decreases its internal value from `255` to `144` and converts it to the panel value with integer arithmetic, `(gain * 1023 + 127) // 255`. The test advanced the firmware's actual timer and display callbacks for 2,701 seconds in each mode. Input changes or a different initial state can shift when dimming is noticed in everyday use. The display's DDC/CI brightness value and physical brightness are separate measurements. The gain table covers this firmware path only, so a drop caused by another panel or input mechanism can still occur.

## Before running it

| Risk | What can happen |
| --- | --- |
| **Bricking** | Losing power or HDMI, a GPU driver reset, or a programming fault can leave the Flash partly erased or programmed. Update of the three sectors is non-atomic. A black screen may require board-level SPI recovery, service, or board replacement. The ability to recover via a separate programmer has not been verified on this board. The original dump is necessary recovery data but does not guarantee a working recovery channel. |
| **Warranty** | Unofficial firmware modification can affect a warranty claim. Damage attributed to the modification may be excluded or billed as an out-of-warranty repair. Coverage depends on the terms for your unit, the country of purchase, the cause of damage, and statutory rights. See [Lenovo's consumer monitor warranty information for China](https://iknow.lenovo.com.cn/detail/431230) and [its China service terms](https://newsupport.lenovo.com.cn/policyDetails.html?docid=1282893416968). |
| **OLED wear and heat** | Maintaining higher brightness for longer can increase energy use, heat, and OLED wear. The dimming behavior is established by firmware tracing, but Lenovo's purpose for this routine and the long-term wear or burn-in impact of bypassing it are unknown. Selected OLED maintenance paths passed simulation. |
| **Different units or firmware** | A matching model name, menu version, or JEDEC ID alone cannot establish compatibility. The program requires the exact verified full-dump hash, the expected display and Flash geometry, and exact live bytes. Other firmware builds, board variants, GPUs, and display routes remain untested. |
| **Incomplete real-world testing** | One monitor accepted the patch, restarted on leaving ISP, and responded to DDC/CI in HDMI 240 Hz, 10-bit HDR. Long-duration brightness on hardware, a power-disconnected cold boot, other modes, and long-term reliability remain to be tested. |

## Run the single-file download

You need Windows 64-bit, an AMD GPU driver with ADL, a direct HDMI connection, and your monitor's original 8 MiB SPI Flash backup. The tested ADL route is `adapter=0`, `display=4`. These are AMD driver indices. A different display route may fail the read-only check. See the [original read-only firmware reader and analysis](https://github.com/ruhui12621-hub/testssss) for how the verified backup was obtained.

1. Close HDRReset and other monitor control tools. Download and double-click `Lenovo-27UD10-HDR-Fix.exe`.
2. Choose the original `.bin` in the file picker. The app checks the backup and reads the monitor. The screen can briefly reconnect when the program exits ISP mode for the check.
3. Review the result. `already_repaired` means the live sectors already match the patch. If the check passes and you accept the risks, type `APPLY` and press Enter. Keep the computer and monitor powered and the HDMI cable connected until the operation ends.
4. `repair_written_and_verified` means the affected areas passed readback and the same EDID returned after ISP exit. A fresh read-only check can independently confirm the installed patch. Allow the monitor to run in HDR past the original trigger time to evaluate the actual brightness behavior separately.

The executable prints each journal path and stores logs in `%LOCALAPPDATA%\Lenovo27UD10HDRFix\logs`. If a log contains `isp_reset_withheld`, keep power and HDMI connected and save the log before taking further action. That message means an erase or program operation may be incomplete and the app held off on sending its reset command. A regular rerun does not recover a mixed original/patched image.

The release is unsigned. The [release notes](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/v0.1.0) give the executable's SHA-256. In PowerShell, use `Get-FileHash -Algorithm SHA256 .\Lenovo-27UD10-HDR-Fix.exe` to compare the download. The backup and patched Flash images stay on your computer.

## How the patch is built

1. Require the exact 8 MiB backup SHA-256. Confirm both original CRC32 values and the compression trailer before creating a candidate.
2. At **AEON runtime address** `0x38190F`, replace the four-byte `b.jal 0x3851FE` instruction (`E4 00 71 DE`) with two NOPs (`80 01 80 01`). Execution resumes at `0x381913`. The caller reloads `r7` and does not consume the dimming function's return value. Ordinary brightness setters can still write the panel gain register.
3. Modify the raw DEFLATE stream using same-length local re-encoding. Fully decompress both images and compare the entire output byte for byte. The four instruction bytes are the sole difference in the decoded program.
4. Update both stored MStar CRC32 fields. The polynomial is `0x04C11DB7`, processed MSB-first with initial and final XOR values of zero. Check the candidate SHA-256 and the allowed byte ranges again.

| Flash offset | Changed bytes | Purpose |
| --- | ---: | --- |
| `0x145983–0x145998` | 22 | Same-length DEFLATE re-encoding |
| `0x010014–0x010017` | 4 | Little-endian main image CRC32 over `[0x040080, 0x1A0C22)` |
| `0x1D0C40–0x1D0C43` | 4 | Big-endian package CRC32 over `[0x000000, 0x1D0C40)` |

The compression footer stays `B0 59 1F 00 DB 6B`. The firmware's SPI boot code reads the first four bytes as the decoded length, `0x1F59B0`. In emulation, the firmware's own inflater produced the entire expected decoded program from the original and patched images. A control with `00 00` as the last two bytes and both CRC32 values recomputed also passed the same boot path. Another control with the decoded length set to 4,096 produced only 4,096 bytes, yet still jumped to the application entry point. This is why the boot test compares the full decoded program as well as checking the jump. Both stored CRC32 calculations cover the trailing two bytes.

| Image | SHA-256 |
| --- | --- |
| Required original backup | `aa4284d0e4117760b77be1b2447a08244858262a7c9475f52fe966c3dab3fafc` |
| Expected patched image | `1c18c9a00f2d1a3386bd41a1b46f1622ed48a5df7d299559647c4a819423df46` |

## What the Flash writer checks

1. **Identify the device and Flash.** Verify the monitor's EDID signature and checksum. Read JEDEC ID, SFDP, and status registers twice. Require JEDEC `C2 20 17`, 8 MiB capacity, three-byte addressing, and confirmed 4 KiB sector erase support with opcode `0x20`. Chip variants can share a JEDEC ID, which is why the erase size comes from SFDP. Unexpected protection, busy, or failure flags block the operation.
2. **Read and compare before writing.** Read ten 4 KiB sectors twice, covering the three target sectors, both neighbors of each, and the compression footer. For an update, all audited bytes must match the original backup. A fully matching patched set returns `already_repaired`. Mixed or unknown contents block writing. The `apply` operation repeats the audit in its own ISP session.
3. **Verify the transport and write latch.** Check that a full 128-byte payload can pass through ADL and the ISP bridge using a read command. The tested Windows route rejects a 256-byte programming payload, so the writer uses two aligned 128-byte operations per 256-byte page and reads back the whole page. Before the first erase, `apply` tests the volatile Write Enable and Write Disable latch.
4. **Program three sectors in order.** Write `0x145000` (code), `0x1D0000` (package CRC32), then `0x010000` (main image CRC32 and boot-related data). Recheck the original sector immediately before erasing. Confirm all `FF` after erase and verify both neighboring sectors. Poll status, validate each programmed page, validate every complete sector, and reread the ten-sector audit set before exiting ISP.
5. **Keep a failure record.** A Windows session lock prevents two instances of the same writer from accessing ISP at once. `apply` also asks Windows to prevent idle sleep. The journal is flushed during the update. If a write may have started and final readback fails, the program leaves ISP reset unsent. On success, it exits ISP and checks that the same EDID returns.

The program changes **30 bytes of content** but must erase and rewrite **three 4 KiB sectors** because NOR Flash programming alone cannot change a zero bit back to one. A power-cut model checked all six sector orders. Every one of the 18 snapshots taken immediately after an erase failed at least one known CRC32 check. This shows the non-atomic failure window. It does not estimate the rate at which real hardware will brick.

## Source and validation

| Source file | Role |
| --- | --- |
| [`mst9u6_hdr_repair.py`](mst9u6_hdr_repair.py) | Validates the original backup, produces the patch, calculates CRCs, and implements the read-only ADL transport. |
| [`mst9u6_flash.py`](mst9u6_flash.py) | Checks the device and implements the guarded erase, program, readback, and logging flow. |
| [`launch_mst9u6_repair.py`](launch_mst9u6_repair.py) | Runs the file picker and confirmation flow. The single-file executable bundles this entry point and the two core modules. |
| [`mst9u6_test_flash.py`](mst9u6_test_flash.py) | Runs the same writer against a simulated SPI NOR device and tests interruption, protection, and readback failures. |

With Python 3.12 installed, these commands run the launcher, generate a candidate offline, or run the simulated writer from the repository folder. Replace the example path with your original backup.

```powershell
$backup = 'C:\path\to\original-8m.bin'
python launch_mst9u6_repair.py $backup
python mst9u6_hdr_repair.py build $backup --candidate .\candidate.bin --audit .\build-report.json
python mst9u6_test_flash.py $backup
```

The writer simulation produced an exact match across all 8 MiB, and fault tests covered bad erase geometry, write protection, data truncation, neighbor erasure, incorrect readback, and lost communication during programming. The firmware simulation produced no timed dimming writes after patching in either tested HDR mode. Ordinary HDR/SDR gain changes, the same-preset reset path, and selected OLED maintenance paths passed regression checks. The real monitor accepted the three-sector update. A separate, later ISP session read the ten audit sectors twice and found them identical to the candidate. The decoded firmware, flash contents, and actual light output are three distinct checks.

### References

- [Original MST9U6 firmware analysis](https://github.com/ruhui12621-hub/testssss/blob/38013a86efa8b2fb658ba50eeb646c061cc6d772/MST9U6_firmware_static_analysis_20261202.md) · [Lenovo product information](https://support.lenovo.com/us/en/solutions/pd500819-lenovo-legion-pro-27ud-10-overview)
- [flashrom MStar DDC ISP implementation](https://github.com/flashrom/flashrom/blob/main/programmers/mstarddc_spi.c) · [AMD ADL I²C and DDC](https://gpuopen-librariesandsdks.github.io/adl/group__I2CDDCEDIDAPI.html)
- [Macronix serial Flash documentation](https://www.macronix.com/Lists/Datasheet/Attachments/8602/MX25L6436E%2C%203V%2C%2064Mb%2C%20v2.0.pdf) · [PyInstaller one-file packaging](https://www.pyinstaller.org/en/stable/operating-mode.html)
