# Technical notes

[Back to the download and quick start](../README.md)

For the investigation history, matched hardware audit results, and runnable AEON checks, see the [research handoff](research-record.md).

## Supported hardware path

The Windows executable uses AMD ADL over direct HDMI to reach the MStar ISP bridge. It uses fixed ADL indices `adapter=0` and `display=4`, as tested on one unit. The monitor EDID, Flash parameters, and the [verified Flash range](#image-hashes) must also match. The [optional backup guide](backup.md) documents source-image acquisition.

## Firmware timing

The periodic display handler at `0x3814E7` consumes a one-second timer event. With stable HDR input and an eligible preset, its call at `0x38190F` reaches the dimming routine at `0x3851FE`. The first reduction occurs at **40:01**. The routine sends a lower gain to OLED panel I²C register `0x005E` each second, for **111 writes** through **41:51**. Its internal value falls from `255` to `144`. The panel value is `(gain * 1023 + 127) // 255`.

The [gain timeline](../README.md#gain-timeline) came from executing the firmware timer and display callbacks in an AEON simulator. It shows panel I²C gain commands under stable HDR in two presets. It does not measure light output or prescribe a gain for other brightness paths.

## Repair design

### V10 selectable updater

The V10 selector double-reads 26 audit sectors. Before a write it verifies the full 1,908,736-byte prefix. The live tail is preserved. It writes the ordered differences between the matched source and selected target, verifies the immediate neighbors around each erase, reads each page and written sector back, then verifies all 26 audit sectors. For factory → V10 the order is `0x10000, 0x4B000, 0x9D000, 0xD1000, 0x145000, 0x1D0000`. See the [generated plans](../src/v10/flash_select.py).

On main, the launcher binds confirmation to the checked EDID hash, source and target prefix hashes and sector order. A mismatch requires a fresh check. The quick check samples sectors. Use `--check-full` for read-only prefix verification. If a page journal write fails after erase, the writer attempts to finish and verify the current sector and stops before another erase. Hardware errors still stop immediately. If the device may be partially written, keep power and HDMI connected, preserve the journal and seek hardware assistance. Do not assume a retry can recover a mixed image.

### Building the patch

The following byte ranges and 27-sector procedure describe the **standalone Dual v1.0.1 updater**.

The factory image builder checks the original SHA-256 and CRC32 values. At `0x38190F` it replaces the call to the timed dimming routine with two NOPs. At `0x380D3F` it redirects HDR Auto to the existing profile `0` branch. Both local DEFLATE rewrites preserve the stream length. The builder compares the complete decoded runtime with the expected result and recomputes the main image and package CRCs.

### Dual v1.0.1 Flash bytes

| SPI Flash offsets | Factory → Dual v1.0.1 bytes | Meaning |
| --- | --- | --- |
| `0x1452A0–0x1452AA` | `C0 57 D0 D2 65 F4 7D 0F D2 66 82` → `8C 2E 68 E9 12 08 3D 48 9F FA 8A` | Equal-length DEFLATE rewrite for the HDR Auto branch |
| `0x145983–0x145998` | `2D 47 3C 7F 31 38 B2 E3 88 B1 54 B4 F6 E6 62 4D 57 96 8A CF 1F E6` → `AD 9E D4 93 C1 CD CD 71 C4 58 2A 5A 7B 73 B1 A6 2B 4B 05 5E 2E E4` | Equal-length DEFLATE rewrite for the dimming call |
| `0x010014–0x010017` | `C9 3B DC E6` → `DB B9 5A E7` | Main image CRC32, little-endian, over `[0x040080, 0x1A0C22)` |
| `0x1D0C40–0x1D0C43` | `81 67 08 74` → `EE AF 31 06` | Package CRC32, big-endian, over `[0x000000, 0x1D0C40)` |

The factory and dual-patch images differ by **41 stored bytes** across three 4 KiB sectors. The compressed stream keeps its original length and position.

Both CRCs use polynomial `0x04C11DB7`, MSB-first, with zero initial state and zero final XOR. Migration from the previous HDR Auto Bright version restores the factory code and tables through verified replacement windows. All supported paths produce the same checked firmware range.

### Writing and verifying Flash

1. **Identify the hardware.** Match EDID and verify JEDEC ID `C2 20 17`, SFDP geometry, and Flash status. The Flash must support 8 MiB, three-byte addressing, and 4 KiB erases.
2. **Audit the source.** Read 27 sectors twice and match their combined SHA-256 against the supported fingerprints. Verify that the AMD ADL path carries a 128-byte SPI payload. After `APPLY`, repeat the audit and compare the entire live `0x000000–0x1D1FFF` range (1,908,736 bytes) by SHA-256 before any erase. The candidate must match the expected hash.
3. **Rewrite the selected sectors.** The factory and dimming-only paths rewrite `0x145000`, `0x1D0000`, then `0x010000`. Migration from HDR Auto Bright also rewrites the sectors needed to restore the factory filters and TB400 behavior. Verify neighbors before and after each erase, then verify every programmed page and complete sector.
4. **Verify and exit.** Read back all 27 audit sectors and require the same EDID after ISP exit. A Windows session lock prevents concurrent writers. If a write may be incomplete, the writer withholds ISP reset and records the failure in the journal.

The update uses 128-byte programming chunks. A write interrupted before the covering CRCs and code are fully programmed can leave the firmware unbootable.

### AMD ADL read and write commands

Read and program operations use `ADL2_Display_DDCBlockAccess_Get` in an open ISP session. The tested route uses adapter `0`, display `4`, and option `0x10` when receiving bytes or `0x00` for send-only calls. The frames start with `0x92`, the address byte for the MStar ISP bridge at 7-bit address `0x49`.

```python
self.transfer = self.dll.ADL2_Display_DDCBlockAccess_Get
result = self.transfer(
    self.context, 0, 4, 0x10 if size else 0, 0,
    len(sent), tx, ct.byref(length), rx,
)
```

**Read a 256-byte Flash page.** SPI command `0x03` takes a three-byte address. The bridge accepts the command with `0x10`, returns the data with `0x11`, and ends the transaction with `0x12`.

```python
try:
    self._xfer(b'\x92\x10\x03' + address.to_bytes(3, 'big'))
    page = self._xfer(b'\x92\x11', 256)
finally:
    self._xfer(b'\x92\x12')
```

**Program one 128-byte chunk.** After `APPLY` and the pre-write audit, the writer sends Write Enable (`0x06`) and checks the latch, sends SPI command `0x02`, and polls Flash status. The guarded `_write_spi` sends `b'\x92\x10' + command` and ends with `b'\x92\x12'`.

```python
self._enable_write()
self._write_spi(b'\x02' + address.to_bytes(3, 'big') + data)
self._finish_mutation(0.5)
```

[ADL adapter](../src/isp_adl.py) · [MStar protocol](../src/mstar_isp.py) · [Display and Flash checks](../src/mst9u6_hdr_repair.py) · [Guarded writer with erase and readback checks](../src/mst9u6_flash.py)

## Risks and recovery

- An interruption such as a power cut, HDMI disconnect, GPU reset, or write failure can leave the monitor unable to start or respond to HDMI ISP. The repair app creates no backup and has no recovery function. Even with a separately saved original image, board-level SPI recovery remains unverified on this monitor and may require hardware service.
- Damage attributed to an unofficial modification may be excluded from warranty coverage. The outcome depends on local law, the terms for the unit, and the cause of the damage. [Lenovo China monitor warranty](https://iknow.lenovo.com.cn/detail/431230) · [Lenovo China service terms](https://newsupport.lenovo.com.cn/policyDetails.html?docid=1282893416968)
- Sustaining higher brightness can increase power use, heat, and OLED wear. Lenovo's purpose for this particular timer and the long-term impact of bypassing it are unknown.

## V10 measurement record

V10 optical results are pending. Record the firmware hash, mode, input, refresh rate, HDR metadata, test window size, average picture level, meter, warm-up and ambient conditions for each run. Use identical conditions before and after the update. Keep image content and link stable. Disable HDRReset. Avoid ISP queries during the test because they restart the scaler.

| Measurement | Record for each firmware |
| --- | --- |
| Sustained brightness | Luminance in cd/m² at 0, 30, 35, 39, 40, 41, 42 and 45 minutes in Photo and TB400 |
| White point | Measured xy and luminance in HDR Auto, with the signal level recorded |
| EOTF | Signal levels and measured cd/m² across the same HDR10 grayscale ramp |

Keep raw measurements separate from simulated gain codes and DDC status. See [research controls](research-record.md#evidence-map).

## Preset Gamma and saturation

These values describe the factory firmware in the AEON simulation. The panel gain row shows the initial value before timed dimming. V10 preserves the four sets of fixed preset Gamma tables. The initial panel LUT and fixed presets use separate source tables but write to the same destination. In the [HDR10 replay](v10-handoff.md#hdr10-mode-evidence), Photo, Movie and Game overwrite the initial LUT with their fixed tables. With a valid panel record, V10 changes the initial LUT selection for Auto and TB400. Saturation is shown on the firmware's 0–100 scale, with **50** as neutral. The six axes are listed in firmware call order. [Reference firmware](../research/reference/README.md)

The four preset columns show ordinary HDR. The last column shows Dolby Vision when active.

| Parameter | HDR Photo | HDR Movie | HDR Game | TB400 | Dolby Vision |
| --- | --- | --- | --- | --- | --- |
| Saturation 1 | 78 | 83 | 95 | 50 | 50 |
| Saturation 2 | 40 | 65 | 50 | 50 | 50 |
| Saturation 3 | 45 | 60 | 62 | 50 | 50 |
| Saturation 4 | 55 | 78 | 60 | 50 | 50 |
| Saturation 5 | 68 | 60 | 60 | 50 | 50 |
| Saturation 6 | 78 | 83 | 99 | 50 | 50 |
| RGB Gamma LUT addresses (channel order unknown) | `0x267410` / `0x267C10` / `0x268410` | `0x268C10` / `0x269410` / `0x269C10` | `0x26A410` / `0x26AC10` / `0x26B410` | `0x261410` / `0x261C10` / `0x262410` | Shared calibration |
| Gamma at input code 256 | 4840 / 4840 / 4840 | 4420 / 4132 / 4132 | 3564 / 3564 / 3564 | 4056 / 4118 / 4169 | Read from calibration |
| Gamma at input code 512 | 9188 / 9188 / 9188 | 8624 / 8240 / 8240 | 7480 / 7480 / 7480 | 7778 / 7943 / 8012 | Read from calibration |
| Gamma at input code 768 | 13032 / 13032 / 13032 | 12611 / 12324 / 12324 | 11756 / 11756 / 11756 | 11654 / 11880 / 11974 | Read from calibration |
| Panel luminance profile `0x001E` | 0 | 0 | 0 | 1 | `0` for Photo, Movie, and Game. `1` for TB400 |
| Panel gain `0x005E` | 1023 | 1023 | 1023 | 1023 | 1023 |

The TB400 column lists saved-setting defaults, including the three 1,024-entry Gamma tables in slot `2`. The HDR10 detector replay did not load that slot. Its values describe the stored tables, not the LUT at detector return.

In the tested Dolby Vision path, `0x37D200` → `0x293655` → `0x34186D` → `0x29D2B3` replaces the active Gamma RAM at `0xC23840` with the curves read from shared calibration. The loader uses a firmware fallback if the calibration fails validation. In visual checks, profile `0` looked brighter than profile `1` with Dolby Vision active.

## Verification and limits

The following checks cover the standalone Dual release and its predecessors. See the [V10 results](v10-handoff.md#交付与验证) and [HDR10 Auto replay](v10-handoff.md#hdr10-auto-replay) for the selector targets.

| Check | Result and scope |
| --- | --- |
| AEON runtime | Only HDR Auto changed from profile `1` to `0` in the tested states. Factory TB400 profile and color presets returned. Native settings save and restore passed. The original firmware's drop at 40:01 was reproduced, and the patched image held gain over the sampled HDR test. |
| Native boot | The firmware inflater produced all 2,054,576 expected runtime bytes and reached application startup. |
| Simulated Flash | All supported inputs produced the same 8 MiB target on the matched reference images. Unsupported sources and changes outside the initial audit were rejected. Fault tests covered neighboring-sector damage, short writes, and interrupted programming. |
| Physical monitor | The earlier dimming-only and neutral-saturation releases were installed on a physical unit. Those installations are recorded in the [research handoff](research-record.md) and [archive](../archive/legacy-patches/README.md). |

## Source and offline checks

For V10, start with the [selector source and tests](../src/v10/README.md) and [offline audit](../README.md#decompress-and-rebuild-offline). The files below implement the original standalone Dual updater.

| File | Role |
| --- | --- |
| [Launcher](../src/launch_mst9u6_dimming_auto.py) | Read-only audit and explicit confirmation |
| [Builder and fingerprints](../src/mst9u6_hdr_dimming_auto.py) | Builds the exact dual-patch image from supported versions |
| [Migration bytes](../src/mst9u6_hdr_dimming_auto_restore.py) | Restores factory behavior from the previous HDR Auto Bright version |
| [Guarded Flash writer](../src/mst9u6_flash.py) | Device audit, erase, readback, and journal |
| [Offline verifier](../research/verify_dimming_auto.py) | Tests the decoded code, panel profile, and the Flash model |

### Image hashes

| Image | Full reference SHA-256 | First 1.82 MiB SHA-256 |
| --- | --- | --- |
| Factory firmware | `aa4284d0e4117760b77be1b2447a08244858262a7c9475f52fe966c3dab3fafc` | `0a02409349783d462e7c4322992d3d214d182a975d85e4c7edf702a3716568e1` |
| Dimming-only repair | `1c18c9a00f2d1a3386bd41a1b46f1622ed48a5df7d299559647c4a819423df46` | `bcc54ee1062883af4eae55e8f94f87eb624b0625cf3437dc4b3277ca6f17d06f` |
| Previous HDR Auto Bright | `debc620ce15324b79494703fd4486c475f20bfe5d728bce40efa3282cef5a231` | `d16ab65d2bd81af762f89411f2048392ecf91cae0e362ff84292c7c44e7eda2b` |
| Dual v1.0.1 | `3ddc94372232237d466ed7c3fd57b6e36434af39ef1a95662ee50ccc8cd15ae6` | `7aafea577c2f75589505fd8634d5ea29b07bfbc1133aed98161d1614401a1438` |
| HDR Auto Fix V10 | `3070ade705f88d7451c37a04b7c0d4426cbd122a654c0cb4d0f27bb366af7f92` | `fbea4e15f33fd2fd77901e17ce51c2e82825fc0d5b4af10882c8749ce4de5c1b` |

The full reference hash includes bytes outside the verified write range. The live updater matches the first 1.82 MiB and leaves the remaining Flash bytes alone. Run the standalone Dual verifier from the repository root with Python 3.12.

```powershell
py -3.12 research/verify_dimming_auto.py
```

Add `--native` to execute the firmware's own inflater. Supply `--previous PATH` to test migration with an exact 8 MiB image of the previous HDR Auto Bright version.

[Archived MST9U6 analysis](archive/MST9U6_firmware_static_analysis_20261202.md) · [Lenovo product information](https://support.lenovo.com/us/en/solutions/pd500819-lenovo-legion-pro-27ud-10-overview) · [MStar DDC ISP implementation](https://github.com/flashrom/flashrom/blob/main/programmers/mstarddc_spi.c) · [AMD ADL documentation](https://gpuopen-librariesandsdks.github.io/adl/group__I2CDDCEDIDAPI.html) · [Macronix serial Flash documentation](https://www.macronix.com/Lists/Datasheet/Attachments/8602/MX25L6436E%2C%203V%2C%2064Mb%2C%20v2.0.pdf)
