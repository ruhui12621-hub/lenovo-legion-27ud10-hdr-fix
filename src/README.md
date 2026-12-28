# Official source

- **Dual v1.0.1** uses [launch_mst9u6_dimming_auto.py](launch_mst9u6_dimming_auto.py) and [mst9u6_hdr_dimming_auto.py](mst9u6_hdr_dimming_auto.py).
- **Selector V11** uses the [two-target updater](v10/README.md) with unchanged V10 release images. Option 1 embeds the original Dual v1.0.1 image and option 2 embeds the V10 image (strictly linear HDR10 1D LUTs + D65 white point). Earlier V8/V9 sources are kept in [`v8/`](v8/README.md) and [`v9/`](v9/README.md) as build dependencies. Keep the [historical builders](../archive/hdr-auto/) and [SPI model](../archive/legacy-patches/mst9u6_test_flash.py) in place for offline reconstruction and testing.
- Both updaters share [mst9u6_flash.py](mst9u6_flash.py) for device checks, Flash access, write guards, and verification. [mst9u6_hdr_repair.py](mst9u6_hdr_repair.py) contains the shared firmware and checksum routines.

[Build and verification instructions](../docs/build-release.md) · [Older versions](../archive/README.md)

## Display routes

The Dual and V11 launchers resolve a [DisplayRoute](isp_route.py) once. Its factory opens a fresh transport for each session and each post-reset EDID attempt. The selected route name, validated EDID, source and target fingerprints and sector order must still match after confirmation. A failed open or changed display stops the update. There is no fallback to another driver or port.

| Live route | Selection | Scope |
| --- | --- | --- |
| [AMD ADL](isp_adl.py) | Default or `--backend adl` on Windows | Original adapter 0, display 4. Direct HDMI. Checks and writes with the existing [Windows mutex and sleep guard](isp_host.py). |
| [Linux i2c-dev](isp_linux.py) | `--backend linux-i2c --bus N` on Linux | Experimental checks only. Use `--check` or `--check-full`. The launcher rejects updates before opening the bus. No bus scan. |

For Linux, identify the monitor's DDC bus independently. Replace `N` with the verified bus number. An ISP check can interrupt the picture. Do not probe unrelated buses. Hardware compatibility has only been simulated for this adapter.

```sh
python3 src/v10/launch_select.py --target v10 --backend linux-i2c --bus N --check
```

The [protocol client](mstar_isp.py) handles MStar framing. The [reader](mst9u6_hdr_repair.py) validates the 128-byte LEN68CE EDID and restricts sector reads. The [writer](mst9u6_flash.py) borrows the open transport, checks the device and firmware, enforces the sector plan and verifies the result. Only the adapter knows how the driver encodes an I²C address. The separate Windows backup reader and historical download packages have not changed.

## Testing a driver change

Run `python src/test_isp_routes.py` from the repository root. For both selector traces, first generate the images with `python src/v10/gen_flash_select.py`. The tests reproduce the factory-to-Dual and factory-to-V10 ADL transactions from commit `2b3cbd3`. Each digest covers the sequence of context IDs, send lengths, requested read lengths and sent bytes. The mock also checks the adapter, display and ADL flags. It checks the final 8 MiB images separately.

The same suite exercises an in-memory non-ADL update through the real launcher, a Linux check with simulated ioctls, reconnects, lock and sleep failures, short replies and a mid-write disconnect. See the [V10 test sequence](v10/README.md#build-and-verify) for all transitions and fault cases. These tests use no physical display.
