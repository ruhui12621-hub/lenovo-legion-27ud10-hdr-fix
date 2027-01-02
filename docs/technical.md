# Technical notes

[Task index](../README.md#documentation) · [V12 sector changes](#deployed-changes-in-spi-flash) · [HDR10 black-level study](hdr-black-level.md) · [Standalone Dual](#building-the-patch) · [Image hashes](#image-hashes) · [Risks](#risks-and-recovery)

**V12 is the current firmware and Windows selector version.** It installs Dual v1.0.1 or HDR Auto Fix V12. (V11 was a selector-only update shipping V10 firmware.) The addresses below refer to the [reference image](../research/reference/README.md) and its derived builds. [Release verification](reproduce.md) and [original dimming research](research-record.md) cover different generations.

## Supported hardware path

See [connection support](reproduce.md#firmware-and-gpu-compatibility), [ISP entry and read transactions](isp.md#entry-and-read-transactions) and [backup acquisition](backup.md#read-an-original-backup). The Flash checks depend on the launcher used.

## Firmware timing

The periodic display handler at `0x3814E7` consumes a one-second timer event. With stable HDR input and an eligible preset, its call at `0x38190F` reaches the dimming routine at `0x3851FE`. The first reduction occurs at **40:01**. The routine sends a lower gain to OLED panel I²C register `0x005E` each second, for **111 writes** through **41:51**. Its internal value falls from `255` to `144`. The panel value is `(gain * 1023 + 127) // 255`.

The [gain timeline](../README.md#gain-timeline) came from executing the firmware timer and display callbacks in an AEON simulator. It shows panel I²C gain commands under stable HDR in two presets. It does not measure light output or prescribe a gain for other brightness paths.

### Function chain and register

Use **AEON runtime addresses** for the code and RAM below. Results are from the 27UD-10 emulator fixtures.

| Behavior | Entry and decision | What to check |
| --- | --- | --- |
| Timed dimming | Tick `0x397165` sets the one-second flag `0x48AD6F`. Handler `0x3814E7` reaches `0x38190F`. | Factory calls `0x3851FE`. Both options resume at `0x381913`. [Timed writes to `0x005E`](../README.md#gain-timeline) fall from 111 to 0 in the 45:01 test. |
| Manual brightness | Setter `0x341E71` still reaches the shared panel writer `0x38142E`. | The [gain writer](research-record.md#firmware-map-and-patch) can still update `0x005E`. [VCP availability](research-record.md#commands-rejected-at-entry) is checked earlier. |
| HDR Auto brightness profile | Selector `0x380CF6` branches at `0x380D3F`. Both options take `0x380D2E`. | [Panel register `0x001E`](../research/verify_dual_audit.py) changes from profile 1 to 0 for Auto. TB400 keeps profile 1. |
| HDR10 Auto panel LUT | Start at `0x297497` with Auto selected (setting 0). Dispatcher `0x37EBB1` calls `0x37E825(win, 1)` at `0x37F0B9` for HDR10. | [Trace the RGB sources and writes](#hdr10-auto-trace). Option `2` matches the linear target at all 3,072 points in this test. |
| White point and RGB gain | `0x37BE5E` selects a static descriptor by picture mode. `0x3AB62C` prepares the [two matrix inputs](../README.md#hdr10-picture-modes-with-hdr-auto-fix) and gates `0x3A8B04` on `0x5787B9`. | Inspect panel (`r4`) and target (`r5`) at `0x3ABDBC`, Q10 matrix writes at `0x3AD1BE`, and the `0x5787B9 == 0` gate cleared at `0x37D3FE`. [Check color path](../research/verify_hdr10_color_path.py). |
| HDR10 tone mapping | [MaxLum and Hard Clip](hdr-auto-fix.md#hdr10-maxlum-and-hard-clip) follow the selected descriptor or calibration record. | Compare the reference at `0x26D280` with the curve target at `0x578706`. [Check both generators](../research/verify_hdr10_maxlum.py). |
| Preset Gamma reload | After panel setup, `0x37EA60` still calls `0x389D58`. Modes 1–3 call `0x38EDD1` at `0x37EB89`. | Track both `0x347B47` and `0x347B81`. [Read the LUT at detector return](../README.md#hdr10-picture-modes-with-hdr-auto-fix). |
| HDR10 black-level curve (`SC_BK1A`) | `0x37EA8D` calls `HDR_ApplyModeColorTable` (`0x38EE5E`). Factory/V10 enable `[18, 24, ..., 248]` via `0x3414EF → 0x29CBBD` and `0x3418C1(win, 1) → 0x29CAD1` for modes 0–3, bypassing only TB400 (mode 4) and Off (mode 5) at `0x38EE94`/`0x38EE98`. | V12 patches `0x38EE94` to `b.j 0x38eeea`, disabling `SC_BK1A` in all HDR10 modes while keeping SDR Dark Boost (`0x385FAC`) and non-HDR10/DV (`0x38EEBE`) unchanged. [Black-level study](hdr-black-level.md) · [Verify offline](../research/verify_hdr10_black_level.py). |

**Identify the input before tracing LUT writes.** Dolby Vision mode `0xC` can also write `0xC23840`. Start at `0x297497` to preserve the mode decision. The entry at `0x37EE40` is already on the Dolby Vision path.

The [full gain trace](research-record.md#firmware-map-and-patch) covers gain RAM `0x48418A`, wrapper `0x341E4A`, scaling at `0x3DD694`, indirect dispatch through RAM `0x55018C` and the I²C transfer at `0x3503AF` to panel address `0x30`.

## HDR10 Auto Fix

### HDR10 Auto trace

The [HDR10 Auto replay](../research/verify_hdr10_presets.py) starts at `0x297497` with synthetic HDR10 metadata, Auto selected, a valid panel record, cfg3, window 0, write mask 1 and inversion off.

| Stage | Checkpoints in execution order |
| --- | --- |
| Select | `0x29532C` requests the record via `0x293211`. On success, `0x2956CE` calls `0x29D4BC`, which returns 1. Both success and failure reach the static path at `0x2953DB`. |
| Load | `0x2952B4` reads R `0x20B5F0`, G `0x20B730` and B `0x20B870`. `0x3A88A6` receives the 960 bytes. |
| Write | `0x3A959C` selects `0x29D2B3`. `0x29CE18` builds the values. Capture the `0x3FFF` masked writes at `0x347B47` to `0xC23840 + channel × 0x800 + 2 × x`. |

The target is **`16 × x`** for each channel at every input code from 0 to 1023. The HDR Auto Fix builder copies 320 bytes from factory address `0x203177` into each RGB slot and sets the panel white-point descriptor to D65. At runtime the loader reads the three slots, producing `8192 / 8192 / 8192` at input 512 with **0 of 3,072** values outside target.

## Repair design

### V12 selectable updater

The current [V12 selector](../src/v12/README.md) supersedes V11 and bundles Dual v1.0.1 and HDR Auto Fix V12. See [the live check and confirmation sequence](isp.md#what-v12-verifies) for V12. The [generated plans](../src/v12/flash_select.py) specify exact sector order for each of the 13 recognized sources and both targets across 29 audit sectors. For example, upgrading V10 → V12 rewrites 3 sectors (`0x010000 → 0x14C000 → 0x1D0000`), and switching Dual ↔ V12 rewrites 6 sectors in either direction. [Source coverage](v12-handoff.md#兼容范围与扇区数)

### Deployed changes in SPI Flash

When updating from factory firmware to **option `2` (HDR Auto Fix V12)**, V12 rewrites seven 4 KiB sectors (1,085 bytes total). These are **Flash offsets** for the reference image.

| Sector | Contents |
| --- | --- |
| `0x010000` | Main image CRC32 at `0x010014` |
| `0x04B000` | Three 320-byte static tables at `0x04B670–0x04BA2F` inclusive |
| `0x09D000` | D65 coordinates at `0x09D1D6` (AEON `0x25D156` and `0x25D15A` in descriptor `0x25D138`) |
| `0x0D1000` | Compressed code for the panel calibration decision |
| `0x145000` | Compressed code for the two original Dual fixes |
| `0x14C000` | Compressed code (`0x14C18E–0x14C1BA`, 45 B equal-length DEFLATE rewrite) disabling `SC_BK1A` in all HDR10 modes |
| `0x1D0000` | Package CRC32 at `0x1D0C40` |

### Changes in the decompressed AEON code

| Runtime address | Factory | HDR Auto Fix V12 (option `2`) |
| --- | --- | --- |
| `0x38190F` | `E4 00 71 DE` calls the dimming routine | `80 01 80 01` resumes at `0x381913` |
| `0x380D3F` | `20 C1 00` selects profile 1 for Auto | `20 C3 BC` selects profile 0 via `0x380D2E` |
| `0x2956CE` | `E4 1E 8D 14` calls `0x389D58` | `E4 00 FB DC` calls `0x29D4BC` to select the static path |
| `0x38EE94` | `D0 E5 02 B2` (`b.beqi r7, 0x5, 0x38eeea`) enables `SC_BK1A` `[18, 24, ...]` in modes 0–3 | `E4 00 00 AD` (`b.j 0x38eeea`) disables `SC_BK1A` across all HDR10 modes |

## Standalone Dual v1.0.1

### Building the patch

This section describes the **standalone Dual v1.0.1 updater**. Its sector order and 27-sector audit apply only to that launcher.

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

The [ISP reference](isp.md) follows the calls from the launcher through the transport, including the [ADL byte sequence](isp.md#entry-and-read-transactions), [write guards](isp.md#what-v12-verifies) and [when the writer withholds reset](isp.md#exit-and-journal). The audit sizes above are specific to their launchers.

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

For the V12 selector, see the [source map](../src/v12/README.md) and [offline checks](reproduce.md). The files below implement the original standalone Dual updater.

| File | Role |
| --- | --- |
| [Launcher](../src/launch_mst9u6_dimming_auto.py) | Read-only audit and explicit confirmation |
| [Builder and fingerprints](../src/mst9u6_hdr_dimming_auto.py) | Builds the exact dual-patch image from supported versions |
| [Migration bytes](../src/mst9u6_hdr_dimming_auto_restore.py) | Restores factory behavior from the previous HDR Auto Bright version |
| [Guarded Flash writer](../src/mst9u6_flash.py) | Device audit, erase, readback, and journal |
| [Offline verifier](../research/verify_dimming_auto.py) | Tests the decoded code, panel profile, and the Flash model |

### Image hashes

| Image | Full reference SHA-256 | Prefix SHA-256 (1,908,736 bytes) |
| --- | --- | --- |
| Factory firmware | `aa4284d0e4117760b77be1b2447a08244858262a7c9475f52fe966c3dab3fafc` | `0a02409349783d462e7c4322992d3d214d182a975d85e4c7edf702a3716568e1` |
| Dimming-only repair | `1c18c9a00f2d1a3386bd41a1b46f1622ed48a5df7d299559647c4a819423df46` | `bcc54ee1062883af4eae55e8f94f87eb624b0625cf3437dc4b3277ca6f17d06f` |
| Previous HDR Auto Bright | `debc620ce15324b79494703fd4486c475f20bfe5d728bce40efa3282cef5a231` | `d16ab65d2bd81af762f89411f2048392ecf91cae0e362ff84292c7c44e7eda2b` |
| Dual v1.0.1 | `3ddc94372232237d466ed7c3fd57b6e36434af39ef1a95662ee50ccc8cd15ae6` | `7aafea577c2f75589505fd8634d5ea29b07bfbc1133aed98161d1614401a1438` |
| HDR Auto Fix V10 | `3070ade705f88d7451c37a04b7c0d4426cbd122a654c0cb4d0f27bb366af7f92` | `fbea4e15f33fd2fd77901e17ce51c2e82825fc0d5b4af10882c8749ce4de5c1b` |
| HDR Auto Fix V12 | `26ba75c2266f36564858f75c886432a99275a08f48a992e030dae992d6b39c77` | `8e5ac230faed1238fcb612d3de6788ccd77dc1ee4f08963e09414e1049860841` |

The full reference hash includes bytes outside the verified write range. The full check and pre-write audit match the first 1,908,736 bytes. The remaining bytes are preserved. The selector's [complete source list](../src/v12/flash_select.py) also covers intermediate releases. Run the standalone Dual verifier from the repository root with Python 3.12.

```powershell
py -3.12 research/verify_dimming_auto.py
```

Add `--native` to execute the firmware's own inflater. Supply `--previous PATH` to test migration with an exact 8 MiB image of the previous HDR Auto Bright version.

[Archived MST9U6 analysis](archive/MST9U6_firmware_static_analysis_20261202.md) · [Lenovo product information](https://support.lenovo.com/us/en/solutions/pd500819-lenovo-legion-pro-27ud-10-overview) · [MStar DDC ISP implementation](https://github.com/flashrom/flashrom/blob/main/programmers/mstarddc_spi.c) · [AMD ADL documentation](https://gpuopen-librariesandsdks.github.io/adl/group__I2CDDCEDIDAPI.html) · [Macronix serial Flash documentation](https://www.macronix.com/Lists/Datasheet/Attachments/8602/MX25L6436E%2C%203V%2C%2064Mb%2C%20v2.0.pdf)
