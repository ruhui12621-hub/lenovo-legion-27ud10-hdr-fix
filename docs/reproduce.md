# Reproduce the firmware patch and check compatibility

The [bundled reference image](../research/reference/README.md) lets you reproduce the published firmware offline with any GPU. Checking your own monitor requires a supported connection to its Flash chip and a firmware fingerprint recognised by the updater.

## Reproduce the published images offline

Run these PowerShell commands with Git and 64-bit Python 3.12. The release tag pins the source and the original 8 MiB sample. These commands take a few minutes and run without a connected monitor or PyInstaller.

```powershell
git clone --branch hdrauto-v8 --single-branch https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix.git
Set-Location .\lenovo-legion-27ud10-hdr-fix
py -3.12 research/verify_dimming_auto.py
py -3.12 src/v8/gen_flash_select.py
py -3.12 src/v8/verify_flash_select.py
Get-FileHash -Algorithm SHA256 .\src\v8\firmware-dual-v1.0.1.bin, .\src\v8\firmware-v8.bin
```

The commands verify Dual v1.0.1, rebuild both selectable images and the source compatibility plan, and simulate both targets against the supported inputs. The simulator should print `ALL SELECTABLE FLASH SIMULATIONS PASSED`.

| Generated file under `src/v8/` | Expected SHA-256 |
| --- | --- |
| `firmware-dual-v1.0.1.bin` | `3ddc94372232237d466ed7c3fd57b6e36434af39ef1a95662ee50ccc8cd15ae6` |
| `firmware-v8.bin` | `deb5a7238fff197cff9c72ecc0515a3ecddcfe7a50d177058b38a4d980af3837` |

For the native Gamma checks and EXE build, see the [V8 build guide](../src/v8/README.md#build-and-verify). For the original timer, gain trace, and firmware inflater tests, see the [research handoff](research-record.md#reproduce-the-offline-results). Physical luminance, white point, and Hard Clip behaviour require measurements on a monitor.

## Check your monitor without writing

Use 64-bit Windows and direct HDMI from an AMD GPU. The release uses fixed AMD ADL indices `adapter=0` and `display=4`. On a hybrid GPU system, the GPU driving the HDMI port determines whether that route is available. Close other monitor-control apps before the checks.

1. From the repository root, run `py -3.12 tools/check_adl_route.py`. Expect `ADL route matched`. This reads EDID on the fixed route and checks the monitor model. If it fails, check which GPU drives the HDMI port. A connection that requires different ADL indices needs a different build. See the [HDMI route guide](backup.md#check-the-hdmi-route).
2. From the folder containing the [V8 release EXE](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/hdrauto-v8), run `.\Lenovo-27UD10-HDR-Select-V8.exe --target v8 --check`. Use `--target dual` to show the Dual v1.0.1 plan. This opens a read-only ISP session and may briefly interrupt the display.
3. Look for `Read-only audit passed for a supported source firmware` or a message that the audited sectors already match the selected target. The V8 package checks Flash identity and geometry, compares repeated reads of 23 sectors against known fingerprints, and probes the 128-byte read transfer. A later write session rechecks the full 1,908,736-byte Flash prefix before any erase. The `--check` command exits without writing.

## Firmware and GPU compatibility

| Situation | What the published tools support |
| --- | --- |
| Known firmware on the verified AMD HDMI route | Both V8 menu options recognise the same exact builds: factory, dimming-only, Dual v1.0.1, Gamma V2, V3 through V7, and the released linear-table V8. See the [source and target matrix](v8-handoff.md#兼容范围) for sector counts. |
| Same monitor model with a different firmware build | Use the V8 read-only audit to determine whether the fingerprint is recognised. If it is unrecognised, stop at the read-only check. A new build needs its own image layout, patch locations, checksums, and verification. Even the offline extraction script requires the exact bundled reference image by SHA-256. |
| NVIDIA or Intel drives the display output | The published updater and full Flash reader use AMD ADL. NVIDIA and Intel live Flash access remains unverified. The bundled sample and offline tests are available on these systems. See the [open transport research](research-record.md#hdrreset-vcp-and-alternative-leads). |
| AMD with a different port or ADL route | Use the documented direct HDMI route and confirm it with the EDID check. DisplayPort, docks, adapters, and other ADL indices are outside the verified release setup. |

The archived [prefix diagnostic](../archive/legacy-patches/read_isp.py) only identifies factory, dimming-only, and Dual v1.0.1. Use the V8 release audit to identify later builds.

For an unrecognised build or route, include the monitor model, displayed firmware version if available, GPU and driver, physical connection, and the failing step when reporting the result. Share the relevant log with device identifiers removed. Keep complete Flash dumps private. The [backup guide](backup.md) covers read-only acquisition on the verified route.
