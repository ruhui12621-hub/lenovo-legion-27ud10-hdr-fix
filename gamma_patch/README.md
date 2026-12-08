# HDR Auto fix: build, flash, and verification scripts

[Back to the repair README](../README.md) · [Research record for this work](../docs/hdr-auto-fix.md)

This directory holds the source for the current Windows updater, `Lenovo-27UD10-HDRAuto-Fix-V6.exe`, and the emulator tests behind it. Run every script from this directory with 64-bit CPython 3.12:

```powershell
Set-Location .\gamma_patch
py -3.12 build.py
```

The scripts resolve the repository root from their own location, so the checkout can live anywhere. The only binary input is the [original 8 MiB firmware](../research/reference/README.md) plus `new_table.bin`, the 320-byte compressed gamma table.

Script names keep the internal build numbers that were used while the fix was developed (`v3`, `v4`, `v5`). Only the output of `build_v6.py` is released. [What the released firmware changes](../docs/hdr-auto-fix.md#changes-in-the-released-firmware)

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

`reencode.py` performs the equal-length local DEFLATE rewrite used for patches inside the compressed region. `build_v6.py` recomputes both MStar CRC32 values.

Expected result: `firmware-v6.bin` with SHA-256 `d6c0c57b2e11cbbbf89a8a8e104c59294b1c8cf4b995860d221d7c5de45d96e0`.

## Flash plans and the Windows EXE

| Script | Purpose |
| --- | --- |
| `gen_flash_v6.py` | Compares `firmware-v6.bin` with every supported source image and writes `flash_v6.py` |
| `flash_v6.py` | Generated table of the sectors to erase and the bytes to program for each source image |
| `launch_v6.py` | Console updater: read-only audit, `APPLY` confirmation, sector erase, program, readback |
| `build_exe_v6.py` | Packs `launch_v6.py`, the firmware, and `new_table.bin` with PyInstaller into `dist/Lenovo-27UD10-HDRAuto-Fix-V6.exe` |

`launch_v6.py --self-test` runs the updater's built-in checks without hardware. `launch_v6.py --verify-reference <image.bin>` performs the read-only audit against a file instead of a monitor.

## Verification scripts

| Script | Checks |
| --- | --- |
| `verify_v6.py` | Full check of `firmware-v6.bin`: structure, the firmware's own boot-time inflater, the anti-dimming and profile patches, the gamma tables, and the Dolby Vision and HDR Auto dispatch |
| `verify_v3_revert.py` | Confirms that the two colour-temperature instructions are back at factory bytes and that the HDR Auto result is unchanged |
| `verify_gamma_e2e.py` | Runs the firmware's gamma entry points natively in the emulator and reads back the 1024-entry tables written to the panel LUT RAM |
| `test_modes.py` | Compares the HDR colour configuration of HDR Auto, Photo, Movie, and Game |
| `test_v5_alone.py` | Compares the released firmware with the same firmware minus the white point correction |
| `verify_v5.py`, `verify_v3.py`, `verify_v3_full.py`, `verify_all.py` | Earlier checks, kept for the record |

`gamma_e2e.py`, `diff_mode.py`, and `display_update.py` are the execution harnesses these scripts use. `gamma_e2e.py` extends the bundled AEON emulator with the `addc` and `subb` instructions so the firmware's floating-point library can run unmodified.

Recorded outputs: `verification-v6-report.json`, `verification-gamma-e2e.json`, `verify_gamma_e2e.out.txt`, `test_modes.out.txt`, `test_v5_alone.out.txt`, and `verify_v3_revert.out.txt`. `verification-report.json` and `flash-plan-verification.json` belong to the gamma-only build and are kept for the record.

## Exploration scripts

The remaining scripts trace individual functions while the root cause was being located: `trace_*.py`, `analyze_*.py`, `probe_*.py`, `gamma_xref*.py`, `gamma_entries.py`, `gamma_ctx.py`, `gamma_flag*.py`, `gamma_aligned.py`, `gamma_matrix_probe.py`, `du_*.py`, `diff_full.py`, `sweep_inputs.py`, and `full_flow.py`. They are not part of the build.

Two kinds of script need hardware or data that is not in the repository. `read_isp.py` reads the monitor over ISP. `check_live_baseline.py` and `flash_plan.py` read `live_prefix.bin`, a read-only dump of the first 1.9 MiB of one monitor's Flash, which is not published.

`README-gamma-v2.zh-CN.md` is the original Chinese delivery note for the gamma-only build.

[Limitations of the emulator results](../docs/hdr-auto-fix.md#limits-of-these-results)
