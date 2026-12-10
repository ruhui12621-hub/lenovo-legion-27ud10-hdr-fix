# HDR Auto fix: build, flash, and verification scripts

[Back to the repair README](../README.md) · [Research record for this work](../docs/hdr-auto-fix.md)

This directory holds the source for the current selectable Windows updater, `Lenovo-27UD10-HDR-Select-V7.exe`, the earlier V6 updater, and the emulator tests behind them. Run every script from this directory with 64-bit CPython 3.12:

```powershell
Set-Location .\gamma_patch
py -3.12 build.py
```

The scripts resolve the repository root from their own location, so the checkout can live anywhere. The only binary input is the [original 8 MiB firmware](../research/reference/README.md) plus `new_table.bin`, the 320-byte compressed gamma table.

Script names keep the internal build numbers that were used while the fix was developed (`v3`, `v4`, `v5`). The released firmware outputs are `build_v6.py` and `build_v7.py`; the selectable updater also embeds the original dual-v1.0.1 image without changing it. [What the released firmware changes](../docs/hdr-auto-fix.md#changes-in-the-released-firmware)

## Build the released firmware

Run these in order. Each step reads the output of the previous one and writes `firmware-<name>.bin` in this directory. The `.bin` files are ignored by Git and are rebuilt from the original firmware.

| Step | Script | Output |
| --- | --- | --- |
| 1 | `curve.py` (imported) | Generates the highlight gamma curve and `new_table.bin` |
| 2 | `build.py` | `firmware-gamma-v2.bin`: replaces the seven fallback gamma tables and forces the fallback path |
| 3 | `build_v3.py` | `firmware-v3.bin`: adds two colour-temperature instructions that the release later returns to factory bytes |
| 4 | `build_v4.py` | `firmware-v4.bin`: sets the HDR Auto white point to the HDR Game value |
| 5 | `build_v5.py` | `firmware-v5.bin`: routes HDR Auto through the HDR Game colour path |
| 6 | `build_v6.py` | `firmware-v6.bin`: steps 2, 4, and 5 only, with both step 3 instructions at factory bytes |
| 7 | `build_v7.py` | `firmware-v7.bin`: starts from the verified V6 build, sets HDR Auto's white-point values to D65, and restores each of the seven fallback gamma tables from its own factory bytes |

`reencode.py` performs the equal-length local DEFLATE rewrite used for patches inside the compressed region. `build_v6.py` recomputes both MStar CRC32 values. V7 retains V6's compressed code and forced-fallback/colour-path instructions; it changes only the two D65 floats, seven factory tables, and required checksum fields.

Expected results:

- `firmware-v6.bin`: `d6c0c57b2e11cbbbf89a8a8e104c59294b1c8cf4b995860d221d7c5de45d96e0`
- `firmware-v7.bin`: `d2d88198a2f9a05f6cb7b5a441f15ca9fe0d35136411ffcd13d5d495f5071799`
- Original dual-v1.0.1 target: `3ddc94372232237d466ed7c3fd57b6e36434af39ef1a95662ee50ccc8cd15ae6`

## Flash plans and the Windows EXE

### Current selectable updater

| Script | Purpose |
| --- | --- |
| `gen_flash_select.py` | Rebuilds factory, dimming-only, dual, Gamma V2, V3, V4, V5, V6, and V7; verifies the released hashes; computes every source → dual/V7 write plan; and generates `flash_select.py` |
| `flash_select.py` | Generated exact source fingerprints, 23 audit sectors, and independent guarded write orders for both targets, including V6 and cross-target switching |
| `launch_select.py` | Menu-driven console updater: option 1 is unchanged dual-v1.0.1 and option 2 is V7. Nothing is written until the exact source audit passes and `APPLY` is entered |
| `build_exe_select.py` | Uses Python 3.12 and PyInstaller 6.22.3 to bundle both complete firmware images and third-party notices into `dist/Lenovo-27UD10-HDR-Select-V7.exe` |

Run `launch_select.py --self-test` to check both bundled targets without hardware. Use `--target dual --verify-reference <image.bin>` or `--target v7 --verify-reference <image.bin>` to verify an offline build from any supported exact 8 MiB source image. The packaged EXE supports the same commands plus `--version` and `--licenses`.

### V6 updater retained for the record

| Script | Purpose |
| --- | --- |
| `gen_flash_v6.py` | Compares `firmware-v6.bin` with every source supported by the V6-only updater and writes `flash_v6.py` |
| `flash_v6.py` | Generated V6 source and write table |
| `launch_v6.py` | V6-only console updater |
| `build_exe_v6.py` | Builds the retained `dist/Lenovo-27UD10-HDRAuto-Fix-V6.exe` |

## Verification scripts

| Script | Checks |
| --- | --- |
| `verify_v7.py` | Full V7 structural and runtime checks: D65 values, seven individual factory tables, retained V6 branches, native inflater, anti-dimming, mode dispatch, calibration independence, and factory colour-temperature behaviour |
| `verify_gamma_v7_e2e.py` | Executes V7's real gamma entry points and compares every point of all three output channels; verifies linear default output and exact factory panel-configuration fallback behaviour |
| `verify_flash_select.py` | Runs all 36 source × target × check/apply cases through the production flash session against an in-memory SPI Flash, then tests repeated cross-flashing and unknown-source rejection |
| `verify_v6.py` | Full check of `firmware-v6.bin`: structure, the firmware's own boot-time inflater, the anti-dimming and profile patches, the gamma tables, and the Dolby Vision and HDR Auto dispatch |
| `verify_v3_revert.py` | Confirms that the two colour-temperature instructions are back at factory bytes and that the HDR Auto result is unchanged |
| `verify_gamma_e2e.py` | Runs the firmware's gamma entry points natively in the emulator and reads back the 1024-entry tables written to the panel LUT RAM |
| `test_modes.py` | Compares the HDR colour configuration of HDR Auto, Photo, Movie, and Game |
| `test_v5_alone.py` | Compares the released firmware with the same firmware minus the white point correction |
| `verify_v5.py`, `verify_v3.py`, `verify_v3_full.py`, `verify_all.py` | Earlier checks, kept for the record |

`gamma_e2e.py`, `diff_mode.py`, and `display_update.py` are the execution harnesses these scripts use. `gamma_e2e.py` extends the bundled AEON emulator with the `addc` and `subb` instructions so the firmware's floating-point library can run unmodified.

Recorded outputs for V7 are `verification-v7-report.json`, `verification-v7-gamma-e2e.json`, and `verification-flash-select.json`. Earlier recorded outputs include `verification-v6-report.json`, `verification-gamma-e2e.json`, `verify_gamma_e2e.out.txt`, `test_modes.out.txt`, `test_v5_alone.out.txt`, and `verify_v3_revert.out.txt`. `verification-report.json` and `flash-plan-verification.json` belong to the gamma-only build and are kept for the record.

## Exploration scripts

The remaining scripts trace individual functions while the root cause was being located: `trace_*.py`, `analyze_*.py`, `probe_*.py`, `gamma_xref*.py`, `gamma_entries.py`, `gamma_ctx.py`, `gamma_flag*.py`, `gamma_aligned.py`, `gamma_matrix_probe.py`, `du_*.py`, `diff_full.py`, `sweep_inputs.py`, and `full_flow.py`. They are not part of the build.

Two kinds of script need hardware or data that is not in the repository. `read_isp.py` reads the monitor over ISP. `check_live_baseline.py` and `flash_plan.py` read `live_prefix.bin`, a read-only dump of the first 1.9 MiB of one monitor's Flash, which is not published.

`README-gamma-v2.zh-CN.md` is the original Chinese delivery note for the gamma-only build.

[Limitations of the emulator results](../docs/hdr-auto-fix.md#limits-of-these-results)
