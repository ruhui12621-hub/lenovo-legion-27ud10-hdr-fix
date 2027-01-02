# Official source

[Task index](../README.md#documentation) · [Offline checks](../docs/reproduce.md) · [Windows builds](../docs/build-release.md) · [Historical versions](../archive/README.md)

| Change | Start here |
| --- | --- |
| V12 selector menu and options | [`v12/launch_select.py`](v12/launch_select.py) and [selector file map](v12/README.md). Supersedes V11 ([`v10/`](v10/README.md)). |
| Firmware inputs and update plans | [`gen_flash_select.py`](v12/gen_flash_select.py) rebuilds the 13 sources and generates [`flash_select.py`](v12/flash_select.py). Keep [V8](v8/README.md), [V9](v9/README.md), [V10](v10/README.md), [historical builders](../archive/hdr-auto/) and the [SPI model](../archive/legacy-patches/mst9u6_test_flash.py) in place. |
| Standalone Dual v1.0.1 | [Launcher](launch_mst9u6_dimming_auto.py) and [builder](mst9u6_hdr_dimming_auto.py). The [audit count depends on the launcher](../docs/isp.md#what-v12-verifies). |
| Shared device access | [Route selection](isp_route.py) → [host guard](isp_host.py) → [protocol](mstar_isp.py) → [EDID and reads](mst9u6_hdr_repair.py) → [session and guarded writer](mst9u6_flash.py) |

## Display routes

[Connection support](../docs/reproduce.md#firmware-and-gpu-compatibility) · [Enter ISP and trace a transaction](../docs/isp.md#entry-and-read-transactions) · [Port a driver](../docs/isp.md#porting-a-driver)

The launchers select one [`DisplayRoute`](isp_route.py) for the entire operation. The [AMD ADL adapter](isp_adl.py) is the Windows default (`--backend adl`). The experimental [Linux adapter](isp_linux.py) requires an explicitly identified DDC bus and allows checks only. The launcher never scans or falls back to another route.

For Linux source checks, [generate the images](../docs/reproduce.md#generate-both-targets-and-all-sources) first. Replace `N` with the verified bus number. This enters ISP and can interrupt the picture. Only the simulated Linux path has been tested.

```sh
python3 src/v12/launch_select.py --target v12 --backend linux-i2c --bus N --check
```

## Testing a driver change

Run `python tools/aeon-patchkit/test_patchkit.py` and `python src/test_isp_routes.py` from the repository root. For both selector traces, first [generate the images](../docs/reproduce.md#generate-both-targets-and-all-sources). A fresh checkout skips the generated-image test. The tests reproduce the factory-to-Dual and factory-to-V10 ADL transactions from commit `2b3cbd3`. Each digest covers the sequence of context IDs, send lengths, requested read lengths and sent bytes. The mock also checks the adapter, display and ADL flags. It checks the final 8 MiB images separately.

The same suite exercises an in-memory non-ADL update through the real launcher, a Linux check with simulated ioctls, reconnects, lock and sleep failures, short replies and a mid-write disconnect. See the [full test sequence](../docs/reproduce.md#verify-switching-and-failure-handling) for all transitions and fault cases. These tests use no physical display.
