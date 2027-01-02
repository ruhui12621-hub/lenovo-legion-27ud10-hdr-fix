# HDR Auto fix: research record

[Back to the repair README](../README.md) · [Archived scripts](../archive/hdr-auto/README.md) · [V7 selectable release](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/hdrauto-v7) · [V6 release](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/hdrauto-v6)

**V6 does not apply its highlight curve in ordinary HDR10 Auto.** The change intended to reduce the yellow cast also sends Auto to the original static RGB tables. The highlight curve is present in the shared fallback loader, including the tested Dolby Vision paths. [Compare the two paths in the emulator](#v6-hdr10-auto-comparison).

Addresses below are AEON runtime addresses in the image loaded at `0x200000` unless marked as Flash offsets.

## Changes in the released firmware

The released image, `firmware-v6.bin` (SHA-256 `d6c0c57b2e11cbbbf89a8a8e104c59294b1c8cf4b995860d221d7c5de45d96e0`), contains four groups of changes to the factory firmware.

| Change | Location | Factory behaviour | Released behaviour |
| --- | --- | --- | --- |
| Timed dimming and HDR Auto panel profile | `0x38190F`, `0x380D3F` | See [dual-v1.0.1](technical.md#repair-design) | Unchanged from dual-v1.0.1 |
| Highlight gamma curve | Seven fallback tables starting at Flash offsets `0x431F7` through `0x43984`, branch at `0x2935B9` | The shared reader uses a valid calibration record if available | Calls to `0x293576` select the new fallback curve. HDR10 Auto bypasses this reader. |
| HDR Auto white point in the colour-space table | `0x25D156`, `0x25D15A` (Flash `0x9D1D6`, `0x9D1DA`) | x, y = 0.3150, 0.3350 | x, y = 0.3265, 0.3310, the HDR Game value |
| HDR Auto panel initialization | Call at `0x2956CE` | Calls the picture-mode test at `0x389D58` | Calls `0x29D4BC`, which returns 1. Auto uses the same static panel initialization as Game. Only Game reloads its preset in this comparison. |

Compared with dual-v1.0.1, six 4 KiB sectors differ: `0x10000`, `0x43000`, `0x9D000`, `0xD0000`, `0xD1000`, and `0x1D0000`. From the factory firmware, `0x145000` is added for the dual patch, which gives seven sectors.

V6 restores the factory instructions at `0x3ABB60` and `0x293174`. The [V5/V6 comparison](../archive/hdr-auto/verify_v3_revert.out.txt) found no change in the outputs captured during panel initialization for picture modes 0–3.

## V6 HDR10 Auto comparison

Run `python research/verify_v6_gamma.py` from the repository root with Python 3.12. The [offline test](../research/verify_v6_gamma.py) verifies the V6 image hash and restores the seven factory fallback tables in a copy, recalculating both CRCs. The white point, branch instructions, brightness changes and static panel tables stay identical between the two images.

The HDR10 test starts at `0x297497` with synthetic metadata, Auto selected (setting 0), cfg3, window 0 and mask 1. The dispatcher calls `0x37E825(win, 1)`. Whether the panel record is available or missing, `0x2952B4` loads the original tables at `0x20B5F0 / 0x20B730 / 0x20B870`. The test compares every write to `0xC23840` and the LUT in RAM when the detector returns.

| Test | Entries changed after restoring the seven tables |
| --- | ---: |
| HDR10 Auto, valid panel record | 0 / 3,072 |
| HDR10 Auto, panel record unavailable | 0 / 3,072 |
| Dolby Vision mode `0xC` loader, cfg3, valid calibration, primary destination | 3,068 / 3,072 |

| LUT input | HDR10 Auto RGB in both images | V6 mode `0xC` output per channel |
| ---: | ---: | ---: |
| 768 | 11785 / 11953 / 12284 | 12288 |
| 896 | 13790 / 13995 / 14351 | 14856 |
| 960 | 14771 / 14983 / 15364 | 15940 |
| 1023 | 15727 / 15963 / 16304 | 16380 |

Replacing only the static red slot at `0x20B5F0` with the shoulder in emulator RAM makes all 1,024 red entries follow that curve. Green and blue stay unchanged. With the original static slots, V6, V7 and V8 agree at all 3,072 HDR10 Auto entries. The white-point settings can still differ. [V9 and V10 change those static slots](v8-handoff.md#区分模式和写表路径).

## Root cause of the HDR Auto yellow cast

During panel initialization at `0x29532C`, `0x2953CF` first calls `0x293211` to read the per-unit gamut and luminance record from EEPROM (`0x1273 + 0x1B1E + 0x3CA = 0x315B`). Failure leads directly to `0x2953DB`. On success, factory code calls `0x389D58` at `0x2956CE` and branches at `0x2956D2`. V5 through V10 redirect that single call to `0x29D4BC`, which always returns 1, sending HDR Auto and TB400 into the static path at `0x2953DB`.

- **Picture modes 1 to 3** (HDR Photo, Movie and Game) take the static path at `0x2953DB`. They read gamut descriptor `0x25D15E` (`W = 0.3265, 0.3310`), load the three static panel 1D LUTs at `0x20B5F0 / 0x20B730 / 0x20B870` via `0x2952B4`, and never call `0x2931E4` / `0x3A8851`. Later in `0x37E825`, `0x37EB89` calls `0x38EDD1` to overwrite `0xC23840` with each mode's fixed preset LUT (for Game, `0x26A410 / 0x26AC10 / 0x26B410`, where `R = G = B = 7480` at x = 512).
- **Picture modes 0 and 4** (HDR Auto and TB400) fall outside `1..3`, so factory code returns 0 at `0x2956CE` and takes the calibration path (`0x2956D6` → `0x295D85`). When all 10 fields from `0x293211` are in range, this branch **bypasses `0x37BE5E` and `0x25D138` completely**, passing the per-unit record's own `(MinLum, MaxLum, Rx, Ry, Gx, Gy, Bx, By, Wx, Wy)` to `0x3A98D4` → `0x26D290`. It then loads the per-unit EEPROM 1D LUT via `0x2935E3` → `0x293576` → `0x3A88A6` (or the fallback table in V4) and populates RAM RGB-gain state via `0x2931E4` → `0x3A8851` (`0x48DF08 = 1`, `0x48DF09..0B`).
- **Per-unit RGB gain is gated off in ordinary HDR10**: `0x3A8B04` (`HDR_ApplyPanelRGBGainIfEnabled`) has only two call sites in the entire firmware (`0x3AC222` for HDR10 and `0x3AC240` for Dolby Vision `0xC`, both inside `0x3AB62C`), and both are gated by `0x5787B9 != 0` (`0x3AB8D2: b.lbz r7, 0xc5(r12); b.bnei r7, 0x0, 0x3ac216`). `0x37D24A` explicitly clears `0x5787B9` to 0 at `0x37D3FE` (`b.sb 0x1bb(r1), r0`), and no other caller of `0x3A7E7C` sets it nonzero. In ordinary HDR10 Auto, `0x3A8B04` → `0x3AD384` → `0x29D69A` never executes; per-unit RGB gain is not written to hardware and is not a cause of the HDR Auto yellow cast.

### Why V4 stayed yellow while V5 removed the yellow cast

V5 differs from V4 by only the four-byte call target at `0x2956CE`. Switching HDR Auto from `0x2956D6` (V4) to `0x2953DB` (V5) changed **three** things in the color pipeline (one white-point bypass and two non-white-point factors):

1. **V4's static white-point edit never ran until V5.** Because a valid calibration record bypasses `0x37BE5E`, V4's `(0.3265, 0.3310)` edit at `0x25D156/0x25D15A` was dead code on hardware. In `0x3A8C11`, `0x3A74A6` builds `XYZ → RGB` matrices and multiplies `M_panel × inv(M_target)` (normalized by max row sum) against the D65 target `(0.3127, 0.3290)`. Declaring a warmer panel white point makes the 3×3 matrix cut Red to pull output back to D65. Once V5 routed Auto through `0x2953DB`, V4's `(0.3265, 0.3310)` took effect and cut Red by 14.0% in the 3×3 matrix (`0x3AD1BE`, Q10 fixed-point):

| Build / panel white (`0x26D290`) | Target (`0x48DFA1`) | 3×3 white row sums (R / G / B) | `R / B` | `G / B` |
| --- | --- | --- | ---: | ---: |
| V10 Auto / D65 `(0.3127, 0.3290)` | D65 | `0.9990 / 1.0000 / 0.9980` | 1.0010 | 1.0020 |
| Factory fallback / V9 `(0.3150, 0.3350)` | D65 | `0.9629 / 0.9502 / 0.9980` | 0.9648 | 0.9521 |
| Factory Game / V5 / V6 `(0.3265, 0.3310)` | D65 | `0.8584 / 0.9766 / 0.9980` | 0.8601 | 0.9785 |

2. **Non-white-point difference — factory static 1D LUT (`0xC23840`) attenuates Red and Green.** On `0x2956D6`, factory Auto loads the per-unit EEPROM 1D LUT and V4 forced Gamma V2's strictly RGB-equal `new_table.bin` (`8192 / 8192 / 8192` at x = 512, `R/B = 1.000, G/B = 1.000`). On `0x2953DB`, `0x2952B4` loads the three factory static tables `0x20B5F0 / 0x20B730 / 0x20B870`, which are **not** RGB-equal: at x = 512 they decode to `7436 / 7524 / 7756` (`R/B = 0.9587`, **−4.1% Red**; `G/B = 0.9701`, **−3.0% Green**), and at x = 1023 to `15727 / 15963 / 16304` (`R/B = 0.9646`, **−3.5% Red**; `G/B = 0.9791`, **−2.1% Green**). Unlike HDR Game, HDR Auto does **not** run the second-pass preset overwrite at `0x37EB89`, so V5–V8 Auto retained that anti-yellow 1D LUT tilt in `0xC23840` on top of the 3×3 matrix. Even in a control where V4's simulated calibration white point equals HDR Game's `(0.3265, 0.3310)` (identical 3×3 matrices), V5's 1D LUT still cuts Red by 4.1% and Green by 3.0% relative to Blue. V9 and V10 later replaced those three static tables with linear `16 × x` copies (`R = G = B`).
3. **Non-white-point difference — per-unit panel primaries `(Rx, Ry, Gx, Gy, Bx, By)`.** On the calibration path, `0x293211` supplies all eight chromaticity coordinates (not only white xy), which change all nine entries of the 3×3 gamut matrix (`0x3A8C11`) and the panel metadata stored by `0x3B69B8` at `0x2708D0..0x2708EC`.

Downstream of `0x29532C`, the mode color table (`0x38EE5E`) uses four identical 16-byte slots at `0x472365` (`[18, 24, 40, ..., 248]`, raising entry 0 from neutral `8` to `18` in the post-scaling `SC_BK1A` block for modes 0–3 while disabling `SC_BK1A` in TB400 — see [HDR10 black-level root cause and V12 fix](hdr-black-level.md)), while six-axis saturation/hue (`0x38DA6F`) uses user settings (default neutral 50) in Auto versus fixed boosted saturation `[95, 50, 62, 60, 60, 99]` and hue axis-0 `48` in Game. Neither changes between V4 and V5.

Run `python research/verify_hdr10_color_path.py` from the repository root with Python 3.12 to reproduce the `0x5787B9` disassembly and gate controls (including forcing `0x5787B9 = 1` as a positive control), the Q10 3×3 matrix weights, and the V4 vs V5, Factory Game, V9 and V10 comparisons.

<details>
<summary>Native decompiler evidence for the color-path and 0x5787B9 gate verification</summary>

Full strict export of the factory reference runtime (`8ad48510160590fbfce80f96da9030bad7d8aa61e150606281eb31f962728ea2` from `aa4284d0e4117760b77be1b2447a08244858262a7c9475f52fe966c3dab3fafc`) at repository revision `17fd1022fb65161a68454063f5d952a29fa27111` using `decompile.exe` SHA-256 `fddb1ad04e88917b7282e887054d30016bc3659894ec5006258c65eca09c6799`:

- Command: `py -3.12 -u tools/aeon-decompiler/aeon_export.py -i work/factory.bin -o work/factory_full/out --base 0x200000 --symbols tools/aeon-decompiler/presets/symbols_27ud10.json --workers 6 --strict`
- Exit status: `0`, decompiled **5,983 / 5,983** functions (`0` failed).
- Output SHA-256: `all_functions.c` `1b4b7d87b4b39ee6a7918e6b24fe417eb04f568caeeed6cb67db644e04b60ea3`, `functions_index.txt` `da0b0da3f82b49b8cc3f960590251e34962e06e961943b9016d72372fdbd9e27`, `xrefs.json` `0fd861c6a90d57cad1142b11885041d8921f282f89dc84a535f3a9a8ff8e3e43`.
- Verified `xrefs.json` call sites: `0x003A8B04` has only `0x003AC222` and `0x003AC240`; `0x003A7E7C` has `0x00294DBC`, `0x00294EB2`, `0x00296528`, `0x00296595`, `0x0037D327`, `0x003AAD33`, `0x003AAE15` (none sets `+0xC5` / `0x5787B9` nonzero).

</details>

The [early comparison](../archive/hdr-auto/test_modes.out.txt) captured panel configuration with a simulated valid record. It stopped at `0x348627`, before preset reloads. The table describes only that stage.

| Firmware | HDR Auto versus HDR Game | HDR Photo, HDR Movie versus HDR Game |
| --- | --- | --- |
| Factory | 930 bytes of output differ | Identical |
| V5 branch change only | 12 bytes differ in the panel gamut table | Identical |
| Full V5 with the white-point change | Identical, including the captured panel commands | Identical |

The remaining differences include the white point in the panel gamut table at `0x26D290`. Auto used (0.3150, 0.3350) and Game used (0.3265, 0.3310). V6 keeps both the branch and white-point changes.

**Auto and Game finish with different LUTs.** In the full V6 HDR10 detector replay, both initially write the same 3,072 entries via `0x347B47`. Game then overwrites them via `0x347B81`. At input 512, Auto retains `7436 / 7524 / 7756` and Game ends at `7480 / 7480 / 7480`.

## Shared gamma loader tests

[The loader tests](../archive/hdr-auto/verify_gamma_e2e.py) use synthetic calibration data and simulated I/O. They run the firmware CRC, selection, decoder and interpolation code and collect masked 14-bit writes. The table below covers the primary destination `0xC23840`. The alternate mode `0xC` test forces `0x294C75` to return 1 and verifies all 3,072 values at `0xC25040` while the primary region receives none.

The original test labelled `0x37EE40` as `hdr_auto`. Starting there skips the input-mode check at `0x37EE17` and enters the Dolby Vision `0xC` block directly. Both paths can write `0xC23840`. The [HDR10 detector test](../src/v8/verify_gamma_v8.py) preserves the mode decision.

| Entry point | Used by | Calibration record | Factory firmware writes | Released firmware writes |
| --- | --- | --- | --- | --- |
| `0x37D200` | Dolby Vision | Valid | Factory calibration record | New curve |
| `0x37D200` | Dolby Vision | Bad checksum or absent | Fallback tables | New curve |
| `0x37EE40`, calling `0x293655` at `0x37EE5B` | Dolby Vision / mode `0xC` (previously mislabelled as ordinary HDR Auto; ordinary HDR10 enters `0x37E825(win, 1)` and does not call `0x37EE40`) | Valid, bad checksum, or absent | As above | New curve |
| `0x2936A5` | Third loader | Valid, bad checksum, or absent | As above | New curve |

- **The new curve is written in the tested V6 shared-loader cases with mask 1**, and all three channels are identical.
- **Panel selection matters on factory fallback.** Configurations 3 and 4 select separate RGB table sets. V6 replaces all seven tables with the same curve.
- **The fixed preset tables of HDR Photo, HDR Movie, HDR Game, and TB400 are byte-identical to the factory firmware.** The fixed tables are separate from the panel LUT configured at `0x29532C`.
- **The content of the factory calibration record could not be read**, so the difference between the new curve and what the tested monitor showed with the factory firmware is unknown.

### How the calibration reader is used

A byte-by-byte scan finds three call sites for the calibration reader at `0x293576`:

| Call site | Consumer | Effect of forcing the fallback |
| --- | --- | --- |
| `0x293665` | Gamma loader `0x293655` | Loads the new curve. This is the intended effect. |
| `0x29361C` | Dolby Vision / mode `0xC` alternate branch (`0x29360F`, reached from `msDrvHDRAutoDetect` / `0x37EE40`) | Uses the second LUT RAM region at `0xC25040` when its write mask is nonzero |
| `0x2935F1` | Factory-calibration 1D LUT path of `0x29532C` (`0x295D89`) | Not reached in V6/V7/V8 because `0x2956CE` redirects HDR Auto to `0x2953DB`. In these versions `0x2953DB` calls `0x2952B4`, which loads the unmodified static compressed 1D LUTs (`0x20B5F0` / `0x20B730` / `0x20B870`, RGB at x = 512 is `7436 / 7524 / 7756`, at x = 1023 it is `15727 / 15963 / 16304`), and `HDR_MainProcess` → `0x3A959C` writes those tables to `0xC23840` in ordinary HDR10. |

In Gamma V2, a valid gamut record can take HDR Auto through `0x295D89`. The forced fallback then affects the panel LUT via `0x2935E3`. This path is separate from the mode `0xC` block.

## The highlight gamma curve

This section compares the **shared fallback curve** with the **default linear fallback**. The [curve design](../archive/hdr-auto/curve.py) follows a BT.2390-style Hermite shoulder above input 768. Through 768, both curves give `16 × input`. At 1023, the new table ends 12 counts higher on the 14-bit scale. These are digital values. Peak luminance requires measurement.

| Input code | Default factory fallback | V6 fallback |
| --- | ---: | ---: |
| 256 | 4096 | 4096 |
| 512 | 8192 | 8192 |
| 768 | 12288 | 12288 |
| 896 | 14336 | 14856 |
| 960 | 15360 | 15940 |
| 1023 | 16368 | 16380 |

The table counts distinct codes after truncating the 14-bit output to 8 or 10 bits (right shifts of 6 or 4). This illustrates the trade-off in the fallback curve. It does not predict how many levels a physical panel will display.

| Input codes | Default step | V6 step range | Distinct 8-bit codes, default → V6 | Distinct 10-bit codes, default → V6 |
| --- | ---: | ---: | ---: | ---: |
| 768–896 | 16 | 16 to 22 | 33 → 41 | 129 → 129 |
| 896–960 | 16 | 13 to 20 | 17 → 18 | 65 → 63 |
| 960–1023 | 16 | 0 to 13 | 16 → 7 | 64 → 28 |

The last four input codes share one output in this fallback LUT. A downstream LUT cannot recover detail already lost upstream. The V6 HDR10 replay skips tone processing at `0x3AA72C`, so it cannot establish where clipping occurs. The [factory and V10 MaxLum tests](#hdr10-maxlum-and-hard-clip) follow the two curve generators separately.

## Limits of these results

- **The tests set the write mask explicitly.** At `0x29CE5C` the firmware reads a 16-bit mask at `0x564C4C + 0xAC × window + 0x2A`. It scans the bits by shifting at `0x29CF33`. Both `0x1` and `0x2` produced LUT writes in the shared-loader test. A zero mask produced no 14-bit values. Clearing the primary region and programming LUT values are separate operations. The active hardware path and mask on a physical display remain unverified.
- **The released EXE has not been run on a monitor.** The white-point and branch changes were confirmed on one physical monitor in the build that preceded the release. The release differs from that build only by the two colour-temperature instructions at factory bytes.
- **The calibration record on the tested monitor was modelled with test data.** Its validity follows from the branch that the monitor was observed to take. Its contents are unknown.
- **Test coverage differs by entry point.** The early configuration test stopped at `0x348627`. The newer HDR10 replay follows the detector through return with simulated I/O and system services. It does not cover later settings changes. The multi-table loader at `0x2938C0` was inspected statically.
- **Call sites must be scanned byte by byte.** Scanning at two-byte steps missed instructions at odd addresses, including the gamma loader's call at `0x293665`.

## HDR10 MaxLum and Hard Clip

**420 nits is the default tone-mapping target in both static descriptors.** A picture mode selects one descriptor. The selected value supplies both the comparison reference and the curve target. In the tested HDR10 path the Hard Clip function takes that target as an argument. The replay found no independent 420-nit clamp in either generator.

An [earlier interpretation](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/commit/f3273c4315dd2b14f45ebb9b3f90f1f24f099395) treated every input above 420 as clipped. The [V6 correction](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/commit/c1c72a5e15536c311880be993d5de10131b93da8) withdrew that inference because the LUT test skipped tone processing. The separate [MaxLum replay](../research/verify_hdr10_maxlum.py) below runs that code on the **factory reference and V10**.

### Where the value comes from

| Picture modes | Descriptor at runtime | MaxLum at runtime | Flash offset | Factory and V10 |
| --- | --- | --- | --- | --- |
| A — 0 Auto, 4 TB400 | `0x25D138` | `0x25D13C` | `0x09D1BC` | 420 |
| B — 1 Photo, 2 Movie, 3 Game | `0x25D15E` | `0x25D162` | `0x09D1E2` | 420 |

On the static path, `0x37BE5E` reads `settings[0x9D]` and copies one 38-byte descriptor. Its 16-bit little-endian field at `+4` contains `A4 01`. Flash offset `0x40080` maps to runtime `0x200000` in this uncompressed prefix. Both fields lie in Flash sector `0x09D000`. The white-point coordinates occupy different fields.

**Calibration can change the source.** With the record unavailable, all five presets used the table above on both builds. With a valid synthetic record specifying 600 and only the Auto/TB400 field raised to 1000 in emulator memory, factory Auto and TB400 used 600. V10 used 1000 because its [selection branch](v10-handoff.md#hdr10-mode-evidence) forces the static path. Photo kept 420 on both builds. The tested monitor's actual calibration value is unknown.

### How the curve is chosen

1. `0x29532C` passes the selected maximum through `0x3A98D4` to `0x3A73ED`, which sets the comparison reference at `0x26D280` (double).
2. `0x37E825` reads it via `0x3A745B` and calls `0x37D24A`. The configuration copied by `0x3A7E7C` holds the curve target at `0x5786F4 + 0x12 = 0x578706` (16 bits).
3. `0x3AA72C` processes mastering peak and MaxCLL via `0x3A83CB`. In the tested branch, `0x3AA861` compares this processed peak with the reference. At or below the reference, `0x3AAA88` calls `0x3A7ED8` (Hard Clip). Above it, `0x3AA887` calls `0x3A812F` (highlight compression). Both receive the target in `r5`.

MaxCLL describes the brightest content reported in the metadata. The comparison selects a curve for that content. Individual pixel levels are then mapped by the curve. Holding the V10 Auto target at 420 and the mastering peak at 4000 gave these results.

| MaxCLL | Curve | Last four control points (input → output) |
| ---: | --- | --- |
| 400 | Hard Clip | 182 → 182, 290 → 290, 420 → 420, 10000 → 420 |
| 1000 | Highlight compression | 365 → 275, 655 → 343, 1000 → 377, 10000 → 420 |

On the first curve, the last segment is flat. On the second, inputs 655 and 1000 still have distinct outputs even though both exceed 420. With the HDR10 marker still set and **both mastering peak and MaxCLL zero**, the tested V10 Auto cases use a third generator, [Knee Ratio](mst9u6-comparison.md#knee-ratio-with-two-zero-fields). `0x37D4E4` calls `0x294C7F` for the percentage. `0x3AAA99` calls `0x3A9ED1` with (420, 10000, 75) at the default target. The curve bends at (315, 315) and still distinguishes (1668, 390) from (3460, 404). The [cross-monitor controls](../research/verify_hdr10_knee.py) also test 1010 in emulator RAM. These coordinates do not establish panel luminance.

### Boundary and isolation tests

With V10 Auto, no calibration record and mastering peak 4000, changing only the selected MaxLum field moved both the branch boundary and the plateau. The other descriptor stayed at 420. The generator instructions were unchanged.

| Selected MaxLum | MaxCLL giving Hard Clip | Last two points on that curve | MaxCLL giving compression |
| ---: | ---: | --- | ---: |
| 420 | 420 | 420 → 420, 10000 → 420 | 421 |
| 600 | 600 | 600 → 600, 10000 → 600 | 601 |
| 1000 | 1000 | 1000 → 1000, 10000 → 1000 | 1001 |

With mastering peak and MaxCLL both 1000, forcing only the reference to 1000 at `0x3AA72C` selected Hard Clip but left its plateau at 420. Forcing only the target to 1000 kept compression with a 1000 endpoint. Changing the upstream field to 1000 moved both together. These split-value tests are artificial controls.

### Reproduce the MaxLum tests

Run `python research/verify_hdr10_maxlum.py` from the repository root with Python 3.12 and assertions enabled. The 65 cases start at `0x297497`, restore execution of `0x380CF6`, `0x33FE2E` and `0x3AA72C` in the [detector fixture](../src/v8/verify_gamma_v8.py), and check the generated points against the simulated buffer at return. Buffer offset `0x334` also holds the last Y coordinate. Seeing 420 there twice does not establish two clipping stages.

The script labels the two descriptor values `A/B` in the order shown above. Its local CPU model tracks carry and borrow for the floating-point helpers. The replay models the panel bus, calibration, metadata, driver state and some services, including `0x3A8FCB` and `0x3AAECA`. Changing MaxLum alone left the simulated panel command unchanged within each preset. These are firmware coordinates. Measuring panel luminance, identifying hardware clipping and validating any Peak 1000 or Boost mode require separate evidence.

<details>
<summary>Native decompiler evidence for the factory and V10 traces</summary>

The targeted exports used the [analysis tools at 4b58e26](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/tree/4b58e26da28ef66a76044b9c12e6814f395bd06d/tools/aeon-decompiler). Both runs returned 0 and decompiled all 21 requested entries. The native `decompile.exe` SHA-256 was `fddb1ad04e88917b7282e887054d30016bc3659894ec5006258c65eca09c6799`.

| SHA-256 | Factory | V10 |
| --- | --- | --- |
| Flash image | `aa4284d0e4117760b77be1b2447a08244858262a7c9475f52fe966c3dab3fafc` | `3070ade705f88d7451c37a04b7c0d4426cbd122a654c0cb4d0f27bb366af7f92` |
| Decoded runtime | `8ad48510160590fbfce80f96da9030bad7d8aa61e150606281eb31f962728ea2` | `d1b6c1346623d5b9d13ad17599c2de03f30062f9233665b5876832f3aa2f7df3` |
| Exported `all_functions.c` | `6a9b8ae278c6849591c82b2ca09fe042a38cc0be388379aafe6f79637cc672db` | `4dfb652441da2d5450f7088ad1f80b95ae156dcbed2654c262a76ae6ad301e48` |

The commands below assume the [decoded runtimes](firmware-analysis.md#run-the-decompiler) in the working directory and the repository in `repo/`. Check the calls in each export's `xrefs.json` against the instruction addresses above. The replay checks which branches actually ran.

```powershell
$only = "0x3AA72C,0x3A83CB,0x3A7ED8,0x3A812F,0x3B83D8,0x37D24A,0x3A73ED,0x3AB62C,0x37E825,0x3A7E7C,0x380CF6,0x297497,0x3a8fcb,0x3aaeca,0x37be5e,0x29532c,0x3a98d4,0x294d36,0x296400,0x3a745b,0x3b6978"
python -u repo/tools/aeon-decompiler/aeon_export.py -i factory.rt -o max_factory --base 0x200000 --workers 4 --strict --only $only
python -u repo/tools/aeon-decompiler/aeon_export.py -i V10.rt -o max_V10 --base 0x200000 --workers 4 --strict --only $only
```

</details>

## Release contents

`Lenovo-27UD10-HDRAuto-Fix-V6.exe` (SHA-256 `776bfaf5a498b13f2d576f38933e3096bf6b318b760b0fa0d1b9443d9bc7a941`, 9,694,944 bytes) bundles `firmware-v6.bin`. It accepts the factory firmware, dual-v1.0.1, and the earlier test builds as source images and writes the same result from each. Nothing is written until the read-only audit passes and `APPLY` is typed.

| Installed firmware | Sectors erased |
| --- | ---: |
| Factory firmware | 7 |
| dual-v1.0.1 | 6 |
| Earlier test builds | 4 to 6 |

The updater's self-test and `verify_v6.py` pass on the released build. [Build the EXE from source](build-release.md) describes the current toolchain. The archived V6 build script is available in the [V6 checkout](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/tree/hdrauto-v6/gamma_patch).

## Selectable V7 release

`hdrauto-v7` adds a separate updater, `Lenovo-27UD10-HDR-Select-V7.exe`, without replacing V6. Its first menu option embeds the original dual-v1.0.1 image byte-for-byte. Its second option embeds `firmware-v7.bin`, built from the verified V6 output.

### V7 differences from V6

| Area | V6 | V7 |
| --- | --- | --- |
| Panel white-point parameter shared by Auto and TB400 | x, y = 0.3265, 0.3310 | D65 values x, y = 0.3127, 0.3290 at `0x25D156` and `0x25D15A` |
| Seven fallback gamma tables | Highlight shoulder curve | Each table restored independently to its own factory bytes |
| HDR10 Auto LUT at detector return | Original static panel tables | Same 3,072 values as V6 |
| Fallback selection | Forced by the branch at `0x2935B9` | Same forced-fallback branch retained |
| HDR Auto colour path | Retargeted call at `0x2956CE` to `0x29D4BC` | Same call handling retained |
| HDR Game white point and fixed preset gamma | V6 behaviour | Unchanged |
| TMO, Hard Clip, and Panel Peak | V6 behaviour | Unchanged |

The seven factory tables are not identical. The default table is strictly linear across all 1,024 entries, ending at 16,368 for input 1,023. The other six belong to panel configurations 3 and 4. V7 therefore restores each table from the corresponding factory range instead of copying the default linear table over all seven.

Only the two D65 floats, the seven table ranges, and the two required CRC32 fields may differ from V6. The inflated compressed code streams are byte-identical. Compared with V6, V7 changes four Flash sectors: `0x10000`, `0x43000`, `0x9D000`, and `0x1D0000`.

The firmware log at `0x481011`, `The traget white point is changed as panel native white point..`, is static text. The routine at `0x3AC2DA` copies the current table's Wxy values; the log neither measures nor identifies the physical panel white point. Setting the parameters to D65 therefore does not substitute for measuring the final optical white point with a colorimeter.

### Selectable flash plan

`gen_flash_select.py` rebuilds every supported source from the included original firmware and calculates the write sectors independently for each source and target. Supported source fingerprints are factory, dimming-only, dual-v1.0.1, Gamma V2, V3, V4, V5, V6, and V7. Both menu options accept the same source set, including each other. The generated plan audits 23 sectors and performs a complete prefix audit before apply; an unknown fingerprint stops before erase.

Key paths are V6 → V7 in four sectors, V7 → dual in five, dual → V7 in five, and V6 → dual in six. Selecting the already installed target performs no write. The complete sector-count matrix is in the [historical README](../archive/README-pre-v8.md#supported-sources-and-switching).

### V7 verification record

- `verify_v7.py` passes structural checks, the native boot inflater, anti-dimming and mode switching, forced fallback with valid/bad/absent calibration, Dolby Vision and mode `0xC` dispatch, calibration-independent HDR Auto colour output, and factory colour-temperature gain behaviour.
- `verify_gamma_v7_e2e.py` starts at the real firmware entry points and checks every one of the 1,024 entries in all three channels. With the default selector and mask 1 the tested V7 fallback loaders write the default linear table for all three simulated calibration states. Panel configurations 3 and 4 select the same tables and final LUT output as the factory fallback path. V6 is retained as a highlight-shoulder control.
- `verify_flash_select.py` passes all 36 source × target × check/apply simulations using the production `run_session` audit, erase, program, and readback implementation. It also passes V6 → V7 → dual → V7 → dual → V7 and rejects an unknown source without a write.
- The Python 3.12 packaged EXE passes both target self-tests and all 18 source/target `--verify-reference` combinations. Version and bundled license resource checks pass.

Recorded reports are `verification-v7-report.json`, `verification-v7-gamma-e2e.json`, and `verification-flash-select.json` under [archive/hdr-auto](../archive/hdr-auto/).

| Deliverable | SHA-256 |
| --- | --- |
| `Lenovo-27UD10-HDR-Select-V7.exe` | `c75a6714508978803c34fac5e614b4da9570e505396bb717402add729a1ec75a` |
| Original dual-v1.0.1 target | `3ddc94372232237d466ed7c3fd57b6e36434af39ef1a95662ee50ccc8cd15ae6` |
| `firmware-v7.bin` | `d2d88198a2f9a05f6cb7b5a441f15ca9fe0d35136411ffcd13d5d495f5071799` |

**Validation boundary:** neither V7 nor the selectable EXE has been flashed to a physical monitor. The results above are source reproducibility, firmware emulation, in-memory SPI Flash, and packaged-offline-check results, not hardware or colorimeter validation.
