# Reproduce the firmware patch and check compatibility

The [bundled reference image](../research/reference/README.md) lets you reproduce the published firmware offline with any GPU. Checking your own monitor requires a supported connection to its Flash chip and a firmware fingerprint recognised by the updater.

## Reproduce the published images offline

From a clean checkout of main use Git and 64-bit Python 3.12 with assertions enabled. The [original V10 release tag](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/hdrauto-v10) predates the launcher and audit fixes. Both builds use the same firmware images.

```powershell
git clone https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix.git
Set-Location .\lenovo-legion-27ud10-hdr-fix
py -3.12 src/v10/gen_flash_select.py
if ($LASTEXITCODE) { throw 'Generation failed' }
py -3.12 src/v10/launch_select.py --self-test
py -3.12 src/v10/verify_v10.py
py -3.12 research/verify_dimming_auto.py
py -3.12 src/v10/verify_flash_select.py
py -3.12 src/v10/verify_isp.py
py -3.12 src/v10/test_guards.py
py -3.12 research/verify_dual_audit.py --native-boot --self-test-negative
Get-FileHash -Algorithm SHA256 .\src\v10\firmware-dual-v1.0.1.bin, .\src\v10\firmware-v10.bin
```

Check every exit code. The generator reconstructs 12 inputs, then checks 22 non-self transitions. The [V10 handoff](v10-handoff.md#交付与验证) lists the reference hashes. The offline [V10 guide](../src/v10/README.md) covers the tests and packaging. Physical luminance, white point and Hard Clip behaviour require measurements on the monitor.

## Check your monitor without writing

Use 64-bit Windows and direct HDMI from an AMD GPU. The release uses fixed AMD ADL indices `adapter=0` and `display=4`. On a hybrid GPU system, the GPU driving the HDMI port determines whether that route is available. Close other monitor-control apps before the checks.

1. From the repository root, run `py -3.12 tools/check_adl_route.py`. Expect `ADL route matched`. This reads EDID on the fixed route and checks the monitor model. If it fails, check which GPU drives the HDMI port. A connection that requires different ADL indices needs a different build. See the [HDMI route guide](backup.md#check-the-hdmi-route).
2. From the folder containing the [V10 release EXE](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/hdrauto-v10), run `.\Lenovo-27UD10-HDR-Select-V10.exe --target v10 --check`. Use `--target dual` to show the Dual v1.0.1 plan. This opens a read-only ISP session and may briefly interrupt the display.
3. Look for a supported source or a match with the selected target. The V10 package checks Flash identity and geometry, compares repeated reads of 26 sectors against known fingerprints, and probes the 128-byte read transfer. A later write session rechecks the full 1,908,736-byte Flash prefix before any erase. The `--check` command exits without writing. Source builds also support `--check-full` for read-only prefix verification, including an already installed target. The original release EXE only offers the quick check.

## Firmware and GPU compatibility

| Situation | What the published tools support |
| --- | --- |
| Known firmware on the verified AMD HDMI route | Both V10 menu options recognise the same exact builds: factory, dimming-only, Dual v1.0.1, Gamma V2, V3 through V10. See the [source and target matrix](v10-handoff.md#兼容范围与扇区数) for sector counts. |
| Same monitor model with a different firmware build | Use the V10 read-only audit to determine whether the fingerprint is recognised. If it is unrecognised, stop at the read-only check. A new build needs its own image layout, patch locations, checksums, and verification. Even the offline extraction script requires the exact bundled reference image by SHA-256. |
| NVIDIA or Intel drives the display output | The published updater and full Flash reader use AMD ADL. NVIDIA and Intel live Flash access remains unverified. The bundled sample and offline tests are available on these systems. See the [open transport research](research-record.md#hdrreset-vcp-and-alternative-leads). |
| AMD with a different port or ADL route | Use the documented direct HDMI route and confirm it with the EDID check. DisplayPort, docks, adapters, and other ADL indices are outside the verified release setup. |

The archived [prefix diagnostic](../archive/legacy-patches/read_isp.py) only identifies factory, dimming-only, and Dual v1.0.1. Use the V10 release audit to identify later builds.

For an unrecognised build or route, include the monitor model, displayed firmware version if available, GPU and driver, physical connection, and the failing step when reporting the result. Share the relevant log with device identifiers removed. Keep complete Flash dumps private. The [backup guide](backup.md) covers read-only acquisition on the verified route.
