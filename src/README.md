# Official source

- **Dual v1.0.1** uses [launch_mst9u6_dimming_auto.py](launch_mst9u6_dimming_auto.py) and [mst9u6_hdr_dimming_auto.py](mst9u6_hdr_dimming_auto.py).
- **HDR Auto Fix V8** uses the [two-target updater](v8/README.md). Option 1 embeds the original Dual v1.0.1 image and option 2 embeds the linear-table V8 image.
- Both updaters share [mst9u6_flash.py](mst9u6_flash.py) for device checks, Flash access, write guards, and verification. [mst9u6_hdr_repair.py](mst9u6_hdr_repair.py) contains the shared firmware and checksum routines.

[Build and verification instructions](../docs/build-release.md) · [Older versions](../archive/README.md)
