# AEON R2 / MStar Patchkit

Run from the repository root with Python 3.12. For the original 27UD-10 sample, the following commands need only the repository and Python. The [decompiler](../aeon-decompiler/README.md) uses its own native runtime.

## Extract, edit and compare

```powershell
$kit = "tools/aeon-patchkit"
$dump = "research/reference/original-8m.bin"
python "$kit/mstar_patch_engine.py" -i $dump --runtime-out work/before.bin
python "$kit/aeon_asm.py" --pc 0x2956CE --asm "bg.jal 0x29D4BC"
python "$kit/mstar_patch_engine.py" -i $dump -s "$kit/examples/v10_patch_spec.json" -o work/candidate.bin --runtime-out work/after.bin
```

The two runtime files are for disassembly and emulation. The candidate is a Flash image. This [example](examples/v10_patch_spec.json) produces the same runtime as V10 using a slightly different compressed representation. It is not a published updater input. To check the sample's V10 behavior, run `python research/verify_dual_audit.py --research --patched work/candidate.bin`.

For another version use `-s layout.json --runtime-out work/before.bin` with only the applicable layout fields, then add edits for that version. Example defaults:

```json
{
  "main_start": "0x40080",
  "runtime_base": "0x200000",
  "main_crc_offset": "0x10014",
  "package_crc_offset": "0x1D0C40"
}
```

- Numbers can be JSON integers or hex strings. Use `null` for a CRC field absent from the format. The engine finds the compression marker within the first 64 KiB of the main image. It assumes raw DEFLATE, a six-byte footer and the MStar CRC scheme.
- Each edit uses a runtime `address` and one of `asm`, `raw_hex`, `float32_le` or `copy_from` with `length`. Copy sources refer to the original runtime. Use `expect_hex` for an original instruction or `base_sha256` for a specific input. The engine verifies the decoded candidate against the requested edits.
- Use `--base` and `--ram` in the decompiler when the memory map changes. The released V10 addresses and tests are specific to that build.

## Adapt a driver

Implement `IspTransport.open()`, `close()` and `xfer(tx, rx_len)` in [isp_transport.py](isp_transport.py). Send the payload to I²C address `0x49`. Return exactly `rx_len` bytes, including `b""` for send-only. The Windows AMD adapter adds the address byte. Linux passes the address separately.

Use `MstarIspClient` for readback. On an open ISP session, `verify_readonly_transport(client, probe_size=...)` compares two reads of the requested range, default 4 KiB. A probe only checks that range. For the existing 27UD-10 writer, `flash_link(open_transport, read_edid, update)` connects the same-route EDID callback and a matching update plan to the shared SPI implementation. The caller manages the transport, session lock and user confirmation. The published EXE still uses its original AMD route.

Run `python tools/aeon-patchkit/test_patchkit.py` for a synthetic alternate layout and a simulated driver. No hardware is accessed.
