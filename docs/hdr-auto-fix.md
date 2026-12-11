# HDR Auto fix: research record

[Back to the repair README](../README.md) · [Archived scripts](../archive/hdr-auto/README.md) · [V7 selectable release](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/hdrauto-v7) · [V6 release](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/hdrauto-v6)

The HDR Auto picture mode showed a yellow cast on HDR content, and the highlights of PQ content looked compressed. This record covers the investigation of both, the firmware changes that fix the colour cast, the gamma curve that changes the highlights, and what was and was not verified. All addresses are AEON runtime addresses in the image loaded at `0x200000`.

## Changes in the released firmware

The released image, `firmware-v6.bin` (SHA-256 `d6c0c57b2e11cbbbf89a8a8e104c59294b1c8cf4b995860d221d7c5de45d96e0`), contains four groups of changes to the factory firmware.

| Change | Location | Factory behaviour | Released behaviour |
| --- | --- | --- | --- |
| Timed dimming and HDR Auto panel profile | `0x38190F`, `0x380D3F` | See [dual-v1.0.1](technical.md#repair-design) | Unchanged from dual-v1.0.1 |
| Highlight gamma curve | Seven fallback tables at Flash `0x431F7` to `0x43984`; branch at `0x2935B9` | Uses the factory calibration record when it is valid | Always loads the fallback tables, which now hold the new curve |
| HDR Auto white point in the colour-space table | `0x25D156`, `0x25D15A` (Flash `0x9D1D6`, `0x9D1DA`) | x, y = 0.3150, 0.3350 | x, y = 0.3265, 0.3310, the HDR Game value |
| HDR Auto colour path | Call at `0x2956CE` | Calls the picture-mode test at `0x389D58` | Calls `0x29D4BC`, which returns 1, so HDR Auto takes the HDR Game path |

Compared with dual-v1.0.1, six 4 KiB sectors differ: `0x10000`, `0x43000`, `0x9D000`, `0xD0000`, `0xD1000`, and `0x1D0000`. From the factory firmware, `0x145000` is added for the dual patch, which gives seven sectors.

Two colour-temperature instructions, at `0x3ABB60` and `0x293174`, were patched in an intermediate build to force neutral colour-temperature gain and colour-space mapping. They are at their factory bytes in the release. `verify_v3_revert.py` shows that neither instruction runs inside the HDR colour configuration routine and that neither function reads the picture mode, so removing them leaves HDR Auto equal to HDR Game.

## Root cause of the HDR Auto yellow cast

The HDR colour configuration routine at `0x295284` has two paths, selected at `0x2956D2` by the value returned from `0x389D58`.

- **Picture modes 1 to 3** (HDR Photo, HDR Movie, HDR Game) take the white-point path. The test computes `mode - 1` and returns 1 when the result is 0, 1, or 2.
- **Picture mode 0** (HDR Auto) underflows in that subtraction, so the test returns 0 and HDR Auto takes the panel-table path. This path copies the factory calibration record and builds per-gray-level RGB tables from it, which carries the panel's native warm white point.
- **A second source of warmth** is the colour-space table for mode 0 at `0x25D138`, whose white point is 0.3150, 0.3350. The table for modes 1 to 3 at `0x25D15E` holds 0.3265, 0.3310. The primaries in both tables are identical.

The panel-table path only runs when the calibration record passes its checksum, which is the case on the monitor that was tested. Correcting the table alone therefore left the cast unchanged. The release corrects both: the table entry and the branch.

Running the routine in the emulator for all four modes and comparing each with HDR Game gives:

| Firmware | HDR Auto versus HDR Game | HDR Photo, HDR Movie versus HDR Game |
| --- | --- | --- |
| Factory | 930 bytes of output differ | Identical |
| White point table corrected only | 12 bytes differ: the white point in the panel gamut table | Identical |
| Released firmware | Identical, including the commands sent to the panel | Identical |

The 12 remaining bytes in the second row are the white point in the panel gamut table at `0x26D290`: 0.315, 0.335 for HDR Auto against 0.3265, 0.331 for HDR Game. The table correction removes them.

## Gamma replacement, tested end to end

The earlier gamma tests called the calibration reader and the LUT builder separately. The test in `verify_gamma_e2e.py` instead starts at the firmware's own gamma entry points, runs everything natively, and replaces only hardware I/O. It then reads back the 1024 values per channel written to the panel LUT RAM at `0xC23840`.

| Entry point | Used by | Calibration record | Factory firmware writes | Released firmware writes |
| --- | --- | --- | --- | --- |
| `0x37D200` | Dolby Vision | Valid | Factory calibration record | New curve |
| `0x37D200` | Dolby Vision | Bad checksum or absent | Fallback tables | New curve |
| `0x37EE40`, calling `0x293655` at `0x37EE5B` | HDR Auto | Valid, bad checksum, or absent | As above | New curve |
| `0x2936A5` | Third loader | Valid, bad checksum, or absent | As above | New curve |

- **The new curve is written in every tested combination**, and all three channels are identical.
- **Panel configuration does not matter.** With panel configuration 3 or 4 the factory firmware uses two other fallback tables; the released firmware writes the new curve in those cases as well.
- **The fixed preset tables of HDR Photo, HDR Movie, HDR Game, and TB400 are byte-identical to the factory firmware.** These modes never read the calibration record.
- **The content of the factory calibration record could not be read**, so the difference between the new curve and what the tested monitor showed with the factory firmware is unknown.

### How the calibration reader is used

A byte-by-byte scan finds three call sites for the calibration reader at `0x293576`:

| Call site | Consumer | Effect of forcing the fallback |
| --- | --- | --- |
| `0x293665` | Gamma loader `0x293655` | Loads the new curve. This is the intended effect. |
| `0x29361C` | HDR Auto alternate branch at `0x37F121` | Uses the second LUT RAM region at 0xC25040 when its write mask is nonzero |
| `0x2935F1` | Panel-table path of the HDR colour configuration routine | Not reached in the released firmware, because HDR Auto now takes the white-point path |

The third row matters for builds that contain the gamma change without the branch change: in those builds, forcing the fallback also replaces the calibration data that HDR Auto uses for its panel tables.

## The highlight gamma curve

The curve follows the knee and Hermite shoulder of the ITU-R BT.2390 EETF. Input codes 0 to 768 are a straight line with output = 16 × input, identical to the factory fallback table. Codes 768 to 1023 form a cubic Hermite segment that starts with slope 16 and ends with slope 0 at 16380. The factory fallback table ends at 16368, so the maximum output is the same to within 12 of 16383 counts.

| Input code | Factory fallback table | New curve |
| --- | ---: | ---: |
| 256 | 4096 | 4096 |
| 512 | 8192 | 8192 |
| 768 | 12288 | 12288 |
| 896 | 14336 | 14856 |
| 960 | 15360 | 15940 |
| 1023 | 16368 | 16380 |

Because the segment keeps the factory slope at its start and reaches the same end point with zero slope, it lies above the factory table between those two points. The curve therefore does not raise the peak. It redistributes the available output levels inside the top quarter of the input range.

| Input codes | Output step per code, factory | Output step per code, new curve | Distinct levels on an 8-bit panel, factory → new | Distinct levels on a 10-bit panel, factory → new |
| --- | ---: | ---: | ---: | ---: |
| 768–896 | 16 | 16 to 22 | 33 → 41 | 129 → 129 |
| 896–960 | 16 | 18 to 19, then falling | 17 → 18 | 65 → 63 |
| 960–1023 | 16 | 8 falling to 0 | 16 → 7 | 64 → 28 |

- **Codes 768 to about 944 get more separation.** Highlight detail that falls in this range is spread over more panel levels.
- **Codes above about 944 get less.** The last four codes share one output value, and the panel's bit depth decides how visible this is.
- **The curve cannot separate values that were already equal before the LUT.** Where the firmware's HDR luminance mapping places highlights in the input range was not located.

## Limits of these results

- **The LUT enable bit was set by hand.** The LUT builder at `0x29CE18` writes values only when bit 0 of the per-window flag at `0x564C4C + 0xAC × window + 0x2A` is set. Otherwise the whole flow clears the LUT RAM and writes no values, in the factory firmware and in the release alike. The gamma entry points do not set this bit. The code that does, at `0x2F60CA`, is reached through a branch table and could not be executed in the emulator. If the bit is clear on a real monitor, neither the factory gamma tables nor the new curve takes effect.
- **The released EXE has not been run on a monitor.** The white-point and branch changes were confirmed on one physical monitor in the build that preceded the release. The release differs from that build only by the two colour-temperature instructions at factory bytes.
- **The calibration record on the tested monitor was modelled with test data.** Its validity follows from the branch that the monitor was observed to take. Its contents are unknown.
- **Two functions were not executed.** The multi-table loader at `0x2938C0` depends on boot-time state that the emulator does not reproduce, so it was only read. The colour configuration routine stops in the emulator at `0x348627` with a memory access error for every firmware and mode, so code after that point was not compared.
- **Call sites must be scanned byte by byte.** Scanning at two-byte steps missed instructions at odd addresses, including the gamma loader's call at `0x293665`.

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
| HDR Auto panel-native white-point description | x, y = 0.3265, 0.3310 | D65 values x, y = 0.3127, 0.3290 at `0x25D156` and `0x25D15A` |
| Seven fallback gamma tables | Highlight shoulder curve | Each table restored independently to its own factory bytes |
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

- `verify_v7.py` passes structural checks, the native boot inflater, anti-dimming and mode switching, forced fallback with valid/bad/absent calibration, Dolby Vision and HDR Auto dispatch, calibration-independent HDR Auto colour output, and factory colour-temperature gain behaviour.
- `verify_gamma_v7_e2e.py` starts at the real firmware entry points and checks every one of the 1,024 entries in all three channels. V7 writes the default linear table for every calibration state. Panel configurations 3 and 4 select the same tables and final LUT output as the factory fallback path. V6 is retained as a highlight-shoulder control.
- `verify_flash_select.py` passes all 36 source × target × check/apply simulations using the production `run_session` audit, erase, program, and readback implementation. It also passes V6 → V7 → dual → V7 → dual → V7 and rejects an unknown source without a write.
- The Python 3.12 packaged EXE passes both target self-tests and all 18 source/target `--verify-reference` combinations. Version and bundled license resource checks pass.

Recorded reports are `verification-v7-report.json`, `verification-v7-gamma-e2e.json`, and `verification-flash-select.json` under [archive/hdr-auto](../archive/hdr-auto/).

| Deliverable | SHA-256 |
| --- | --- |
| `Lenovo-27UD10-HDR-Select-V7.exe` | `c75a6714508978803c34fac5e614b4da9570e505396bb717402add729a1ec75a` |
| Original dual-v1.0.1 target | `3ddc94372232237d466ed7c3fd57b6e36434af39ef1a95662ee50ccc8cd15ae6` |
| `firmware-v7.bin` | `d2d88198a2f9a05f6cb7b5a441f15ca9fe0d35136411ffcd13d5d495f5071799` |

**Validation boundary:** neither V7 nor the selectable EXE has been flashed to a physical monitor. The results above are source reproducibility, firmware emulation, in-memory SPI Flash, and packaged-offline-check results, not hardware or colorimeter validation.
