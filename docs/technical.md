# Technical notes

[Back to the download and quick start](../README.md)

For the investigation history, matched hardware audit results, and runnable AEON checks, see the [research handoff](research-record.md).

## Supported hardware path

The Windows executable uses AMD ADL over direct HDMI to reach the MStar ISP bridge. It uses fixed ADL indices `adapter=0` and `display=4`, as tested on one unit. An AMD GPU by itself does not establish compatibility. The monitor EDID, Flash parameters, [original backup SHA-256](#image-hashes), and live sectors must also match. The [backup guide and full read-only reader](backup.md) document how to acquire and verify the source image.

## Firmware timing

The periodic display handler at `0x3814E7` consumes a one-second timer event. With stable HDR input and an eligible preset, its call at `0x38190F` reaches the dimming routine at `0x3851FE`. The first reduction occurs at **40:01**. The routine sends a lower gain to OLED panel I²C register `0x005E` each second, for **111 writes** through **41:51**. Its internal value falls from `255` to `144`. The panel value is `(gain * 1023 + 127) // 255`.

The [gain timeline](../README.md#gain-timeline) came from executing the firmware timer and display callbacks in an AEON simulator. It shows panel I²C gain commands under stable HDR in two presets. It does not measure light output or prescribe a gain for other brightness paths.

## Repair design

### Building the patch

The builder checks the original SHA-256, compression footer, and both stored CRC32 values. It replaces the four-byte AEON instruction `b.jal 0x3851FE` (`E4 00 71 DE`) at runtime address `0x38190F` with two NOPs (`80 01 80 01`). Execution resumes at `0x381913`. The caller reloads `r7` and does not use a return value from the skipped function. Ordinary gain writes can still reach `0x005E`.

The raw DEFLATE change preserves the stream length and layout. The builder fully decompresses and compares both images and requires the four instruction bytes to be the only decoded difference. It then updates the two MStar CRC32 fields using polynomial `0x04C11DB7`, MSB-first, with zero initial state and zero final XOR. The compression footer `B0 59 1F 00 DB 6B` is retained.

| Flash range | Changed bytes | Purpose |
| --- | ---: | --- |
| `0x145983–0x145998` | 22 | Local DEFLATE patch |
| `0x010014–0x010017` | 4 | Main image CRC32, little-endian, over `[0x040080, 0x1A0C22)` |
| `0x1D0C40–0x1D0C43` | 4 | Package CRC32, big-endian, over `[0x000000, 0x1D0C40)` |

### Writing and verifying Flash

The launcher first runs a read-only audit. Typing `APPLY` starts a new ISP session that repeats the safety checks before any erase.

```mermaid
flowchart TD
    accTitle: Flash audit, confirmation, and readback
    accDescr: The launcher audits the monitor before any erase. An audit failure or an already repaired monitor ends the run without a write. For original Flash contents, the user must type APPLY before the tool repeats its checks, writes the three sectors, and verifies the result.
    backup["Select the original 8 MiB backup"]
    audit{"Read-only audit result"}
    stopped["Stop before erasing"]
    installed["Already repaired<br/>No erase or program"]
    confirm{"Did the user type APPLY?"}
    repeatCheck["Recheck in a new ISP session<br/>Test the write-enable latch"]
    writeSectors["Erase, program and verify<br/>three 4 KiB sectors"]
    verify["Read back all ten audited sectors"]
    reconnect["Exit ISP and verify the same EDID"]

    backup --> audit
    audit -->|Failed check| stopped
    audit -->|Patch already present| installed
    audit -->|Original Flash matches| confirm
    confirm -->|No| stopped
    confirm -->|Yes| repeatCheck
    repeatCheck -->|Checks pass| writeSectors
    writeSectors -->|Page and sector checks pass| verify
    verify -->|Matches the patched image| reconnect
```

If an erase or program may be incomplete, the writer records the failure in the journal and withholds the ISP reset. Follow the launcher's message about keeping power and HDMI connected.

1. **Identify the hardware.** Match the EDID and its checksum, then reach the MStar ISP bridge at DDC I²C address `0x49` through AMD ADL. Read JEDEC, SFDP, and status registers twice. Require ID `C2 20 17`, 8 MiB, three-byte addressing, and SFDP confirmation that opcode `0x20` erases **4 KiB**. An unexpected protection, busy, or failure flag stops the run.
2. **Audit live bytes and transport.** Read ten sectors twice, including the three targets, their immediate neighbors, and the compression footer. A write requires exact original bytes. A read opcode clocks a full **128-byte** payload to verify transport without programming Flash. `apply` repeats the audit in its own ISP session and checks the volatile Write Enable and Write Disable latch before the first erase.
3. **Erase and program.** Recheck each original sector just before its erase. Process `0x145000` (compressed code), `0x1D0000` (package CRC), then `0x010000` (main CRC and boot-related data). Verify the erased sector is all `FF` and both neighbors still match the backup. Program in aligned 128-byte chunks because the tested ADL route rejected a full 256-byte programming payload. Poll status and verify each 256-byte page and each complete sector.
4. **Finish or stop.** Reread all ten sectors against the candidate before requesting ISP exit. Check the EDID after reconnect. A Windows session lock prevents concurrent use of this writer, and `apply` asks Windows to prevent idle sleep. The journal records progress and failure even if the monitor goes black.

An erase is required because some target bits must change from zero to one. The **30 changed bytes** therefore require erasing and rewriting **three 4 KiB sectors**. The order keeps the boot-related sector last but does not make the operation atomic.

## Risks and recovery

- An interruption such as a power cut, HDMI disconnect, GPU reset, or write failure can leave the monitor unable to start or respond to HDMI ISP. Keep the original backup. Board-level SPI recovery remains unverified on this monitor and may require hardware service.
- Damage attributed to an unofficial modification may be excluded from warranty coverage. The outcome depends on local law, the terms for the unit, and the cause of the damage. [Lenovo China monitor warranty](https://iknow.lenovo.com.cn/detail/431230) · [Lenovo China service terms](https://newsupport.lenovo.com.cn/policyDetails.html?docid=1282893416968)
- Sustaining higher brightness can increase power use, heat, and OLED wear. Lenovo's purpose for this particular timer and the long-term impact of bypassing it are unknown.

## Verification and limits

| Check | Result and scope |
| --- | --- |
| AEON runtime simulation | Original firmware sent 111 timed reductions in each of the two tested HDR presets. The patched images sent zero over 45:01. Normal HDR/SDR gain, same-preset reset, and selected OLED maintenance tests passed. |
| Boot simulation | The firmware's own inflater produced the full expected runtime from both images. A control with `DB 6B` replaced by `00 00` also passed after recomputing both covering CRCs. The patch retains those bytes. A second control decoded only the 4,096 bytes specified in its modified footer but still reached the application entry. Validation checks the full decoded output. |
| Flash writer and power-cut simulations | The simulated complete write matched the full 8 MiB candidate. Fault cases covered incompatible erase geometry, write protection, truncated transfers, neighbor erasure, and interrupted programming. Across all six sector orders, all 18 snapshots taken immediately after an erase failed at least one known CRC32. This measures the unsafe intermediate state, not the real-world probability of bricking. |
| One real monitor | Flash write and soft restart after ISP exit succeeded. A later ISP session verified all ten audited sectors twice. HDMI 240 Hz, 10-bit HDR, and DDC/CI worked afterward. A power-disconnected cold boot, physical luminance after the trigger, and long-term use remain unverified. |

## Source and offline checks

| File | Role |
| --- | --- |
| [`launch_mst9u6_repair.py`](../launch_mst9u6_repair.py) | File picker and confirmation flow used by the executable |
| [`mst9u6_hdr_repair.py`](../mst9u6_hdr_repair.py) | Offline patch builder, checksum validation, and read-only ADL transport |
| [`mst9u6_flash.py`](../mst9u6_flash.py) | Device audit, guarded write, readback, and journal |
| [`mst9u6_test_flash.py`](../mst9u6_test_flash.py) | Simulated SPI NOR update and fault tests |

### Image hashes

| Image | SHA-256 |
| --- | --- |
| Original 8 MiB backup | `aa4284d0e4117760b77be1b2447a08244858262a7c9475f52fe966c3dab3fafc` |
| Patched candidate | `1c18c9a00f2d1a3386bd41a1b46f1622ed48a5df7d299559647c4a819423df46` |

Run these offline checks from the repository with Python 3.12. For a read-only hardware check with the download, use `Lenovo-27UD10-HDR-Fix.exe --check <backup>`.

```powershell
$backup = 'C:\path\to\original-8m.bin'
python mst9u6_hdr_repair.py build $backup --candidate .\candidate.bin --audit .\build-report.json
python mst9u6_test_flash.py $backup
```

[Archived MST9U6 analysis](archive/MST9U6_firmware_static_analysis_20261202.md) · [Lenovo product information](https://support.lenovo.com/us/en/solutions/pd500819-lenovo-legion-pro-27ud-10-overview) · [MStar DDC ISP implementation](https://github.com/flashrom/flashrom/blob/main/programmers/mstarddc_spi.c) · [AMD ADL documentation](https://gpuopen-librariesandsdks.github.io/adl/group__I2CDDCEDIDAPI.html) · [Macronix serial Flash documentation](https://www.macronix.com/Lists/Datasheet/Attachments/8602/MX25L6436E%2C%203V%2C%2064Mb%2C%20v2.0.pdf)
