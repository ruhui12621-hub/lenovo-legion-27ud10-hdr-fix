# Archived HDR Auto development

This directory holds the builders, loaders, test scripts, preset reports, and experiments for Gamma V2 and HDR Auto Fix V3–V7. The published checkouts remain available under the [historical release tags](../README.md). Use those tags to reproduce an older published EXE with its original file layout.

The [official V8 builder](../../src/v8/README.md) reuses the historical build functions to reproduce the exact V7 input and supported migration fingerprints. Generated reference images for V8 are written under `src/v8/`. Historical scripts that expect test images in the current directory should be run from the corresponding tagged checkout.

**The V6 highlight curve does not affect ordinary HDR10 Auto.** The historical `hdr_auto` label refers to the Dolby Vision mode `0xC` block at `0x37EE40`, now called `dv_mode_c`. The archived `emulator_hdr_auto_equals_game` check covers panel initialization only. Game later reloads its own preset.

Run [the V6 comparison](../../research/verify_v6_gamma.py) from the repository root to check both paths. Restoring all seven factory fallback tables leaves all 3,072 HDR10 Auto entries unchanged. [Results and controls](../../docs/hdr-auto-fix.md#v6-hdr10-auto-comparison) · [中文路径对照](../../docs/v8-handoff.md#区分模式和写表路径)

[Research record](../../docs/hdr-auto-fix.md) · [Original Gamma V2 notes](README-gamma-v2.zh-CN.md)
