# AEON R2 / MStar patching guide for agents

Choose the rows that match **what changed**. The [tool map](tools/README.md) labels components `GENERIC` (reuse), `CONFIGURABLE` (supply target values), `TARGET-SPECIFIC` (re-analyze for a new target) or `ADAPTER` (implement missing support).

| Task | Reuse | Work for this target |
| --- | --- | --- |
| Change behavior on a known build | Matching layout, symbols and fixtures | Trace the affected paths, edit the candidate and compare intended changes with controls. |
| New firmware version, same monitor | AEON R2 tools and compatible MStar format support | Check the layout and RAM map. Relocate functions, data, hardware stubs and test inputs, even if the model name matches. |
| Different monitor or controller | Components whose ISA, image format or ISP protocol matches | Identify the CPU and image format first. See the [Lenovo and MSI offline comparison](docs/mst9u6-comparison.md). For device access, check the display route, bridge, Flash geometry and writer assumptions separately. |
| Only the GPU, OS or driver changed | The same firmware, edits and sector plan on the same device | [Port the transport](#driver-only). No decompilation or firmware rebuild is needed. |
| Reproduce a historical release | [V10 reproduction](docs/reproduce.md) | Use the matching build, hashes and release tests. Those expectations belong to that release. |

## Offline firmware work

Run from the repository root with Python 3.12. Offline work needs no GPU, ISP connection or Flash session.

1. **Decode the image.** For a Flash dump, use [Patchkit](tools/aeon-patchkit/README.md#extract-edit-and-compare). Supply a layout for the target. Omitted fields inherit 27UD-10 values. If you already have a decoded runtime, start at step 2.
2. **Locate the behavior.** Configure the [decompiler runtime](tools/aeon-decompiler/README.md) with `AEON_RUNTIME` if installed elsewhere. For an unknown build, omit the 27UD-10 symbols. Trace strings, register writes and callers. Function discovery and pseudo-C references are heuristic. Check `xrefs.json` direct `call_sites` against disassembly. Multiple pseudo-C callers can share a single instruction.
3. **Build a separate candidate.** Use runtime addresses and expected original bytes in the patch spec. Assemble branches at their actual PCs. Compare the decoded before/after bytes and affected functions with the intended edits.
4. **Check the result.** Use [diff_emu.py](tools/aeon-patchkit/README.md#compare-behavior) on the before/after runtimes. Sweep the intended inputs and controls. Adapt a [fixture](research/runtime_fixtures.py) to the target and run it on the actual candidate. For a LUT change, check the resulting writes as well as the branch destination. Report what was simulated and what remains untested. [Worked examples](docs/dual-verification-workflow.md)

### Command template for a compatible Flash dump

Prepare `layout.json` with the target layout, including `runtime_base`. Set `$ram` to the target's comma-separated `start:size` ranges. For example, a synthetic map could use `$ram = "0x140000:0x1000,0x150000:0x1000"`. After locating the edit, copy the layout fields into `edits.json` and add `patches`. The two invocations read independent specs.

```powershell
$kit = "tools/aeon-patchkit"
$dec = "tools/aeon-decompiler"
$base = (Get-Content -Raw layout.json | ConvertFrom-Json).runtime_base
python "$kit/mstar_patch_engine.py" -i dump.bin -s layout.json --runtime-out work/before.bin
python "$dec/aeon_export.py" -i work/before.bin -o work/before --base $base --ram $ram

# After analysis, build and inspect the candidate with the same memory map.
python "$kit/mstar_patch_engine.py" -i dump.bin -s edits.json -o work/candidate.bin --runtime-out work/after.bin
python "$dec/aeon_export.py" -i work/after.bin -o work/after --base $base --ram $ram
```

## Driver only

Select an existing [transport or adapter](tools/README.md#device-access) for the actual display route. For a missing backend, implement `IspTransport.open()`, `close()`, `xfer(tx, rx_len)` and same-route `read_edid()`. Register a [display route](src/isp_route.py) and run [the launcher tests](src/test_isp_routes.py). Exercise the framing with the [model](tools/aeon-patchkit/test_patchkit.py). On the intended device, verify the route, chip and repeatable reads. Reuse `flash_link` only when the existing writer's geometry and prefix assumptions match. Device writes need a matching source and an approved sector plan.
