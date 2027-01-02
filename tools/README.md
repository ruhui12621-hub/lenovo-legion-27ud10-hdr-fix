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
| [27UD-10 symbols](aeon-decompiler/presets/symbols_27ud10.json) | `TARGET-SPECIFIC` | These addresses seed function discovery, label data and specify [register-based prototypes](aeon-decompiler/README.md#调用约定与函数原型). Start without `--symbols` on unknown builds. Create a new preset from verified addresses. |
| MSI X24 [FW.033](aeon-decompiler/presets/symbols_msi_273qp_x24_033.json) and [FW.120](aeon-decompiler/presets/symbols_msi_273qp_x24_120.json) | `TARGET-SPECIFIC` | Use the matching MAG 273QP QD-OLED X24 build. [Compare the exports and replay the numeric helpers](../docs/mst9u6-comparison.md#reproduce-offline) before interpreting floating-point calls. |
| [Patch engine](aeon-patchkit/mstar_patch_engine.py) | `CONFIGURABLE` | Set `main_start`, `runtime_base`, `main_crc_offset` and `package_crc_offset` in the JSON spec. Omission uses 27UD-10 defaults. Use `null` for an absent CRC. See format limits below. |
| [V10 patch spec](aeon-patchkit/examples/v10_patch_spec.json) | `TARGET-SPECIFIC` | Reuse the JSON structure. Derive the source hash, expected bytes, runtime addresses, table sources and edits for the new image. |
| [Differential runner](aeon-patchkit/diff_emu.py) | `CONFIGURABLE` | Set the format, load address, memory size, entry, state, sweep and observations. Use `--expect-diff` for an exact set of changed inputs. With `--stop-at`, compare destinations instead of return `r3`. For callbacks, use `--setup-entry` and `--trace-indirect` to check actual `jalr` destinations. A timeout is incomplete. |
| [Emulator](../research/vendor/aeon/aeonemu.py) | `GENERIC` CPU / `ADAPTER` peripherals | Reuse supported AEON R2 instructions. Direct `CPU(...)` installs fixed-address RIU stubs. For a different build, clear or replace those stubs and model the services it calls. The differential runner clears them unless `--riu-27ud10` is set. |

**Image format limits.** The engine looks for the MStar `BE AD DE` marker within the first 64 KiB of the main image. It assumes raw DEFLATE, a six-byte footer and the supported CRC scheme. Compressed edits must fit an equal-length local rewrite. Sector reporting uses 4 KiB units. A different container, compression method or checksum algorithm needs code changes.

**Address conventions.** `main_start` and CRC offsets are Flash file offsets. Patch addresses, branch targets and emulator PCs are runtime addresses. Use the same load address for JSON `runtime_base`, decompiler `--base` and simulator `--runtime-base`. In `diff_emu.py`, `--base` names the original **file**. Its auto mode treats an 8 MiB file as Flash. Use `--format runtime` for decoded bytes or `--format flash --main-start ...` for another Flash layout.

## Device access

[ISP entry, framing and exit](../docs/isp.md) · [Supported connections](../docs/reproduce.md#firmware-and-gpu-compatibility) · [Backup guide](../docs/backup.md)

| Component | Scope | What to reuse or adapt |
| --- | --- | --- |
| [`IspTransport` and `MstarIspClient`](../src/mstar_isp.py) | `GENERIC` | MStar framing and compatible read commands with three-byte SPI addresses. |
| [Windows AMD ADL](../src/isp_adl.py) and [Linux i2c-dev](../src/isp_linux.py) | `ADAPTER` | Use the [transport contract](../docs/isp.md#porting-a-driver) and [route tests](../src/README.md#testing-a-driver-change). Linux launcher checks are experimental. |
| [`flash_link`](aeon-patchkit/isp_transport.py) and [writer](../src/mst9u6_flash.py) | `TARGET-SPECIFIC` | Require the 27UD-10 geometry, prefix and validated sector plans. |
| [EDID check](check_adl_route.py) and [reader source](ADLMstarFullFirmwareReader.cpp) | `TARGET-SPECIFIC` | [Build the current reader](../docs/backup.md#build-the-windows-reader) for a two-pass backup. The [older binary](../research/reference/README.md) predates the current guards. |
| [HDR status probe](hdr_status_probe.py) | `TARGET-SPECIFIC` | Windows display and DDC/CI queries. Adjust the `LEN68CE` filter and VCP codes for another monitor. |

## Which tests apply?

Keep the original sample as a regression control. A pass on that sample covers the tested tool behavior. Use the new candidate and its own expected results to establish compatibility.

| Test | Reusable checks | Target-specific coverage |
| --- | --- | --- |
| [test_prototypes.py](aeon-decompiler/test_prototypes.py) | 64-bit register order, typed calls and soft-float results | Native decompiler and 27UD-10 factory image. |
| [test_discovery.py](aeon-decompiler/test_discovery.py) | Instruction boundaries, bounded jump tables and direct calls inside cases | Synthetic AEON R2 programs at different load addresses. No firmware or symbol preset required. |
| [test_tools.py](aeon-patchkit/test_tools.py) and [test_sleigh_vs_emu.py](aeon-patchkit/test_sleigh_vs_emu.py) | Assembly, cross-references, incomplete runs and instruction semantics | The factory mode sweep and direct CALL addresses use the 27UD-10 factory image. |
| [test_patchkit.py](aeon-patchkit/test_patchkit.py) and [test_reader.cpp](test_reader.cpp) | Synthetic layout, simulated ISP and mock ADL responses | The writer and reader tests model the existing hardware assumptions. They do not exercise a physical driver. |
| [Runtime fixtures](../research/runtime_fixtures.py) and [HDR10 mode experiment](../research/verify_hdr10_modes.py) | Follow the pattern of initializing state, tracing calls and comparing writes. | Rebuild the memory map, service stubs, modes and expected outputs for another build. The HDR10 experiment builds its own controls from the factory sample. |
| [Release reproduction](../docs/reproduce.md) | Reuse the procedure where applicable. | Historical hashes, sector plans and HDR assertions belong to their release. |
