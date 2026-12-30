# Research handoff

[Quick start](../README.md) · [Repair and Flash design](technical.md) · [Evidence record](../research/results.json) · [Archived releases and source](../archive/legacy-patches/README.md)

## Start here

For investigations without flashing, read [previously tested dimming controls](#previously-tested-dimming-controls) and [HDRReset timing evidence](#hdrreset-vcp-and-alternative-leads) before following the [analysis workflow](firmware-analysis.md).

This record covers the original dimming-only repair. For the current firmware, see the [V11 firmware options](../README.md#firmware-options) and [V10 verification](v10-handoff.md).

The [MST9U6 comparison](mst9u6-comparison.md) traces the static panel LUT path on Lenovo factory, V10 and two MSI MAG 273QP QD-OLED X24 builds. It includes the address map, simulated outputs and open questions about MSI mode selection.

This investigation concerns one 8 MiB SPI Flash image from a Lenovo Legion Pro 27UD-10. The symptom was a visible loss of HDR brightness after approximately 30–40 minutes. The original observation was timing by eye. Firmware execution in an AEON simulator established a specific dimming path that starts at 40:01 in stable HDR. A 30-byte Flash patch disables that call. It was applied to one monitor, then confirmed in a second ISP session.

The [reference directory](../research/reference/README.md) contains the exact original Flash image and a read-only acquisition program. The [backup guide](backup.md), [archived acquisition notes](archive/KNOWN_STATUS.md), and [archived static analysis](archive/MST9U6_firmware_static_analysis_20261202.md) cover the acquisition and early hypotheses. The [machine-readable results](../research/results.json) record the image hashes, simulated checkpoints, both hardware audits, and the Release binary hash.

## Evidence map

| Question | Evidence and conclusion |
| --- | --- |
| Where did the 40-minute event come from? | The original AEON tick and display callback ran in stable HDR Photo and TB400. The first panel write was `1019` at second `2401`. The last was `578` at second `2511`, a total of 111 writes to `0x005E` in each mode. See the [timeline](../README.md#gain-timeline) and [runtime harness](../research/verify_runtime.py). |
| Did the patch change the rest of the runtime? | Whole-image decompression and comparison found a single four-byte instruction change. Both patched modes ran for 2,701 simulated seconds without timed dimming writes. Ordinary HDR/SDR gain, same-preset reset, low-power-preference, and selected maintenance paths were checked separately. |
| Can the firmware's own loader read the candidate? | The original loader and its actual raw inflater ran in the AEON emulator with hardware models. Both original and candidate produced their full expected 2,054,576 decoded bytes before handing off. The trailer and short-size controls below explain the strength and limits of this conclusion. |
| Did actual Flash change? | The initial audit matched the original image. Apply verified all three sectors as written. A separate read-only session read all ten audited sectors twice and matched the candidate. The three target sectors differed from the original and the seven guard sectors still matched it. The same EDID returned, and HDMI 240 Hz, 10-bit HDR and DDC/CI responded afterward. |

## Firmware map and patch

| Location | Meaning |
| --- | --- |
| Flash `[0x040080, 0x1A0C22)` | Main image span. The uncompressed prefix loads at AEON `0x200000`. |
| Flash `0x0411C7` | `BE AD DE` compression magic. Little-endian fields at `0x0411CA` and `0x0411CE` describe the main image length `0x160BA2` and prefix length `0x8EA78`. |
| Flash `[0x0CEAF8, 0x1A0C1C)` | Raw DEFLATE stream, 860,452 bytes. It expands to `0x1F59B0` bytes placed at AEON `0x28EA78`. |
| Flash `[0x1A0C1C, 0x1A0C22)` | `B0 59 1F 00 DB 6B`. The first four bytes give the decompressed size. The last two remain unchanged in the released patch. |
| AEON `0x397165`, `0x3814E7` | Millisecond tick and periodic display handler. The 1,000-tick control established the one-second event. Long simulations advance to the last millisecond of each second, then execute the actual tick and display handlers. |
| RAM `0x48AD6F`, `0x48418E`, `0x48418A`, `0x484195` | The one-second flag, elapsed or ramp counter, gain accumulator, and active-ramp flag. The fixture observes these through the emulator. Their live contents were not read on hardware. |
| AEON `0x38190F` → `0x3851FE` | Call into the timed dimming routine. Replace `E4 00 71 DE` with `80 01 80 01` and resume at `0x381913`. The caller restores its link register and reloads `r7`. The skipped call's return value is unused. |
| AEON `0x341E4A` → `0x3DD694` → `0x38142E` → `0x3503AF` | The ramp passes through an 8-bit gain wrapper and the converter. The panel writer is dispatched through the function pointer in RAM at `0x55018C`, then calls the I²C transfer routine. |

The converter at `0x3DD694` references the strings `OLEDAdjustBrightness` and `BrightnessReg`. Its instructions at `0x3DD6AC–0x3DD6B9` multiply by `0x3FF`, add `0x7F`, and divide by `0xFF`. The panel writer uses 7-bit I²C address `0x30` (write byte `0x60`), register `0x005E`, and a two-byte big-endian gain. The [address trace](../research/trace_gain_path.py) and [results](../research/results.json) capture `60 00 5E 03 FB` at the first reduction and `60 00 5E 02 42` at the final reduction. The patched trace still reaches `0x38190F` but emits no timed I²C write. The patch removes a call and preserves the shared register writer. The ordinary gain-setting entry at `0x341E71` remains available.

### How the offline builder works

1. **Extract and decompress.** Slice the Flash dump from `0x0CEAF8` up to `0x1A0C1C` and use raw DEFLATE mode with `zlib.decompressobj(wbits=-15)`. Verify that the decoder reaches the end of the stream, consumes the full slice, and produces the length stored in the footer. Prepend the uncompressed prefix to recover the image loaded at `0x200000`. The [extraction script](../research/extract_regions.py) saves that combined image as `aeon-loaded-at-0x200000.bin`.
2. **Edit the decoded instructions.** Within the decompressed stream, runtime address `0x38190F` is at offset `0x0F2E97` from `0x28EA78`. Replace `E4 00 71 DE` with `80 01 80 01` at that offset.
3. **Re-encode the affected DEFLATE tokens.** The [local encoder](../research/deflate_local.py) parses the original Huffman blocks and finds the tokens that produce the edited bytes. It extends the window to include later length-distance copies that use those bytes, then searches for replacement literals and copies using the original block's Huffman tables. For this dimming-only edit, it re-encodes a 39-byte decoded window into **exactly 164 bits**, fitting the original bit span. The surrounding bits, total stream length, and Flash offsets stay fixed. A fresh whole-stream zlib compression at level 9 produced 860,901 bytes for this edit, while the original stream occupies 860,452 bytes.
4. **Validate and rebuild the image.** Inflate the new stream again and compare the entire output with the expected patched runtime. Reuse the prefix and footer at their original offsets. Recompute the main image CRC32 first, then the package CRC32, which covers the updated main checksum field. The offline builder applies the verified compressed bytes and checks the decoded result and both CRC32 values.

The released dimming-only patch uses a verified 22-byte compressed replacement window. The updater does not search for an encoding while flashing. [Dual v1.0.1](technical.md#dual-v101-flash-bytes) also changes the profile branch at `0x380D3F`. The [V9 builder](../src/v9/build_v9.py) starts from Dual, redirects the call at `0x2956CE` and replaces the three static tables in the uncompressed prefix. The [V10 builder](../src/v10/build_v10.py) updates the white point in that prefix and recomputes both CRCs.

### How the firmware runs in the emulator

**Emulator source.** The AEON R2 emulator came from `niklas389`'s public Dough ES07D03 firmware research project. This repository bundles the interpreter, disassembler, and instruction table from upstream commit `a809b6c`. The bundled files match the pinned upstream files. The custom code for the 27UD-10 lives in separate Python test scripts. [Upstream source and licenses](../research/vendor/aeon/README.md)

**Load the firmware and set up HDR.** The runtime harness joins the uncompressed prefix and decoded main stream, loads the result at `0x200000`, and provides RAM for the settings and stack. It sets up the HDR input and picture mode, then executes the original HDR initialization branch at `0x37D2BA` to initialize the gain and timer state. The fixtures hold unrelated input activity and hardware status steady. [Runtime fixtures](../research/runtime_fixtures.py)

**Advance time with the firmware's own timer.** A control runs all 1,000 millisecond ticks and confirms exactly when the one-second event is raised. The longer test moves the countdown to the final millisecond of each interval. The real tick routine at `0x397165` raises the event, and the real handler at `0x3814E7` consumes it. This runs 45:01 of simulated HDR without a wall-clock wait of 45 minutes.

```python
def run_sampled_second(cpu):
    cpu.sh(TICK_COUNTDOWN, 1)
    run_millisecond_tick(cpu)
    assert cpu.lb(SECOND_PENDING) == 1 and cpu.lh(TICK_COUNTDOWN) == 1000
    for event in range(0x48AD68, SECOND_PENDING):
        cpu.sb(event, 0)
    cpu.call(DISPLAY_UPDATE, sp=STACK, limit=1600)
    assert cpu.lb(SECOND_PENDING) == 0
```

**Capture the panel writes.** Hooks record the I²C start, outgoing bytes, and stop, while the firmware still chooses the register and calculates the gain. The byte-sending hook records the low eight bits of `r3`.

```python
hook(0x34FFF8, lambda c: bytes_on_bus.append(c.r[3] & 255))
```

In both HDR Photo and TB400, the original produced 111 timed writes and the patch produced zero. The address trace captured `60 00 5E 03 FB` at the first reduction and `60 00 5E 02 42` at the final reduction. [Runtime checks](../research/verify_runtime.py) · [I²C address trace](../research/trace_gain_path.py)

**Check that the loader can unpack the patch.** A separate `BootCpu` subclass models Flash, SRAM, DDR readiness, memory-mapped registers, and BDMA copies. The quick run uses Python zlib for inflation. With `--native --entry 0x257B`, the emulator executes the firmware's own inflater from the normal bank-selection checkpoint. The test checks both the handoff at `0x200100` and all 2,054,576 bytes of inflated output. A short-size control showed that the handoff can still occur with incomplete output. [Boot harness](../research/verify_boot.py) · [Recorded loader controls](#loader-controls)

## Loader controls

The boot harness starts at AEON reset entry `0x100` with a host inflater or at the normal bank-selection checkpoint `0x257B` with the firmware inflater. It models the clocks, memory/DMA, DDR initialization, and logging. Neither mode simulates every board component. The wrapper reads the four length bytes at the start of the footer. Both CRC32 coverage ranges include the trailing `DB 6B` bytes.

| Control | Outcome |
| --- | --- |
| Original and candidate | Full expected output, application handoff at `0x200100`. |
| Candidate with `DB 6B` changed to `00 00` and both CRCs recomputed | Full output and the same handoff. No separate comparison of those two bytes was observed on the traced path. Other boot modes are outside this result. |
| Candidate with decompressed length changed to 4,096 and both CRCs recomputed | The native inflater produced only 4,096 bytes, but the loader still handed off to `0x200100`. A jump or success return alone does not prove complete loading. |

The emulator's normal single-image fixture can log a dual-image CRC failure while falling back to the original bank in all cases. The two known MStar CRC32 fields are verified independently by the repair builder. A boot log line alone is not proof of either field. The interrupted-Flash model is likewise a test of the known CRC32 invariants, not a prediction of the monitor's exact recovery behavior.

## Previously tested dimming controls

**The factory timer can restart. None of the controls below has been shown to disable it permanently.** This index covers the [reference image](../research/reference/README.md) at runtime base `0x200000`. It distinguishes replayable repository tests from supplemental offline observations. All VCP codes and values in the tables are hexadecimal. They describe emulator inputs. Unlisted values and factory controls can change saved settings.

### Repository tests

| Question | Prior result and source |
| --- | --- |
| Can [HDRReset](https://github.com/ruhui12621-hub/legionpro27ud10HDRReset) resend the current `0xEF` preset? | [Stable HDR10 replay](#hdrreset-vcp-and-alternative-leads) reset the counter in 10/10 cases. The next reduction followed the last reset by 40:01. See the [original conditional result](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/commit/5d480ddc63d4883237cc5482e243b38cd2b79881) and [timing correction](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/commit/2b3cbd3769e487bca85472e4b6f5869f11ef75ee). |
| Does restoring full gain prove a reset? | No. [Invalid timing, alternate layout and one-shot skip](#how-to-tell-whether-the-timer-reset) all prevented a reset. The [`0x10` brightness control](../research/runtime_fixtures.py#L503) forced the availability check to pass and still left the timer running. |
| Can one refresh after the ramp work indefinitely? | The [skipped-initialization case](../research/runtime_fixtures.py#L354) kept internal gain at 144. The [stable-input replay](../research/verify_hdrreset.py) restored 255 and restarted the cycle. Keep those conditions separate. |

### Factory menu and other VCP paths

The following supplemental observations use the same factory bytes and [AEON models](../research/runtime_fixtures.py). The standard `verify_hdrreset.py --long` covers the `0xEF` baseline above. These supplemental cases require separate tests. For static checks use the [decompiler commands](firmware-analysis.md#run-the-decompiler). For replay, use the conditions below and record the entry point and stubs.

| Previously investigated path | Offline observation and limits |
| --- | --- |
| Hidden factory menu (隐藏菜单, 工厂菜单, `CheckFactoryKeyStatus`) | With boot reason `0x48ADD3 = 0` and settings `(+0x3D & 3) = 1`, `0x382779` calls `0x3897DE`. Six consecutive `0x80` samples set the factory and burn-in bits and request a settings save. Releasing on the last sample failed. In the menu model, raw `80 / 04 / 80` reached the seventh main item (index 6), then factory page `0x81` at Exit. Slot `0x22AFA8` supplies `0x38A928` at indirect call `0x36F8B8`. Exit alone left the bits set. Physical key timing remains unverified. |
| `BrunIn` (firmware spelling), `EnergyMenu` and factory flag | Callbacks `0x396685` and `0x3965BA` toggle settings bits `+0x3D & 4` and `+0x41 & 0x40`. With `+0x3D` set to 1, 3, 5 or 7 and the energy bit clear or set, all eight cases still reduced gain from 255 to 254 at second 2,401. Moving focus to a color row could reload the picture and change color temperature. |
| `0x14` followed by `0x72` | Sequence matters. For Photo on slot 2, `14/0001` or `14/000F` selected internal color field 3 or 4. A subsequent `72/7800` cleared that field and reached `0x39532F → 0x38DD99 → … → 0x37D2DE`. The timer went from 1,800 to 0. With `14/0006` it stayed at 1,800. Testing each command on a fresh fixture misses this dependency. Gamma also changed. |
| `0xDC = 0x0002` and `0xEF = 0x0002` | Each reset the timer without changing the HDR preset in all ten stable cases. DC branches at `0x394FB0` to the call at `0x394FD4`, then `0x391DC6`. With the internal color field at 3 or 4, DC changed Gamma readback from `6400` to `7800`. Unlisted EF value 2 reached the reapply call at `0x3945E8`. The factory capability string omits DC and does not list 2 for EF. Neither is a validated device command for this purpose. |
| Other settings and controls | `0C/0002` and the extended `7B/0031` request with extra byte `02` could reload color settings. In independent Photo cases `10/0064`, `12/0032`, `14/0006`, `72/7800`, `F9/0001`, `EA/0001`, `FA/00EF` and `FC/0000` left the counter at 1,800. This does not rule out other states or sequences. |

For the supplemental DDC/CI cases the simulation started at `0x2A0AE3` with a decoded receive queue and modeled transport. The input was stable, single-window HDR10 with DDC/CI enabled unless testing a negative control. The [baseline](../research/verify_hdrreset.py) enters later at `0x393869`. Check settings and delayed save requests as well as timer RAM. Both DC and same-preset EF produced modeled EEPROM write requests. No monitor was contacted in these replays.

**Open questions.** Physical key sampling, actual settings persistence, and measured luminance under controlled refresh schedules still need hardware evidence. To investigate another route, specify which gate, state change or side effect differs from these cases and test that difference.

## HDRReset, VCP and alternative leads

**Reapplying the current HDR preset restarted the factory dimming timer in all 10 stable, single-window HDR10 simulations.** Auto, Photo, Movie, Game and TB400 each reset the counter from 1,800 to 0 seconds on input slots 0 and 2. With continuous HDR and no further resets, the first reduction came **40:01 after the last successful reset**.

The inspected HDRReset build uses Windows `SetVCPFeature` to resend the selected preset via VCP `0xEF`. The test PC used HDR Photo (`0x09`) and a 30-minute interval. Each successful refresh at that interval starts a new cycle before the scaler reaches its threshold. The user reported no visible dimming. The live counter, panel writes and luminance were not measured during that observation.

| HDR Photo refreshes, then stop | First reduction to 1019 | Last reduction to 578 | Timed writes to `0x005E` |
| --- | ---: | ---: | ---: |
| None | 40:01 | 41:51 | 111 |
| 30:00 | 70:01 | 71:51 | 111 |
| 30:00 and 60:00 | 100:01 | 101:51 | 111 |

Times are elapsed from the start of each simulation. The original tick and display handlers advance the timer. The dimming routine checks the 2,400-second threshold before incrementing the counter, so it first reduces gain on the 2,401st eligible second.

**A refresh after dimming finishes also starts a new cycle.** At that point the counter already reads zero. In the stable Photo replay, reinitialization restored internal gain from 144 to 255 and cleared the completion flag at `0x48419F`. The next reduction occurred on call 2,401 to `0x3851FE`. The earlier [45-minute observation without further writes](../research/runtime_fixtures.py#L354) applies only when initialization is skipped and internal gain stays at 144.

### How to tell whether the timer reset

The [factory replay](../research/verify_hdrreset.py) runs input timing detection at `0x3444B3` with synthetic measurements. The firmware itself clears bits `0x0C` at `0x227210 + slot × 0xC0` and sets bit `0x02` at `0x22720C + slot × 0xC0` for stable input. The decoded request enters at `0x393869`. Even when the preset is unchanged, the handler at `0x3945AB` can call `0x38E8E2` and `0x38DD99`. The stable trace disables and re-enables HDR input through `0x295284` at `0x38E266` and `0x38E421`. The enable path clears the counter at `0x48418E` with the store at `0x37D2DE`, restores gain at `0x48418A` and clears the ramp flag at `0x484195`.

**Sending the command alone does not guarantee a reset.** Three controls left the counter at 1,800 seconds.

- An invalid timing measurement set the `0x0C` bits. The firmware still wrote full panel gain (1023), so that write alone cannot confirm a reset.
- With the layout setting at offset `+0x52` set to 1, the VCP check rejected the request before reapplying the preset.
- A settings change through `0x38B0A8` set `0x48AD47`. An immediate refresh consumed this flag and skipped reinitialization. The next refresh reset the counter. This test controls the order of calls. Whether the same ordering occurs on hardware remains unknown.

Run `python research/verify_hdrreset.py --long` with Python 3.12 from the repository root to reproduce the cases and all three schedules. The replay models HDR10 metadata, hardware operations, waits and settings storage. It uses the bundled factory image without sending DDC commands to a monitor.

### Other controls and transport

The [earlier runtime tests](../research/runtime_fixtures.py#L354) isolate the path that skips input initialization. A refresh before the threshold leaves the original deadline in place. During the ramp, a full-gain write is followed by the next scheduled reduction. The [VCP brightness test](../research/runtime_fixtures.py#L503) forces the availability check to allow `0x10`. Even then, the full-gain write leaves the timer running.

Before and after the flash, live DDC/CI spot checks were useful for confirming link and scaler responsiveness. They were not synchronized with a measured dimming event. In particular, a steady `VCP 0x10` value is not evidence that internal panel gain stayed fixed. The panel profile at `0x001E`, gain at `0x005E`, and the low-power setting at `0x00A0` are separate commands. Idle maintenance checks at 25, 30, 35, 40 and 45 minutes found no panel writes without an active maintenance event. Separate EL/OFF sensing tests showed temperature-related waits around 20 minutes at selected stages. Those waits do not identify the 40-minute path or establish the behavior of every OLED protection feature.

The AMD HDMI MStar ISP bridge at 7-bit address `0x49` is the confirmed Flash transport. The SERDB investigation at `0x59` did not establish a working live RAM read or write for the timer or gain. An EDID response, an address probe, and a successful Flash read verify different things. No supported RAM-only bypass or recovery path has been demonstrated. The older probes and distinctions are recorded in the [archived acquisition notes](archive/KNOWN_STATUS.md).

The shipping writer uses AMD ADL only. NVIDIA has a possible Windows transport through [NVAPI I²C](https://docs.nvidia.com/nvapi/group__i2capi.html), but Nvidia/Intel Flash sessions were never verified. A future NVIDIA backend would first need to pass an ISP identity check, duplicate reads of the target ranges, and the read-only 128-byte transport test. Passing ordinary DDC/CI is insufficient. No NVIDIA or Intel support was added to the release.

Windows' user-mode monitor API exposes [DDC/CI VCP operations](https://learn.microsoft.com/en-us/windows/win32/api/lowlevelmonitorconfigurationapi/nf-lowlevelmonitorconfigurationapi-setvcpfeature). Its [WDDM display I²C interface](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/dispmprt/ns-dispmprt-_dxgk_i2c_interface) is a separate kernel interface implemented by the GPU's display miniport driver. Drivers [may reject custom addresses](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/dispmprt/nc-dispmprt-dxgkddi_i2c_transmit_data_to_display), including the ISP address `0x49`. On the tested Windows installation, PnP enumeration found one enabled monitor interface and zero enabled [`GUID_DEVINTERFACE_I2C` interfaces](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/guid-devinterface-i2c). That observation covers registered interfaces only. A WDDM transport has yet to pass the ISP identity, duplicate reads, and 128-byte transfer checks.

## Reproduce the offline results

For a fresh checkout, start with the [complete offline walkthrough](../archive/README-pre-v8.md#decompress-and-rebuild-offline). The commands below also cover the standalone Flash model and the additional boot control cases. The commands in this section reproduce the archived dimming-only firmware. For a live read-only audit of supported firmware, use `Lenovo-27UD10-HDR-Dimming-Auto.exe --check`.

From the repository directory in PowerShell, build the offline candidate and run the simulated writer and encoder. Use new output paths if these files already exist.

```powershell
$backup = '.\research\reference\original-8m.bin'
python archive/legacy-patches/mst9u6_hdr_repair.py build $backup --candidate .\candidate.bin --audit .\build-report.json
python archive/legacy-patches/mst9u6_test_flash.py $backup
python research/deflate_local.py $backup
python research/extract_regions.py $backup .\local-extract
python research/trace_gain_path.py $backup
```

The AEON tests load the [bundled, pinned tool sources](../research/vendor/aeon/README.md) from this checkout. Expected tool hashes are in [results.json](../research/results.json). These offline tests require Python and the original backup.

```powershell
python research/verify_runtime.py $backup .\candidate.bin --report .\runtime-results.json
python research/verify_boot.py $backup .\candidate.bin --report .\boot-results.json
python research/verify_boot.py $backup .\candidate.bin --native --entry 0x257B --report .\native-boot-results.json
```

The runtime harness repeats the gain comparison, normal setter and maintenance tests, and the original firmware HDRReset controls. It also models interrupted updates in all six erase orders. The quick boot run uses a host inflater. Native runs execute roughly 52 million AEON instructions per full-sized case and may take several minutes. Use `--case candidate` to run just the candidate. Run with assertions enabled.

## Release provenance

The legacy `v0.1.0` release required the original backup. Its single Windows executable bundles the [tagged launcher and two core modules](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/tree/v0.1.0). It was built on Windows x64 with CPython 3.12.10 and PyInstaller 6.22.3 using `--onefile --console --noupx`. Its `--licenses` option displays notices for Python, PyInstaller, and Tk. The published file matched [the recorded digest](../research/results.json), and `--verify-backup` reproduced the candidate hash without entering ISP.

`v0.2.0` keeps the same three Flash sectors and 30 changed bytes. It removes the backup picker and uses a built-in SHA-256 fingerprint of the ten sectors for the quick check. After `APPLY`, it verifies the covered `0x000000–0x1D1FFF` range once, builds the exact candidate from those live bytes, and reads the ten sectors back after writing. A simulation with a byte changed at `0x080000` passed the ten-sector check and then stopped at the larger pre-write check without erasing. The new writer was exercised in the Flash model. The real monitor write described above used the earlier writer. [Archived build and bundled notices](../archive/legacy-patches/build-dimming-release.md) · [Recorded fingerprints](../research/results.json)

## Physical measurements and other firmware versions

- On a monitor with the patch installed, use stable HDR Photo or TB400 with fixed content, a fixed input, and HDRReset disabled for the test. Record physical luminance, or use a camera with locked exposure, around 30, 35, 39, 40, 41, 42, and 45 minutes. Record any input or mode changes. Avoid an ISP readback during the measurement because ISP exit reinitializes the scaler and invalidates the uninterrupted timing interval. Keep DDC/CI status as supporting link evidence.
- Keep the current Flash and runtime address maps tied to the verified SHA-256. For any other firmware, establish its map and checksum coverage, rebuild the patch, and re-run the simulations and read-only audit before adding compatibility.
