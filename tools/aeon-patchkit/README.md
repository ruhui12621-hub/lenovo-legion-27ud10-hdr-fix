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

## Compare behavior

Run `python tools/aeon-patchkit/test_tools.py` for offline regressions and `python tools/aeon-patchkit/test_sleigh_vs_emu.py` with the [decompiler dependencies](../aeon-decompiler/README.md). The assembler checks decoded operands as well as instruction lengths. Following the bundled ISA table and emulator, the six `bg.b*i` comparisons take a signed five-bit immediate (-16 to 15), including unsigned comparisons after sign extension.

For the 27UD-10 sample, start at the mode test and stop **before** either successor. The V10 example above changes the destination for 253 inputs, including 4. The original selects the static path for 1, 2 and 3.

```powershell
python "$kit/diff_emu.py" --base work/before.bin --candidate work/after.bin --format runtime --entry 0x2956CE --sweep r3=0..255 --stop-at 0x2953DB --stop-at 0x2956D6 --json-out work/modes.json
python research/verify_hdr10_modes.py
```

- Add `--expect-diff 0` for an Auto-only candidate. The command returns 1 for a different set of changed inputs. Use `none` for equivalence, or a comma list or inclusive range. Without an expectation, completed comparisons are informational. Incomplete runs return 2 and have `"same": null` in JSON.
- For callbacks, `--setup-entry ADDR` runs initialization once per image per input. It shares the step budget with the main entry, keeps memory changes and restores the initial general registers. Stop PCs apply to the main entry. Add `--trace-indirect` to compare executed `jalr` pairs including setup. JSON `observed_calls` gives the site and destination in execution order. Trace runs include the runtime SHA-256 and load address for [import into the decompiler](../aeon-decompiler/README.md#批量验证动态目标). [Timer example](../aeon-decompiler/README.md#用仿真核对回调)
- Default comparison uses return `r3`. With `--stop-at` it uses the destination PC instead. Both include `--watch-mem 0xADDR:size` and `--watch-call 0xADDR` if given. A matched stop identifies the path only. Use the upstream fixture to check actual writes.
- `--format auto` treats an 8 MiB file as Flash. Use `--format runtime` for a raw image of that size, or `--format flash --main-start ...` for another Flash layout. Set `--runtime-base`, `--memory-size` and optionally `--init-reg r1=...`. The emulator reserves `r9` for return. The 27UD-10 RIU stubs require `--riu-27ud10`. Other builds can supply `--stub-call address=value`.
- [The upstream fixture](../../research/verify_hdr10_modes.py) builds two branch-only controls in memory from the original sample. It injects HDR10 metadata and one valid calibration record, then compares all 3,072 masked writes for picture modes 0 and 4 on window 0. The Auto-only control preserves mode 4. Forcing the static path changes both modes. These controls isolate selection and do not include V10’s table edits. Neither experiment measures panel output.

## Adapt a driver

Implement `open()`, `close()` and `xfer(tx, rx_len)` on [IspTransport](../../src/mstar_isp.py). [isp_transport.py](isp_transport.py) re-exports the shared client and adapters for existing scripts. Send the payload to I²C address `0x49`. Return exactly `rx_len` bytes, including `b""` for send-only. The Windows AMD adapter adds the address byte. Linux passes the address separately.

For a live launcher, implement `read_edid()` on the same open handle. Return the raw 128-byte base block. Register a stable route name, a fresh transport factory and a host guard in [isp_route.py](../../src/isp_route.py). Routes default to read-only. Test [confirmation and reconnection](../../src/README.md#testing-a-driver-change) before enabling writes. The selector and standalone updater share this path.

Use `MstarIspClient` for readback. On an open ISP session, `verify_readonly_transport(client, probe_size=...)` compares two reads of the requested range, default 4 KiB. A probe only checks that range. For the existing 27UD-10 writer, `flash_link(open_transport, read_edid, update)` connects the same-route EDID callback and a matching update plan to the shared SPI implementation. The caller manages the transport, session lock and user confirmation. The published EXE still uses its original AMD route.

Run `python tools/aeon-patchkit/test_patchkit.py` for a synthetic alternate layout and a simulated driver. No hardware is accessed.
