# Official source

- **Dual v1.0.1** uses [launch_mst9u6_dimming_auto.py](launch_mst9u6_dimming_auto.py) and [mst9u6_hdr_dimming_auto.py](mst9u6_hdr_dimming_auto.py).
- **HDR Auto Fix V10 (latest)** uses the [two-target updater](v10/README.md). Option 1 embeds the original Dual v1.0.1 image and option 2 embeds the V10 image (strictly linear HDR10 1D LUTs + D65 white point). Earlier V8/V9 sources are kept in [`v8/`](v8/README.md) and [`v9/`](v9/README.md) as build dependencies. Keep the [historical builders](../archive/hdr-auto/) and [SPI model](../archive/legacy-patches/mst9u6_test_flash.py) in place for offline reconstruction and testing.
- Both updaters share [mst9u6_flash.py](mst9u6_flash.py) for device checks, Flash access, write guards, and verification. [mst9u6_hdr_repair.py](mst9u6_hdr_repair.py) contains the shared firmware and checksum routines.

[Build and verification instructions](../docs/build-release.md) · [Older versions](../archive/README.md)
