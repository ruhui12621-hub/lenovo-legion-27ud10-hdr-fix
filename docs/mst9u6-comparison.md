# MST9U6 comparison across Lenovo and MSI OLED monitors

MSI MAG 273QP QD-OLED X24 firmware FW.033 and FW.120 contain the same three **static panel LUTs** as the Lenovo Legion Pro 27UD-10 V10 patch. In both MSI builds, all 3,072 values in simulated LUT RAM match V10 after the static load and apply routines run. Lenovo factory firmware contains the same linear reference table but uses different RGB tables on this path.

**[Peak 1000 and EOTF Boost](#peak-1000-and-eotf-boost)** share the same HDR10 target in the MSI tests. Boost adds a statistics-driven LUT. The original static comparison calls two functions directly. The follow-up starts at the MSI menu callbacks and traces both calibration paths. For Lenovo mode selection and subsequent preset writes, see the [HDR10 detector tests](../research/verify_hdr10_presets.py) and [HDR Auto analysis](hdr-auto-fix.md).

**Follow-up.** [Knee Ratio](#knee-ratio-with-two-zero-fields) explains the third HDR10 curve in both families. [Boost history](#boost-history-and-gain-writes) explains why two updates with no LUT request can have different effects. [What to measure](#what-to-measure-on-a-monitor) connects the replays to calibration and brightness reports.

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

On both MSI builds, `0x2DFB60` calls the static loader. Its call at `0x2DF35C` passes the assembled RGB buffer in `r4` to the setter. The [mode replay](#where-420-enters-the-calculation) observed this path in all three DisplayHDR modes without a calibration record. With the valid synthetic record, `0x2DFED0` in the initialization path calls `0x2DD7E1` to populate a stack buffer. The call at `0x2DFED9` passes `r4 = r1 + 0x7E`, past an eight-byte header. The replay marks the first byte of the synthetic RGB payload and checks all 960 bytes at both setter invocations per run.

The fixture supplies window 0, write mask 1, zero-initialized extra memory and a simulated status pulse. It maps the high address alias and runs the firmware copy, decode, interpolation and writes. It checks the 960-byte setter input, each decoder input and coverage of all 6,144 bytes at `0xC23840–0xC2503F`. The table shows final 16-bit RGB values.

| Static path | x = 512 | x = 1023 | All three channels equal 16 × x for x = 0…1023 |
| --- | --- | --- | --- |
| Lenovo factory | 7436 / 7524 / 7756 | 15727 / 15963 / 16304 | No |
| Lenovo V10 | 8192 / 8192 / 8192 | 16368 / 16368 / 16368 | Yes |
| MSI FW.033 and FW.120 | 8192 / 8192 / 8192 | 16368 / 16368 / 16368 | Yes |
| MSI red-only control, both builds | 7436 / 8192 / 8192 | 15727 / 16368 / 16368 | No |

Replacing only the MSI red source in emulator memory with the Lenovo factory red table changed 1,023 red entries in each build. All 1,024 red values then matched Lenovo factory. Green and blue retained all 2,048 original values. This isolates the static source. Matching panel LUTs alone cannot establish equal EOTF, white point, brightness or physical panel output.

## Peak 1000 and EOTF Boost

**The two modes produced identical HDR10 control points in every matched test.** EOTF Boost also used the image statistics to generate a second, 1,024-entry lookup table (LUT) and requested a hardware load. Peak 1000 sent no such request on the same update. Both firmware versions agreed.

**中文结论**　两版微星固件中，无校准记录时 TB400 的 HDR10 目标为 417，Peak 1000 和 EOTF Boost 均为 1010。给三种模式同一份目标为 420 的合成校准记录后，三者的 12 对控制点完全一致。此时只有 Boost 继续提交动态表，HDR10 终点仍为 420。因此不能指望移植这段动态表算法就自动提高联想的 MaxLum。下文数值来自固件仿真，实际亮度还需实测。

MSI describes EOTF Boost as a software algorithm for improving brightness at a given average picture level (APL). [MSI's mode comparison](https://www.msi.com/blog/not-sure-which-hdr-mode-to-use-on-your-msi-oled-monitor-true-black-peak-1000-nits-or-eotf-boost) and [supported models](https://www.msi.com/faq/11210). The observations below identify a mechanism that can raise intermediate codes. They do not quantify light output or establish the order of the hardware processing stages.

### What changes with the menu selection

The [replay](../research/verify_msi_boost.py) reads the three entries at `0x238CC0` (stride `0x38`). It calls each label function at offset `+0x0C`, decodes the English text and invokes the selection callback at `+0x14`. A change returns 1 and writes the index at offset `+0x1419` in the settings structure pointed to by `0x223990`. Selecting the same option again returns 0.

| Index and decoded label | English resource | Static MaxLum at +4 | Panel command `0x001E` | Additional LUT request |
| --- | --- | ---: | ---: | --- |
| 0 · True Black 400 | `0x26F123` | 417 | 1 | No |
| 1 · Peak 1000 nits | `0x26F32B` | 1010 | 0 | No |
| 2 · EOTF Boost | `0x2A7B44` | 1010 | 0 | Yes |

The panel column gives the value at the simulated bus boundary with HDR active and settings byte `+0xC9` set to 1. Both invocations through the callback registered at `0x5A11EC` agreed. The fixture starts at the menu callback, runs HDR dispatch on the same CPU through the return of the HDR10 curve builder, then invokes the statistics update explicitly. It models metadata, peripheral registers, the panel bus, storage and statistics. It skips unrelated services and the final static LUT apply, which the [separate static test](#static-panel-lut-path) covers. It does not simulate boot, button navigation, persistent saves or the full display pipeline.

### Where 420 enters the calculation

With the mastering peak held at 4000, the following rows summarize [all 24 dispatch runs and the 12 pairs per run](../research/msi_boost/hdr10.csv). Each row gave the same results on both builds. Each run began from fresh state. The last two columns are points 10 and 11, counting from zero.

| Mode | Calibration record | MaxCLL | HDR10 target | Generator | Point 10 | Point 11 |
| --- | --- | ---: | ---: | --- | --- | --- |
| TB400 | Absent | 417 | 417 | Hard Clip | (417, 417) | (10000, 417) |
| TB400 | Absent | 418 | 417 | Compress | (418, 375) | (10000, 417) |
| TB400 | Absent | 1000 | 417 | Compress | (1000, 375) | (10000, 417) |
| Peak and Boost | Absent | 1000 or 1010 | 1010 | Hard Clip | (1010, 1010) | (10000, 1010) |
| Peak and Boost | Absent | 1011 | 1010 | Compress | (1011, 979) | (10000, 1010) |
| All three | Synthetic 420 | 1000 | 420 | Compress | (1000, 377) | (10000, 420) |

The transition from 1010 to 1011 changes the generator selected by **input metadata**. A 1010 target alone cannot tell us how an individual pixel is mapped. The replay checks the target at `0x5C7D66`, X at `0x5C7D68`, Y at `0x5C7D80` and the copied points 1–11 in the controller buffer ending at `0x80C4A334`.

The synthetic record is a control with checksums computed by the firmware. It leaves the static descriptors intact. Even with a 420 target, the first Boost update at statistics (64, 160) submitted code **8194** at index 512 while the HDR10 target stayed at 420. This separates dynamic compensation from target selection. The [Lenovo MaxLum tests](hdr-auto-fix.md#hdr10-maxlum-and-hard-clip) trace the 27UD-10's two default 420 fields separately. The MSI results give no evidence that copying the compensation routine alone would raise either target, drive a Lenovo panel safely or reproduce MSI brightness.

### From statistics to a curve

The [numerical model](../research/msi_boost_model.py) follows the floating-point helpers and integer interpolation. These equations omit intermediate single-precision rounding. The variable names describe the reconstruction.

1. **Read the image statistics.** Each 16-bit cell contributes its low byte to a mean `m` and its high byte to a maximum `p`. Two cells (32, 160) and (96, 120) gave the same table as one cell (64, 160). Here `A = 100m/255`, so 64 gives 25.10 on this scale. The mapping from real images to these bytes remains unmeasured.
2. **Normalize by the peak.** For positive statistics use `W = A × 255/p`. If `A < 10` and byte `0x4CA163` holds a weight `w` from 1 to 12, replace W with `((12 − w)W + wA)/12`. Define `E = W × (p/255)^2.2`.
3. **Search the reference table.** Boost copies 101 floats from `0x2B6690` to `0x504430` and sets reference `R = 975.0` at `0x2D9240`. This constant serves a different calculation from MaxLum. Start with `s = W`. When `E > 3` and `W ≥ 0.25`, search in steps of 0.25 from 0.25 through W for the smallest `abs(T(s) − R × E/s)`. Lookup T uses `int(s)` and `int(s + 0.5)` as indices, so a quarter step stays on the lower entry. The index caps at 100.
4. **Calculate the gains.** Compute `g = (s/W)^(1/2.2) × 255/p`. When `E ≤ 3` or `g < 1`, reset both g and s to 1. Cap g at 7.9. The other gain is `h = (R/min(T(s), R))^(1/2.2)`. The replay reads both back at `0x2D9250` and `0x2D9248`.
5. **Construct the target.** When the gains differ by less than 0.02 or the adjusted breakpoints coincide, a linear ramp reaches 16383 near `floor(1023/g)`. Otherwise the firmware adjusts breakpoints derived from `1023/h` and `1023p/255`, samples a sigmoid at five positions and interpolates with integers. It enforces nondecreasing output and fixes entry 1023 at 16383.

| Mean / peak | E | Effective s | g / h | Target at 512 | Curve |
| --- | ---: | ---: | --- | ---: | --- |
| 13 / 160 | 2.914 | 1 | 1.000 / 1.001 | 8199 | Low-energy fallback |
| 14 / 160 | 3.138 | 3.25 | 1.016 / 1.000 | 8338 | Ramp |
| 32 / 128 | 5.488 | 12.75 | 1.467 / 1.462 | 12034 | Ramp |
| 32 / 200 | 9.376 | 16 | 1.275 / 1.500 | 12290 | Five samples between 612 and 802 |
| 64 / 160 | 14.346 | 40 | 1.594 / 1.593 | 13085 | Ramp |
| 64 / 255 | 25.098 | 1 | 1.000 / 1.001 | 8199 | Gain fallback |

These are **unsmoothed Boost targets** with weight zero. Changing the peak alone can change the result at the same mean. At (14, 160), setting the weight to 6 lowered E to 2.554 and the target to 8199. Another boundary occurs at (51, 255) and (52, 255). The first keeps `g = 1` with `s = 20` and gives 12618. The second falls below the gain threshold and resets s to 1, giving 8199. No optical discontinuity can be inferred from these synthetic inputs.

### What the firmware actually submits

The history at `0x504858` starts at `16 × x`. With the configured step byte `0x2D9135 = 1`, the tested updates follow `min(target[x], previous[x] + 2)` for indices 0–1022. Entry 1023 is fixed at 16383.

- **Normal updates.** With (64, 160), entry 512 starts at 8192 and moves to 8194, then 8196. The update interval on a monitor is unknown.
- **Diagnostic control.** Setting the step byte to zero only in emulator RAM exposes the target of 13085. Restoring 1 and switching to (64, 255) reduces it to 8199 in one update. The upward limit did not constrain that decrease.
- **Negative controls.** With the ready flag clear or with a black (0, 0) input, the test saw no new Boost LUT request. The [follow-up](#boost-history-and-gain-writes) checks separate gain writes and both memory buffers after a nonzero update.

The [56 LUT comparisons](../research/msi_boost/boost.csv) retain execution order. Each row compares both gains and all 1,024 entries against the model, checks the three RGB copies and records the SHA-256 of one submitted channel as little-endian 16-bit words. The `target` phase isolates the curve in RAM. The `normal` and `restore` phases use the firmware's step setting. The rows cover selected inputs, including repeated updates. Code values cannot be converted directly to nits or to a percentage increase over Peak 1000.

### Firmware entry points and decompiler checks

| Operation | FW.033 | FW.120 |
| --- | --- | --- |
| Menu callback | `0x3D614C` | `0x3D61CA` |
| Static descriptor / HDR dispatch | `0x3C1EB3 / 0x3C44E9` | `0x3C1F31 / 0x3C4567` |
| Panel profile / bus callback | `0x3C6FA9 / 0x3C7762` | `0x3C7027 / 0x3C77E0` |
| Build HDR10 curve | `0x3F4481` | `0x3F44EB` |
| Hard Clip / Compress | `0x3F1C58 / 0x3F1EAF` | `0x3F1CC2 / 0x3F1F19` |
| Boost initialization / configuration | `0x383B70 / 0x3CD4BD` | `0x383B9D / 0x3CD53B` |
| Statistics update / compensation dispatch | `0x383C87 / 0x41E72C` | `0x383CB4 / 0x41E796` |
| Read statistics / reference lookup | `0x41DB8A / 0x41D9D4` | `0x41DBF4 / 0x41DA3E` |
| Generate LUT / integer interpolation | `0x41DC7F / 0x41DAC6` | `0x41DCE9 / 0x41DB30` |
| Request load | `0x41DB37` | `0x41DBA1` |

Mode 2 sets both enables at `0x4D041C` and `0x4D041E` in the replay. With ready byte `0x4D0627 = 1` and the other gates satisfied, the statistics handler checks the mode. Compensation dispatch sees `0x5045C4 = 1`, calls the generator and returns before the generic gain path. In FW.033 the direct calls at `0x41E764` and `0x41E5F9` enter generation and load respectively. FW.120 moves both calls by `+0x6A`. The RGB copies start at `0xC25040`, `0xC25840` and `0xC26040`, separate from the static panel RAM. The load request writes `0xC25040 >> 5` to `0x67902F24` and sets bit 0 at `0x67902F22`. Hardware consumption remains unverified.

The [export records](../research/msi_boost/exports.json) cover four fresh full runs with [decompiler revision 17fd102](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/commit/17fd1022fb65161a68454063f5d952a29fa27111), including input and output hashes, commands, exit codes and 11 direct calls per build checked against the instructions and `xrefs.json`. Each run exported **5,774/5,774** discovered entries. Within each build, adding the preset preserved function addresses, direct calls, jump tables and indirect call candidates. There were 35,842 direct sites in FW.033 and 35,844 in FW.120. Each had 192 jump tables, 387 indirect sites and 777 functions with decompiler warnings. Counts do not establish reachability.

The [FW.033 preset](../tools/aeon-decompiler/presets/symbols_msi_273qp_x24_033.json) and [FW.120 preset](../tools/aeon-decompiler/presets/symbols_msi_273qp_x24_120.json) each supply 57 inferred names and 35 prototypes. All matched the emitted declarations. The replay calls 29 numeric helpers in each binary on known operands, including double-precision power and unordered comparisons, plus the integer interpolator. These tests check selected values and register conventions. The names are research annotations. Address shifts differ by routine group, so use the matching preset only.

## Knee Ratio with two zero fields

**中文结论**　保留 HDR10 标识，母版峰值和 MaxCLL 同时为零时，联想 V10 Auto 和微星 X24 都进入第三条曲线 Knee Ratio。两边的目标分别对齐到 420 和 1010 后，两组各 12 对控制点全部吻合。这里验证了高光映射。联想是否具备微星的动态补偿、面板能发出多少光，仍需独立验证。

The [V10 tests](hdr-auto-fix.md#hdr10-maxlum-and-hard-clip) previously reported `other` when neither Hard Clip nor Compress ran. The [cross-monitor replay](../research/verify_hdr10_knee.py) observes a third generator. Its diagnostic text names the knee ratio. The knee marks where the highlights start to bend away from the straight line.

Keep the HDR10 marker and change only the mastering peak and MaxCLL. Both X24 builds gave identical Peak 1000 and Boost points for each pair of inputs, with no calibration record. The endpoint remained (10000, 1010). The [36 curves](../research/msi_boost/knee.csv) include the extra calibration, TB400 and Lenovo controls.

| Mastering peak | MaxCLL | Generator | Selected points (input → output) |
| ---: | ---: | --- | --- |
| 4000 | 1000 | Hard Clip | 1010 → 1010, 10000 → 1010 |
| 4000 | 2400 | Compress | 1790 → 954, 2400 → 979 |
| 4000 | 4000 | Compress | 2796 → 954, 4000 → 979 |
| 4000 | 0 | Compress | Same 12 pairs as 4000 / 4000 |
| 1000 | 4000 | Hard Clip | Same 12 pairs as 4000 / 1000 |
| 0 | 2400 | Compress | Same 12 pairs as 4000 / 2400 |
| 0 | 0 | Knee Ratio | 909 → 909, 2190 → 981, 3876 → 994 |

With one positive field, that field supplied the peak in the tested MSI cases. With two, the smaller value applied, subject to the reference floor. With two zeros, the numeric helper still returned 1010. The configuration flags selected the knee path. The replay checks the actual call, its three register arguments, the two 24-byte copies into X and Y and points 1–11 in the controller buffer. A comparison against MaxCLL alone misses this case.

| Runtime call → destination | X24 FW.033 | X24 FW.120 | Lenovo V10 |
| --- | --- | --- | --- |
| Ratio percentage | `0x3C337E → 0x2DED9B` | `0x3C33FC → 0x2DED9B` | `0x37D4E4 → 0x294C7F` |
| Knee generator | `0x3F47EE → 0x3F3C33` | `0x3F4858 → 0x3F3C9D` | `0x3AAA99 → 0x3A9ED1` |
| X / Y buffers | `0x5C7D68 / 0x5C7D80` | `0x5C7D68 / 0x5C7D80` | `0x578708 / 0x578720` |

The 51 bytes of the **percentage helper** match across all three runtimes. Calling each copy on every integer target T from 0 through 10000 gave `75 + floor((clamp(T, 400, 1000) − 400) / 40)`. The generator receives the target, the upper input coordinate 10000 and this percentage.

| Test with both fields zero | T | Percent | Knee | Agreement |
| --- | ---: | ---: | --- | --- |
| V10 Auto default vs X24 Boost with synthetic record | 420 | 75 | 315 → 315 | 12/12 pairs |
| V10 Auto with descriptor A changed in emulator RAM vs X24 Peak and Boost defaults | 1010 | 90 | 909 → 909 | 12/12 pairs |
| X24 TB400 without a record | 417 | 75 | 312 → 312 | Both MSI builds |

## Boost history and gain writes

**中文结论**　黑场和统计未就绪都不请求新表。非零画面之后连续两次给出全零统计，固件保留历史表，另向三个地址依次写入 1612 和 1594。恢复画面后，整张表与连续两次非零输入一致。寄存器实际保持多久、是否影响显示，还没有实机证据。

The [history replay](../research/verify_msi_history.py) starts a fresh CPU for each sequence. The [84 ordered updates](../research/msi_boost/history.csv) cover both builds. This sequence uses Boost, mastering peak 4000, MaxCLL 1000, no calibration record and the original step byte. Each row retains the previous state.

| Mean / peak | Ready | LUT request | Buffer at 512 | Value sent to each gain address |
| --- | ---: | --- | ---: | ---: |
| 64 / 160 | 1 | Yes | 8194 | — |
| 0 / 0 | 0 | No | 8194 | — |
| 0 / 0 | 1 | No | 8194 | 1612 |
| 0 / 0 | 1 | No | 8194 | 1594 |
| 64 / 160 | 1 | Yes | 8196 | — |
| 0 / 255 | 1 | No | 8196 | 1612 |

With ready clear, the handler returned before generation. With ready set and zero mean, the generator updated each float at `0x2D9248 / 0x2D924C / 0x2D9250` using `(247 × x + 8) / 255`, with single-precision rounding after each operation. It scaled the last float by 1024 and truncated it. With window mask 1, base offset 0 and scale 1024, the simulated writes to `0x24800028 / 0x2480002A / 0x2480002C` all carried that value. The (0, 255) input is a synthetic control.

The 2048-byte history and 6144-byte RGB buffer stayed unchanged across the gap. On resumption both matched a separate run of two consecutive nonzero updates. No write to those three gain addresses occurred on that resumed update. The peripheral stubs do not model whether previous writes remain active. Peak 1000 produced neither these writes nor a Boost load in the controls.

FW.033 calls `0x3843EC` at `0x41E399`. FW.120 calls `0x38441C` at `0x41E403`. Both jump to `0x2E1194`. The original caller pseudo-C omitted one argument. Instructions copy r4 into r5 and r6. A temporary four-argument prototype recovered the window and three equal values. The three calls at `0x2E123E / 0x2E124F / 0x2E1260` reach `0x38BDFA` or `0x38BE2A` respectively.

### Changing just one statistics byte

Keep 15 cells at (64, 160) and change only the last cell. The diagnostic rows disable smoothing in emulator RAM. The normal rows start from a fresh CPU with the firmware's step byte at 1. These are code values at index 512.

| Last cell | Mean | Diagnostic target | Normal sequence |
| --- | ---: | ---: | --- |
| (59, 255) / (60, 255) / (61, 255) | 63.6875 / 63.75 / 63.8125 | 8199 / 12940 / 8199 | Six updates at 60, then 61, then 60 end at **8204 → 8199 → 8201** |
| (64, 254) / (64, 255) | 64 | 12943 / 8199 | Eight updates at 254, one at 255 and two at 254 end at **8208 → 8199 → 8201 → 8203** |

At peak 255 and weight zero, W is 100 times the mean divided by 255. At mean 63.75 the quarter-step search reaches W = 25 exactly. Gain g stays at 1 and h is about 1.58. Either neighboring sample selects s below W, triggering the gain fallback. **Model only:** for positive integer means up to each peak, 217 means at peak 254 gave a target above 8199. At peak 255 only 51, 102, 153, 204 and 255 did. Real statistics can have fractional means.

Holding the peak at 160 and increasing the mean through 12, 16, 32 and 64 gave targets 8199, 9097, 12463 and 13085. At mean 64, equal cells, two blocks of 8 and 120, and alternating 8 and 120 produced identical tables. The unsmoothed (64, 160) curve reached 16383 at index 641, also the scaled peak. At (64, 200) it reached 16383 at 1023. Whether actual pixels occupy the flat part is unknown.

## What to measure on a monitor

- **Brightness and detail.** [DisplayNinja](https://www.displayninja.com/msi-mag-272qp-qd-oled-x50-review/) measured 140 nits in Peak and 322 in Boost for one sunlight scene on MAG 272QP X50 FW.011, but 863 and 845 for a small flash. [KitGuru](https://www.kitguru.net/peripherals/monitors/dominic-moass/msi-mag-272qp-qd-oled-x50-review-500hz-qd-oled/all/1/) found brighter large scenes. [PC Monitors](https://forum.pcmonitors.info/topic/msi-mag-272qp-qd-oled-x50-review/) found highlight detail difficult to retain. The [scaler survey](https://github.com/SergeyZh/mpg-341cqpx-qd-oled-re/blob/main/docs/msi-oled-scaler-research.md) identifies different controllers for the X50 and the 273QP X24. Compare gray ramps at fixed window sizes and record light output across the ramp.
- **Transitions.** [TechSpot](https://www.techspot.com/review/3009-msi-mag=272qp-x50-500hz/) observed a dip and recovery while enlarging a bright window on the X50. [X24 users](https://www.reddit.com/r/MSI_Gaming/comments/1qhkecf/msi_273qp_x24_new_firmware/) also reported fluctuations. Hold a central patch and refresh rate fixed, disable VRR and vary a peripheral highlight. Repeat in TB400, Peak and Boost, then vary the black interval. Log both directions. The synthetic update count cannot be converted to seconds without measuring cadence.
- **Calibration.** [X24 reports](https://www.reddit.com/r/Monitors/comments/1rh1ifb/msi_mag_273qp_qdoled_x24_got_brighter_after/) include visible patterns above 2000 and [different thresholds by mode and window](https://www.reddit.com/r/MSI_Gaming/comments/1yz8yt0/msi_273qp_x24_oled_calibration/). Compression and Knee Ratio can keep high inputs distinct with the same endpoint. Identical curve points alone cannot explain a mode difference. Capture the actual HDR10 fields and measure luminance independently. [Microsoft](https://support.microsoft.com/en-us/windows/hardware/display-graphics/calibrate-your-hdr-display-using-the-windows-hdr-calibration-app) warns that post-processing affects the test. [DXGI metadata](https://learn.microsoft.com/en-us/windows/win32/api/dxgi1_5/nf-dxgi1_5-idxgiswapchain4-sethdrmetadata) may not reach the display. The slider does not establish what the monitor received or emitted.

The [follow-up export record](../research/msi_boost/followup_exports.json) covers 15 targeted native runs at [f50f70b](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/commit/f50f70b48e94d9252bc97fe21e72e451101493ff). Each used a fresh directory and `--only` with `--strict`. All requested entries exported. The record includes hashes, commands, temporary prototype changes, 34 direct calls checked against disassembly and discovery xrefs, and two direct jumps.

## Reproduce offline

Use Python 3.12 with assertions enabled from the repository root. Download the [official FW.033 and FW.120 ZIP](https://download.msi.com/archive/frm_exe/monitor/MAG_273QP_QD-OLED-X24-Firmware_v033_v120.zip) and pass its path to the script. It rebuilds V10 in memory and reads the two BIN members directly from the ZIP.

```powershell
$zip = "$HOME/Downloads/MAG_273QP_QD-OLED-X24-Firmware_v033_v120.zip"
python research/verify_mst9u6_lut.py $zip
```

The output `work/mst9u6/mst9u6_lut.csv` contains all 1,024 input codes, four RGB results and both red-only controls.

The [mode replay](../research/verify_msi_boost.py) uses the same ZIP, the matching presets and the bundled emulator. It can run independently of the native decompiler. Compare the two output files with [the recorded rows](../research/msi_boost) in order. A zero in `synthetic_record` means no record. The `submitted` flag reports an additional Boost load request.

```powershell
python research/verify_msi_boost.py $zip
# Expected totals in work/msi-boost/ are 24 HDR10 rows and 56 Boost rows.
python research/verify_hdr10_knee.py $zip
python research/verify_msi_history.py $zip
# Additional outputs in the same directory: knee.csv (36 rows) and history.csv (84).
```

The knee test also rebuilds Lenovo V10 in memory. Mode 0 means Auto on V10 and TB400 on MSI. A V10 target of 1010 marks an in-memory descriptor control. In the history file, `buffer512` is a RAM value even when `submitted` is 0. The two hashes cover all 2048 history bytes and all 6144 RGB bytes. Only the diagnostic sequence sets the Boost step to zero.

For full exports, configure the [native runtime](../tools/aeon-decompiler/README.md) and use fresh output directories. The first command below writes both decoded runtimes and the symbol-free exports. The loop adds the version-specific prototypes without importing Lenovo RAM ranges.

```powershell
python research/verify_mst9u6_lut.py $zip --decompile
if ($LASTEXITCODE) { throw "Static replay or export failed" }
$dec = "tools/aeon-decompiler"
foreach ($fw in "033", "120") {
    $preset = "$dec/presets/symbols_msi_273qp_x24_$fw.json"
    python "$dec/aeon_export.py" -i "work/mst9u6/$fw.rt" -o "work/msi-boost/typed$fw" --base 0x200000 --symbols $preset --strict --workers 6 --timeout 30
    if ($LASTEXITCODE) { throw "MSI FW.$fw export failed" }
}
```

**Earlier baseline.** With [tool revision f7e5ad5](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/commit/f7e5ad5376cfa97d80629be4ac956d0fddef2074), strict export succeeded for 5,774 of 5,774 discovered entries in each MSI runtime, without a symbol file or Lenovo extra RAM ranges. The Lenovo reference exported 5,981 of 5,981 entries without symbols. These counts measure export completion. Function discovery and inferred signatures remain heuristic. Inspect `033/xrefs.json` and `120/xrefs.json` under the output directory for the setter's `call_sites`.

## OLED menu leads

Both MSI runtimes contain the following ASCII strings. The addresses point to text. For these protection strings, menu availability, callbacks, protection behavior and equivalent Lenovo features remain unverified.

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
