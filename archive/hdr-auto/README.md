# Archived HDR Auto development

This directory holds the builders, loaders, test scripts, preset reports, and experiments for Gamma V2 and HDR Auto Fix V3–V7. The published checkouts remain available under the [historical release tags](../README.md). Use those tags to reproduce an older published EXE with its original file layout.

The [official V8 builder](../../src/v8/README.md) reuses the historical build functions to reproduce the exact V7 input and supported migration fingerprints. Generated reference images for V8 are written under `src/v8/`. Historical scripts that expect test images in the current directory should be run from the corresponding tagged checkout.

The report key `dv_mode_c` refers to the block at `0x37EE40`. Earlier reports called it `hdr_auto`. For ordinary HDR10 Auto, see the [V8 detector regression](../../src/v8/verify_gamma_v8.py) and [path comparison](../../docs/v8-handoff.md#区分模式和写表路径).

[Research record](../../docs/hdr-auto-fix.md) · [Original Gamma V2 notes](README-gamma-v2.zh-CN.md)
