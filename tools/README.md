# Firmware tools

[Choose a task](../AGENTS.md) · [Decompiler setup](aeon-decompiler/README.md) · [Patchkit commands](aeon-patchkit/README.md) · [27UD-10 reference image](../research/reference/README.md)

The labels apply to **components**. A file can contain both a reusable interface and a device-specific implementation.

| Label | What to do |
| --- | --- |
| `GENERIC` | Reuse the implementation within the stated architecture or protocol. |
| `CONFIGURABLE` | Supply the target's layout, addresses or inputs through existing options. |
| `TARGET-SPECIFIC` | Use the supplied values only for a matching target. On a new build, locate the equivalents and verify them. |
| `ADAPTER` | Reuse an existing backend when it fits. Otherwise implement the missing interface or model. |

## Offline analysis and patching

| Component | Scope | What carries over and what changes |
| --- | --- | --- |
| [Disassembler](../research/vendor/aeon/aeondis.py), [ISA table](../research/vendor/aeon/isa_r2.json), [assembler](aeon-patchkit/aeon_asm.py), [SLEIGH](aeon-decompiler/sleigh/) | `GENERIC` | AEON R2. The assembler covers a subset. Extend it and test the encoding if an instruction is missing. |
| [Decompiler](aeon-decompiler/aeon_export.py) and [language loader](aeon-decompiler/aeon_language.py) | `CONFIGURABLE` | Feed a decoded runtime. Set `--base` and `--ram start:size,...` even when omitting symbols if the defaults differ. Discovery assumes a reset entry at base + `0x100`. Use [the discovery indices](aeon-decompiler/README.md#如何理解结果) to distinguish direct calls, address references and indirect candidates. Supply verified entry points via `--only` or a target preset when needed. |
| [27UD-10 symbols](aeon-decompiler/presets/symbols_27ud10.json) | `TARGET-SPECIFIC` | These addresses seed function discovery and label data. Start without `--symbols` on unknown builds. Create a new preset from verified addresses. |
| [Patch engine](aeon-patchkit/mstar_patch_engine.py) | `CONFIGURABLE` | Set `main_start`, `runtime_base`, `main_crc_offset` and `package_crc_offset` in the JSON spec. Omission uses 27UD-10 defaults. Use `null` for an absent CRC. See format limits below. |
| [V10 patch spec](aeon-patchkit/examples/v10_patch_spec.json) | `TARGET-SPECIFIC` | Reuse the JSON structure. Derive the source hash, expected bytes, runtime addresses, table sources and edits for the new image. |
| [Differential runner](aeon-patchkit/diff_emu.py) | `CONFIGURABLE` | Set the format, load address, memory size, entry, state, sweep and observations. Use `--expect-diff` for an exact set of changed inputs. With `--stop-at`, compare destinations instead of return `r3`. For callbacks, use `--setup-entry` and `--trace-indirect` to check actual `jalr` destinations. A timeout is incomplete. |
| [Emulator](../research/vendor/aeon/aeonemu.py) | `GENERIC` CPU / `ADAPTER` peripherals | Reuse supported AEON R2 instructions. Direct `CPU(...)` installs fixed-address RIU stubs. For a different build, clear or replace those stubs and model the services it calls. The differential runner clears them unless `--riu-27ud10` is set. |

**Image format limits.** The engine looks for the MStar `BE AD DE` marker within the first 64 KiB of the main image. It assumes raw DEFLATE, a six-byte footer and the supported CRC scheme. Compressed edits must fit an equal-length local rewrite. Sector reporting uses 4 KiB units. A different container, compression method or checksum algorithm needs code changes.

**Address conventions.** `main_start` and CRC offsets are Flash file offsets. Patch addresses, branch targets and emulator PCs are runtime addresses. Use the same load address for JSON `runtime_base`, decompiler `--base` and simulator `--runtime-base`. In `diff_emu.py`, `--base` names the original **file**. Its auto mode treats an 8 MiB file as Flash. Use `--format runtime` for decoded bytes or `--format flash --main-start ...` for another Flash layout.

## Device access

The [ISP module](../src/mstar_isp.py) is shared by Patchkit and the [source launchers](../src/README.md#display-routes). [Driver examples](aeon-patchkit/README.md#adapt-a-driver) · [Backup guide](../docs/backup.md)

| Component | Scope | What to reuse or adapt |
| --- | --- | --- |
| `IspTransport` and `MstarIspClient` | `GENERIC` | Reuse the transport contract and compatible MStar ISP read commands. The client uses three-byte SPI addresses. The default repeat-read probe covers the first 4 KiB. |
| `AdlIspTransport` and `LinuxI2cIspTransport` | `ADAPTER` | The Windows backend uses the existing AMD ADL route. The Linux launcher requires a `/dev/i2c-N` bus number and only allows read-only checks. Verify the actual DDC route. Other Windows backends such as NVIDIA or Intel need an implementation. |
| New transport | `ADAPTER` | Implement `open`, `close`, `xfer(tx, rx_len)` and same-route `read_edid()`. The payload excludes the address. ADL prepends `0x92`, while Linux passes the 7-bit address `0x49` separately. Return exactly `rx_len` bytes. |
| `flash_link` and [existing writer](../src/mst9u6_flash.py) | `TARGET-SPECIFIC` | The bridge reuses the 27UD-10 writer, including its 8 MiB geometry, 4 KiB erase units and prefix assumptions. A new transport alone does not port the writer or change the published EXE. |
| [ADL route check](check_adl_route.py), [reader source](ADLMstarFullFirmwareReader.cpp) and [Windows reader](windows/MstarFullFirmwareReader.exe) | `TARGET-SPECIFIC` | The source targets AMD adapter 0, display 4 and EDID `LEN68CE`. The reader compares two 8 MiB reads. Build from source for EDID, session lock and delayed finalization checks. Entering ISP can briefly interrupt the display. |
| [HDR status probe](hdr_status_probe.py) | `TARGET-SPECIFIC` | Reuse the Windows display queries. Adjust the `LEN68CE` filter and DDC/CI codes for another monitor. |

## Which tests apply?

Keep the original sample as a regression control. A pass on that sample covers the tested tool behavior. Use the new candidate and its own expected results to establish compatibility.

| Test | Reusable checks | Target-specific coverage |
| --- | --- | --- |
| [test_discovery.py](aeon-decompiler/test_discovery.py) | Instruction boundaries, bounded jump tables and direct calls inside cases | Synthetic AEON R2 programs at different load addresses. No firmware or symbol preset required. |
| [test_tools.py](aeon-patchkit/test_tools.py) and [test_sleigh_vs_emu.py](aeon-patchkit/test_sleigh_vs_emu.py) | Assembly, cross-references, incomplete runs and instruction semantics | The factory mode sweep and direct CALL addresses use the 27UD-10 factory image. |
| [test_patchkit.py](aeon-patchkit/test_patchkit.py) and [test_reader.cpp](test_reader.cpp) | Synthetic layout, simulated ISP and mock ADL responses | The writer and reader tests model the existing hardware assumptions. They do not exercise a physical driver. |
| [Runtime fixtures](../research/runtime_fixtures.py) and [HDR10 mode experiment](../research/verify_hdr10_modes.py) | Follow the pattern of initializing state, tracing calls and comparing writes. | Rebuild the memory map, service stubs, modes and expected outputs for another build. The HDR10 experiment builds its own controls from the factory sample. |
| [Release reproduction](../docs/reproduce.md) | Reuse the procedure where applicable. | Historical hashes, sector plans and HDR assertions belong to their release. |
