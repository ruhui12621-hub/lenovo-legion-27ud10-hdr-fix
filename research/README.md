# Offline firmware research

This directory contains the reference firmware, emulation scripts, and recorded evidence for the Lenovo Legion Pro 27UD-10. For a firmware question, follow the [analysis workflow](../docs/firmware-analysis.md). Check [prior menu and DDC/CI findings](../docs/research-record.md#previously-tested-dimming-controls) before testing another dimming workaround. The [original repair walkthrough](../docs/research-record.md#reproduce-the-offline-results) covers the archived dimming-only patch.

## Inputs and evidence

- [Reference firmware](reference/README.md) — the original 8 MiB Flash image, its SHA-256, and a link to the read-only acquisition tool.
- [Bundled AEON tools](vendor/aeon/README.md) and [runtime fixtures](runtime_fixtures.py) — the emulator, disassembler, and simulated firmware state used by the checks.
- [Recorded results](results.json) — image fingerprints, simulated checkpoints, and hardware observations from the original dimming investigation.

## Reproduction scripts

[Timer and DDC controls](#timer-and-ddc-controls) · [Color and mode selection](#color-and-mode-selection) · [Image and loader checks](#image-and-loader-checks)

For the V12 selector's two payloads follow the [offline build and tests](../docs/reproduce.md#reproduce-the-published-images-offline). Use the scripts below to isolate one firmware question. Run from the repository root with Python 3.12 and assertions enabled.

### Timer and DDC controls

| Script | What it checks or produces |
| --- | --- |
| [`verify_vcp_gates.py`](verify_vcp_gates.py) | [HDR gating by VCP command](../docs/research-record.md#hdr-gating-by-vcp-command) from a modeled channel-0 receive interrupt. Run `python research/verify_vcp_gates.py` for the six reset paths, blocked controls, ordered color changes, extra payload byte and six failure conditions. No device I/O. |
| [`verify_hdrreset.py`](verify_hdrreset.py) | [Same-preset VCP `0xEF`](../docs/research-record.md#hdrreset-vcp-and-alternative-leads) on the factory image. Run `python research/verify_hdrreset.py --long` for stable HDR10, negative controls, post-ramp recovery and three schedules. Starts at the decoded handler. Other VCP values and factory-menu navigation require separate tests. |
| [`verify_runtime.py`](verify_runtime.py) and [`trace_gain_path.py`](trace_gain_path.py) | Reproduce the timed HDR gain change and trace the panel writes. |

### Color and mode selection

| Script | What it checks or produces |
| --- | --- |
| [`verify_hdr10_black_level.py`](verify_hdr10_black_level.py) | [HDR10 black-level lift root cause and V12 fix](../docs/hdr-black-level.md). Checks static `SC_BK1A` tables (`[18, 24, ...]` vs neutral `[8, 24, ...]`), `0x38EE5E` disassembly, eliminated suspects (`MinLum=0.1f` dead store, `0x485EDC==0`, full un-stubbed CFD `0x3A8FCB` replay), 5-mode Factory/V10/V12 replay and non-HDR10/DV branch controls. |
| [`verify_hdr10_presets.py`](verify_hdr10_presets.py) | [Five-mode replay](../docs/v10-handoff.md#hdr10-mode-evidence) from HDR10 detection through both rounds of LUT writes. Compares factory and V10, white points and detector-return memory. |
| [`verify_hdr10_color_path.py`](verify_hdr10_color_path.py) | [HDR Auto color path and `0x5787B9` RGB-gain gate](../docs/hdr-auto-fix.md#root-cause-of-the-hdr-auto-yellow-cast). Checks `0x37D3FE`/`0x3AB8D2` disassembly, `0x5787B9` positive/negative controls, Q10 3×3 matrix weights, static 1D LUT RGB ratios and V4 vs V5/Game/V9/V10 controls. |
| [`verify_hdr10_maxlum.py`](verify_hdr10_maxlum.py) | [MaxLum and Hard Clip](../docs/hdr-auto-fix.md#hdr10-maxlum-and-hard-clip) on factory and V10. Run `python research/verify_hdr10_maxlum.py` for descriptor selection, calibration, metadata boundaries and independent controls on the comparison reference and curve target. |
| [`verify_hdr10_modes.py`](verify_hdr10_modes.py) | [Branch controls](../tools/aeon-patchkit/README.md#compare-behavior) for Auto and TB400 with a valid calibration record. Compares factory selection, Auto-only and forced static selection. |
| [`verify_v6_gamma.py`](verify_v6_gamma.py) | [V6 highlight curve](../docs/hdr-auto-fix.md#v6-hdr10-auto-comparison). Restore the seven factory fallback tables in memory, compare HDR10 Auto and Dolby Vision mode `0xC`, and check the Game reload and V6–V8 Auto LUTs. |
| [`verify_mst9u6_lut.py`](verify_mst9u6_lut.py) | [Compare Lenovo and MSI static panel LUTs](../docs/mst9u6-comparison.md#reproduce-offline) with the MSI FW.033/120 ZIP. Export RGB values and red-only controls to CSV. Add `--decompile` for symbol-free MSI exports. |
| [`verify_msi_boost.py`](verify_msi_boost.py) and [`msi_boost_model.py`](msi_boost_model.py) | [Replay the three MSI DisplayHDR modes](../docs/mst9u6-comparison.md#peak-1000-and-eotf-boost) with the same ZIP. Check both numeric presets, compare the HDR10 points and verify the model against all 1,024 submitted codes per update. [Recorded results](msi_boost) |
| [`verify_hdr10_knee.py`](verify_hdr10_knee.py) | [Trace Knee Ratio](../docs/mst9u6-comparison.md#knee-ratio-with-two-zero-fields) on Lenovo V10 and both X24 builds. Compare the percentage helper, metadata and [36 curves](msi_boost/knee.csv). Pass the same MSI ZIP. |
| [`verify_msi_history.py`](verify_msi_history.py) | [Follow gain writes and LUT history](../docs/mst9u6-comparison.md#boost-history-and-gain-writes) through black and one-byte input changes with the MSI ZIP. [84 updates](msi_boost/history.csv) · [Targeted native exports for both studies](msi_boost/followup_exports.json) |

### Image and loader checks

| Script | What it checks or produces |
| --- | --- |
| [`verify_dual_audit.py`](verify_dual_audit.py) | V10 release hashes, sector set, CRCs, code sites, LUT and AEON simulation. Add `--native-boot --self-test-negative` for native inflation and a broken control. Use `verify_dimming_auto.py` for standalone Dual. |
| [`verify_dimming_auto.py`](verify_dimming_auto.py) | Checks the Dual v1.0.1 firmware changes and simulated flashing. |
| [`verify_boot.py`](verify_boot.py) | Checks firmware inflation and application handoff in the AEON emulator. |
| [`extract_regions.py`](extract_regions.py) and [`deflate_local.py`](deflate_local.py) | Extract firmware regions and reproduce the same-length DEFLATE edit. |
| [`verify_callback_discovery.py`](verify_callback_discovery.py) | Compare [symbol-free callback discovery](../tools/aeon-decompiler/README.md#无符号验证) with the 27UD-10 emulator. Check registration slots and two destinations at one call site. Add [`--sweep FILE`](../tools/aeon-decompiler/README.md#批量验证动态目标) to trace all 122 descriptor selectors. |

[Porting and cross-verification](../docs/dual-verification-workflow.md) · [ISP and live hardware boundaries](../docs/isp.md) · [Tool map](../tools/README.md)
