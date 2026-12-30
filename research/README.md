# Offline firmware research

This directory contains the reference firmware, emulation scripts, and recorded evidence for the Lenovo Legion Pro 27UD-10. For a firmware question, follow the [analysis workflow](../docs/firmware-analysis.md). Check [prior menu and DDC/CI findings](../docs/research-record.md#previously-tested-dimming-controls) before testing another dimming workaround. The [original repair walkthrough](../docs/research-record.md#reproduce-the-offline-results) covers the archived dimming-only patch.

## Inputs and evidence

- [Reference firmware](reference/README.md) — the original 8 MiB Flash image, its SHA-256, and a link to the read-only acquisition tool.
- [Bundled AEON tools](vendor/aeon/README.md) and [runtime fixtures](runtime_fixtures.py) — the emulator, disassembler, and simulated firmware state used by the checks.
- [Recorded results](results.json) — image fingerprints, simulated checkpoints, and hardware observations from the original dimming investigation.

## Reproduction scripts

| Script | What it checks or produces |
| --- | --- |
| [`verify_hdrreset.py`](verify_hdrreset.py) | [Same-preset VCP `0xEF`](../docs/research-record.md#hdrreset-vcp-and-alternative-leads) on the factory image. Run `python research/verify_hdrreset.py --long` for stable HDR10, negative controls, post-ramp recovery and three schedules. Starts at the decoded handler. Other VCP values and factory-menu navigation require separate tests. |
| [`verify_vcp_gates.py`](verify_vcp_gates.py) | [HDR gating by VCP command](../docs/research-record.md#hdr-gating-by-vcp-command) from a modeled channel-0 receive interrupt. Run `python research/verify_vcp_gates.py` for the six reset paths, blocked controls, ordered color changes, extra payload byte and six failure conditions. No device I/O. |
| [`verify_v6_gamma.py`](verify_v6_gamma.py) | [V6 highlight curve](../docs/hdr-auto-fix.md#v6-hdr10-auto-comparison). Restore the seven factory fallback tables in memory, compare HDR10 Auto and Dolby Vision mode `0xC`, and check the Game reload and V6–V8 Auto LUTs. |
| [`verify_mst9u6_lut.py`](verify_mst9u6_lut.py) | [Compare Lenovo and MSI static panel LUTs](../docs/mst9u6-comparison.md#reproduce-offline) with the MSI FW.033/120 ZIP. Export RGB values and red-only controls to CSV. Add `--decompile` for symbol-free MSI exports. |
| [`verify_callback_discovery.py`](verify_callback_discovery.py) | Compare [symbol-free callback discovery](../tools/aeon-decompiler/README.md#无符号验证) with the 27UD-10 emulator. Check registration slots and two destinations at one call site. Add [`--sweep FILE`](../tools/aeon-decompiler/README.md#批量验证动态目标) to trace all 122 descriptor selectors. |
| [`verify_dual_audit.py`](verify_dual_audit.py) | V10 release hashes, sector set, CRCs, code sites, LUT and AEON simulation. Add `--native-boot --self-test-negative` for native inflation and a broken control. Use `verify_dimming_auto.py` for standalone Dual. |
| [`verify_runtime.py`](verify_runtime.py) and [`trace_gain_path.py`](trace_gain_path.py) | Reproduce the timed HDR gain change and trace the panel writes. |
| [`verify_boot.py`](verify_boot.py) | Checks firmware inflation and application handoff in the AEON emulator. |
| [`verify_dimming_auto.py`](verify_dimming_auto.py) | Checks the Dual v1.0.1 firmware changes and simulated flashing. |
| [`extract_regions.py`](extract_regions.py) and [`deflate_local.py`](deflate_local.py) | Extract firmware regions and reproduce the same-length DEFLATE edit. |

For the complete static + dynamic verification workflow and porting guide (other firmware builds / NVIDIA / Intel / Linux), see [Dual Cross-Verification Workflow](../docs/dual-verification-workflow.md). For V10 checks, see [V10 build and verification guide](../src/v10/README.md) and [V10 handoff](../docs/v10-handoff.md). Hardware diagnostics and read-only acquisition tools are listed in [`tools/`](../tools/README.md).
