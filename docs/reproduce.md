# Reproduce the firmware patch and check compatibility

[Task index](../README.md#documentation) · [Build the V11 EXE](build-release.md#build-the-v11-selector) · [Backup files](backup.md) · [ISP and logs](isp.md)

**V11 names the Windows selector.** Its two payloads are Dual v1.0.1 (`--target dual`) and HDR Auto Fix V10 (`--target v10`). This is why the current selector source lives under [`src/v10/`](../src/v10/README.md). The [original V10 EXE](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/hdrauto-v10) predates the full read-only check and newer confirmation guards.

## Reproduce the published images offline

Use Git and 64-bit Python 3.12 with assertions enabled. Start in the parent folder for a new clone. If you already have a clean checkout of `main`, skip the clone and run the Python commands from its root. They use the [bundled reference](../research/reference/README.md). No GPU, display or ISP connection is needed.

### Check a fresh checkout

```powershell
git clone https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix.git
if ($LASTEXITCODE) { throw 'Clone failed' }
Set-Location .\lenovo-legion-27ud10-hdr-fix
python research/verify_dual_audit.py --static-only
if ($LASTEXITCODE) { throw 'Static V10 audit failed' }
```

On a clean tree the audit reconstructs HDR Auto Fix in memory. Omit `--static-only` to add the emulator checks with host decompression. For [factory timer and color tests](../research/README.md#reproduction-scripts), use the relevant research script directly.

### Generate both targets and all sources

The generator writes `src/v10/firmware-*.bin` and regenerates the tracked `flash_select.py`. Use a clean working copy. Keep `archive/`, `src/v8/` and `src/v9/` in place. They supply older builders, calibration data and the SPI model.

```powershell
python src/v10/gen_flash_select.py
if ($LASTEXITCODE) { throw 'Generation failed' }
git diff --exit-code HEAD -- src/v10/flash_select.py
if ($LASTEXITCODE) { throw 'Generated plans differ from the checkout' }
python src/v10/launch_select.py --self-test
if ($LASTEXITCODE) { throw 'Selector self-test failed' }
Get-FileHash -Algorithm SHA256 .\src\v10\firmware-dual-v1.0.1.bin, .\src\v10\firmware-v10.bin
```

Expect 12 source images, 22 transitions between different images and two passing target self-tests. Compare both hashes with [V11 integrity and verification](../README.md#integrity-and-verification). For a saved image, see [offline file checks](backup.md#verify-an-existing-backup).

### Verify switching and failure handling

After generation, run the tests in order. The final test runs the firmware's own inflater and a deliberately broken control. It can take several minutes.

```powershell
foreach ($test in @(
    'research/verify_dimming_auto.py',
    'src/v10/verify_v10.py',
    'src/v10/verify_flash_select.py',
    'src/test_isp_routes.py',
    'src/v10/verify_isp.py',
    'src/v10/test_guards.py'
)) {
    python $test
    if ($LASTEXITCODE) { throw "Failed $test" }
}
python research/verify_dual_audit.py --native-boot --self-test-negative
if ($LASTEXITCODE) { throw 'Native boot or negative control failed' }
```

| Evidence | Scope |
| --- | --- |
| [Dual](../research/verify_dimming_auto.py) and [V10](../src/v10/verify_v10.py) | Image changes, boot and target-specific display behavior in the emulator |
| [Switching](../src/v10/verify_flash_select.py) | 12 sources × 2 targets × check/apply = 48 cases, repeated switching and unknown-source rejection |
| [Display routes](../src/test_isp_routes.py) and [SPI model](../src/v10/verify_isp.py) | Mock driver transactions, reconnects, 48 low-level cases and 13 simulated faults |
| [Guards](../src/v10/test_guards.py) and [audit](../research/verify_dual_audit.py) | Confirmation changes, journal failures, backup tails, native inflation and a broken control |

The [verification workflow](../.github/workflows/verify.yml) runs a smaller suite on push. Its manual Windows job adds the full selector checks and [C++ reader simulation](../tools/test_reader.cpp). Packaging the [published V11 executable](build-release.md#build-the-v11-selector) uses the release tag and pinned Windows toolchain. Physical luminance and white point require [separate measurements](technical.md#v10-measurement-record).

## Check your monitor without writing

1. Check the [supported route](#firmware-and-gpu-compatibility). Disconnect identical displays and close other monitor utilities. Run the [EDID-only check](backup.md#check-the-hdmi-route) on the same connection.
2. Use the [V11 check commands](../README.md#supported-sources-and-switching). `--check` identifies a source. `--check-full` also checks the prefix before you decide whether to update. Both enter ISP and can interrupt the picture.
3. Look for `MATCH` or `CHECK PASSED`. For an error see [exit and journal](isp.md#exit-and-journal). Stop on an unknown fingerprint. Report the failing stage, model, firmware version if available, driver, GPU and physical connection. Redact device identifiers and keep dumps private.

## Firmware and GPU compatibility

| Setup | Scope |
| --- | --- |
| Windows 10/11 x64, direct AMD HDMI, adapter 0 / display 4 | V11 checks and updates. [Recognized sources](../src/v10/flash_select.py) are factory, dimming-only, Dual v1.0.1, Gamma V2 and V3–V10. [Example sector counts](v10-handoff.md#兼容范围与扇区数) |
| Same model with an unknown build | Stop after the check. A new image needs its own [layout, fingerprints, edits and verification](firmware-analysis.md). |
| Different ADL indices, DisplayPort, dock or adapter | Outside the verified Windows route. On hybrid systems identify the GPU driving the connector. |
| Linux i2c-dev | Experimental [source launcher checks](../src/README.md#display-routes) on an explicitly selected bus. Simulated only. No launcher writes. |
| NVIDIA or Intel on Windows | Offline tests are available. No verified live backend. See [driver requirements](isp.md#porting-a-driver). |

The [archived prefix diagnostic](../archive/legacy-patches/read_isp.py) recognizes only factory, dimming-only and Dual v1.0.1. Its results cannot identify later builds.
