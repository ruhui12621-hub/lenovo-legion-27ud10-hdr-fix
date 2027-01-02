# Reproduce the firmware patch and check compatibility

[Task index](../README.md#documentation) · [Build the V12 EXE](build-release.md#build-the-v12-selector) · [Backup files](backup.md) · [ISP and logs](isp.md)

**V12 is the current firmware and Windows selector version.** Its two payloads are Dual v1.0.1 (`--target dual`) and HDR Auto Fix V12 (`--target v12`), under [`src/v12/`](../src/v12/README.md). (The historical V11 selector shipped V10 firmware under [`src/v10/`](../src/v10/README.md).)

## Reproduce the published images offline

Use Git and 64-bit Python 3.12 with assertions enabled. Start in the parent folder for a new clone. If you already have a clean checkout of `main`, skip the clone and run the Python commands from its root. They use the [bundled reference](../research/reference/README.md). No GPU, display or ISP connection is needed.

### Check a fresh checkout

```powershell
git clone https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix.git
if ($LASTEXITCODE) { throw 'Clone failed' }
Set-Location .\lenovo-legion-27ud10-hdr-fix
python research/verify_hdr10_black_level.py
if ($LASTEXITCODE) { throw 'HDR10 black-level audit failed' }
python research/verify_dual_audit.py --static-only
if ($LASTEXITCODE) { throw 'Static V10 audit failed' }
```

On a clean tree both scripts reconstruct V10 and V12 in memory. `verify_hdr10_black_level.py` checks the static `SC_BK1A` tables, eliminated suspects (including the un-stubbed CFD engine), and 5-mode Factory/V10/V12 replay. For [factory timer and color tests](../research/README.md#reproduction-scripts), use the relevant research script directly.

### Generate both targets and all sources

The generator writes `src/v12/firmware-*.bin` and regenerates the tracked `src/v12/flash_select.py`. Use a clean working copy. Keep `archive/`, `src/v8/`, `src/v9/` and `src/v10/` in place. They supply older builders, calibration data and the SPI model.

```powershell
python src/v12/gen_flash_select.py
if ($LASTEXITCODE) { throw 'Generation failed' }
git diff --exit-code HEAD -- src/v12/flash_select.py
if ($LASTEXITCODE) { throw 'Generated plans differ from the checkout' }
python src/v12/launch_select.py --self-test
if ($LASTEXITCODE) { throw 'Selector self-test failed' }
Get-FileHash -Algorithm SHA256 .\src\v12\firmware-dual-v1.0.1.bin, .\src\v12\firmware-v12.bin
```

Expect 13 source images, 24 transitions between different images, 29 audit sectors and two passing target self-tests. Compare both hashes with [V12 integrity and verification](../README.md#integrity-and-verification). For a saved image, see [offline file checks](backup.md#verify-an-existing-backup).

### Verify switching and failure handling

After generation, run the tests in order. Passing `--native-boot` to `verify_v12.py` executes the firmware's own AEON inflater.

```powershell
foreach ($test in @(
    'research/verify_dimming_auto.py',
    'research/verify_hdr10_black_level.py',
    'src/v12/verify_v12.py',
    'src/v12/verify_flash_select.py',
    'src/test_isp_routes.py',
    'src/v12/verify_isp.py',
    'src/v12/test_guards.py'
)) {
    python $test
    if ($LASTEXITCODE) { throw "Failed $test" }
}
python src/v12/verify_v12.py --native-boot
if ($LASTEXITCODE) { throw 'V12 native boot failed' }
```

| Evidence | Scope |
| --- | --- |
| [Black-level audit](../research/verify_hdr10_black_level.py) and [V12](../src/v12/verify_v12.py) | `SC_BK1A` root cause, eliminated suspects, 5-mode HDR10 replay, non-HDR10/DV controls, and native boot |
| [Dual](../research/verify_dimming_auto.py) and [V10 audit](../research/verify_dual_audit.py) | Dual v1.0.1 and V10 base behavior, panel profiles, and broken-control checks |
| [Switching](../src/v12/verify_flash_select.py) | 13 sources × 2 targets × check/apply = 52 cases, repeated switching and unknown-source rejection |
| [Display routes](../src/test_isp_routes.py) and [SPI model](../src/v12/verify_isp.py) | Mock driver transactions, reconnects, 52 low-level cases and 13 simulated faults |
| [Guards](../src/v12/test_guards.py) | Confirmation changes, journal failures, backup tails, and read-only messages |

The [verification workflow](../.github/workflows/verify.yml) runs a smaller suite on push. Its manual Windows jobs add the full V12 and V10 selector checks and [C++ reader simulation](../tools/test_reader.cpp). Packaging the [published V12 executable](build-release.md#build-the-v12-selector) uses the release tag and pinned Windows toolchain. Physical luminance and white point require [separate measurements](technical.md#v10-measurement-record).

## Check your monitor without writing

1. Check the [supported route](#firmware-and-gpu-compatibility). Disconnect identical displays and close other monitor utilities. Run the [EDID-only check](backup.md#check-the-hdmi-route) on the same connection.
2. Use the [V12 check commands](../README.md#supported-sources-and-switching). `--check` identifies a source. `--check-full` also checks the prefix before you decide whether to update. Both enter ISP and can interrupt the picture.
3. Look for `MATCH` or `CHECK PASSED`. For an error see [exit and journal](isp.md#exit-and-journal). Stop on an unknown fingerprint. Report the failing stage, model, firmware version if available, driver, GPU and physical connection. Redact device identifiers and keep dumps private.

## Firmware and GPU compatibility

| Setup | Scope |
| --- | --- |
| Windows 10/11 x64, direct AMD HDMI, adapter 0 / display 4 | V12 checks and updates. [Recognized sources](../src/v12/flash_select.py) are factory, dimming-only, Dual v1.0.1, Gamma V2, V3–V10, and V12. [Example sector counts](v12-handoff.md#兼容范围与扇区数) |
| Same model with an unknown build | Stop after the check. A new image needs its own [layout, fingerprints, edits and verification](firmware-analysis.md). |
| Different ADL indices, DisplayPort, dock or adapter | Outside the verified Windows route. On hybrid systems identify the GPU driving the connector. |
| Linux i2c-dev | Experimental [source launcher checks](../src/README.md#display-routes) on an explicitly selected bus. Simulated only. No launcher writes. |
| NVIDIA or Intel on Windows | Offline tests are available. No verified live backend. See [driver requirements](isp.md#porting-a-driver). |

The [archived prefix diagnostic](../archive/legacy-patches/read_isp.py) recognizes only factory, dimming-only and Dual v1.0.1. Its results cannot identify later builds.
