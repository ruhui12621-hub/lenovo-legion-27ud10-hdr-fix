# MST9U6 comparison across Lenovo and MSI OLED monitors

MSI MAG 273QP QD-OLED X24 firmware FW.033 and FW.120 contain the same three **static panel LUTs** as the Lenovo Legion Pro 27UD-10 V10 patch. In both MSI builds, all 3,072 values in simulated LUT RAM match V10 after the static load and apply routines run. Lenovo factory firmware contains the same linear reference table but uses different RGB tables on this path.

**Scope.** This experiment calls two functions directly. It leaves open which MSI picture modes select the static path and what later processing does to the result. For Lenovo mode selection and subsequent preset writes, see the [HDR10 detector tests](../research/verify_hdr10_presets.py) and [HDR Auto analysis](hdr-auto-fix.md).

## Samples and layout

The [earlier investigation](archive/MST9U6_firmware_static_analysis_20261202.md) cited [SergeyZh's MSI scaler survey](https://github.com/SergeyZh/mpg-341cqpx-qd-oled-re/blob/main/docs/msi-oled-scaler-research.md). We checked both binaries from the [MSI support page](https://www.msi.com/Monitor/MAG-273QP-QD-OLED-X24/support#firmware) against the [Lenovo reference](../research/reference/README.md) and a [reconstructed V10](../src/v10/build_v10.py). The [verification script](../research/verify_mst9u6_lut.py) pins the SHA-256 of all four inputs.

| File or field | Lenovo factory / V10 | MSI FW.033 | MSI FW.120 |
| --- | --- | --- | --- |
| Input bytes | 8,388,608 each | 2,057,252 | 2,057,236 |
| Build fields at `0xFF00` | MST9U6 BGA D42666e 96 | MST9U6 BGA D42666e 32 | MST9U6 BGA D32133e 32 |
| Raw DEFLATE start | `0xCEAF8` | `0x119AC8` | `0x119AC8` |
| Main image end, exclusive | `0x1A0C22` | `0x1E640B` | `0x1E63FB` |
| Package CRC32 offset | `0x1D0C40` | `0x1F6420` | `0x1F6410` |
| Decoded runtime bytes | 2,638,888 | 2,925,576 | 2,925,576 |

These are file offsets. All four images have the header at `0x10000`, main image at `0x40080`, compression marker `BE AD DE` at `0x411C7` and runtime base `0x200000`. Patchkit verified both the main CRC32 at `0x10014` and the package CRC32 at the offset read from `0x10020`. The decoded runtime includes the uncompressed prefix.

The shared format, AEON R2 code and register accesses support a common MST9U6 platform. The remaining build fields have no confirmed hardware interpretation here. MSI supplied update files. Their sizes alone cannot establish SPI capacity, update coverage, recovery behavior or compatibility with the Lenovo writer. No monitor was flashed in this comparison.

## Static panel LUT path

All addresses below are runtime addresses. Each RGB source holds 320 bytes per channel. In both MSI builds the three consecutive tables and the single table at `0x203177` each match the Lenovo factory reference at `0x203177` byte for byte.

| Function or data | Lenovo factory / V10 | MSI FW.033 | MSI FW.120 |
| --- | --- | --- | --- |
| RGB sources | `0x20B5F0 / 0x20B730 / 0x20B870` | `0x20B9D0 / 0x20BB10 / 0x20BC50` | Same as FW.033 |
| Load static RGB | `0x2952B4` | `0x2DF2F2` | `0x2DF2F2` |
| Set panel LUT | `0x3A88A6` | `0x3F2608` | `0x3F2672` |
| Apply panel LUT | `0x3A959C` | `0x3F32FE` | `0x3F3368` |
| Decode control points | `0x297788` | `0x2E0901` | `0x2E0901` |
| Window 0 write mask | `0x564C76` | `0x5B3FBE` | `0x5B3FBE` |
| Simulated status read | `0x347C74` | `0x38B1F8` | `0x38B228` |

On both MSI builds, `0x2DFB60` calls the static loader. Its call at `0x2DF35C` passes the assembled RGB buffer in `r4` to the setter. **A second call at `0x2DFED9` passes a stack buffer at `r1 + 0x7E`.** Trace its producer and the branch in `0x2DF36A` before drawing conclusions about MSI HDR Auto. Check the instructions at both call sites since pseudo-C can omit the register argument.

The fixture supplies window 0, write mask 1, zero-initialized extra memory and a simulated status pulse. It maps the high address alias and runs the firmware copy, decode, interpolation and writes. It checks the 960-byte setter input, each decoder input and coverage of all 6,144 bytes at `0xC23840–0xC2503F`. The table shows final 16-bit RGB values.

| Static path | x = 512 | x = 1023 | All three channels equal 16 × x for x = 0…1023 |
| --- | --- | --- | --- |
| Lenovo factory | 7436 / 7524 / 7756 | 15727 / 15963 / 16304 | No |
| Lenovo V10 | 8192 / 8192 / 8192 | 16368 / 16368 / 16368 | Yes |
| MSI FW.033 and FW.120 | 8192 / 8192 / 8192 | 16368 / 16368 / 16368 | Yes |
| MSI red-only control, both builds | 7436 / 8192 / 8192 | 15727 / 16368 / 16368 | No |

Replacing only the MSI red source in emulator memory with the Lenovo factory red table changed 1,023 red entries in each build. All 1,024 red values then matched Lenovo factory. Green and blue retained all 2,048 original values. This isolates the static source. Matching panel LUTs alone cannot establish equal EOTF, white point, brightness or physical panel output.

## Reproduce offline

Use Python 3.12 with assertions enabled from the repository root. Download the [official FW.033 and FW.120 ZIP](https://download.msi.com/archive/frm_exe/monitor/MAG_273QP_QD-OLED-X24-Firmware_v033_v120.zip) and pass its path to the script. It rebuilds V10 in memory and reads the two BIN members directly from the ZIP.

```powershell
$zip = "$HOME/Downloads/MAG_273QP_QD-OLED-X24-Firmware_v033_v120.zip"
python research/verify_mst9u6_lut.py $zip
```

The output `work/mst9u6/mst9u6_lut.csv` contains all 1,024 input codes, four RGB results and both red-only controls. To also export MSI pseudo-C, configure the [decompiler runtime](../tools/aeon-decompiler/README.md) and add `--decompile` to the command.

With [tool revision f7e5ad5](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/commit/f7e5ad5376cfa97d80629be4ac956d0fddef2074), strict export succeeded for 5,774 of 5,774 discovered entries in each MSI runtime, without a symbol file or Lenovo extra RAM ranges. The Lenovo reference exported 5,981 of 5,981 entries without symbols. These counts measure export completion. Function discovery and inferred signatures remain heuristic. Inspect `033/xrefs.json` and `120/xrefs.json` under the output directory for the setter's `call_sites`.

## OLED menu leads

Both MSI runtimes contain the following ASCII strings. The addresses point to text. Menu availability, callbacks, protection behavior and equivalent Lenovo features remain unverified.

| String | FW.033 | FW.120 |
| --- | --- | --- |
| `MENU_OLED_PIXEL_SHIFT` | `0x4C3854` | `0x4C38C4` |
| `MENU_OLED_STATIC_SCREEN_DETECTION` | `0x4C3883` | `0x4C38F3` |
| `MENU_OLED_MULTI_LOGO_DETECTION` | `0x4C38A5` | `0x4C3915` |
| `MENU_OLED_TASKBAR_DETECTION` | `0x4C38C4` | `0x4C3934` |
| `MENU_OLED_BOUNDARY_DETECTION` | `0x4C38E0` | `0x4C3950` |
| `MENU_OLED_SCD_STARTING_IN` | `0x4C3A5B` | `0x4C3ACB` |
| `MENU_OLED_SCD_TIME_REQUIRED` | `0x4C3A75` | `0x4C3AE5` |
| `MENU_OLED_SCD_REDUCING_LEVEL` | `0x4C3A91` | `0x4C3B01` |
| `MENU_OLED_MLD_REDUCING_LEVEL` | `0x4C3AAE` | `0x4C3B1E` |
| `MENU_OLED_TD_REDUCING_LEVEL` | `0x4C3ACB` | `0x4C3B3B` |
| `MENU_OLED_BD_REDUCING_LEVEL` | `0x4C3AE7` | `0x4C3B57` |
