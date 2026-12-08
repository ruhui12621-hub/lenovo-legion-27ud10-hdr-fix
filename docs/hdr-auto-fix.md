# HDR Auto fix: research record

[Back to the repair README](../README.md) · [Scripts](../gamma_patch/README.md) · [V6 release](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/hdrauto-v6)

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
| `0x29361C` | HDR Auto alternate branch at `0x37F121` | Runs, but writes no gamma values |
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

The updater's self-test and `verify_v6.py` pass on the released build. [Build the EXE from source](build-release.md) uses the same PyInstaller procedure with `gamma_patch/build_exe_v6.py`.
