# AEON R2 / MStar firmware guide for agents

## Before investigating firmware behavior

Follow the [firmware analysis workflow](docs/firmware-analysis.md) even when the user wants **no firmware changes**. For 27UD-10 dimming, hidden menus or DDC/CI, read [previously tested controls](docs/research-record.md#previously-tested-dimming-controls), the [HDRReset evidence](docs/research-record.md#hdrreset-vcp-and-alternative-leads) and the [replay index](research/README.md) first.

For **27UD-10 HDR dimming and DDC/CI (HDR 拦截、计时器清零)**, read the [per-command gate table](docs/research-record.md#hdr-gating-by-vcp-command) and [failure controls](docs/research-record.md#where-a-reset-can-stop) before judging a workaround. For a fresh claim run `python research/verify_vcp_gates.py` on the reference as a baseline. Keep `0x36A03A` intact and reproduce the blocked `0x10` control. For each request record the caller, masks, return value or local branch, any settings write, reload and whether `0x37D2DE` cleared `0x48418E`. A rejected color operation can still allow a reset. The forced brightness fixture cannot establish HDR acceptance.

1. **Establish prior work before proposing solutions.** Check the relevant documentation, fixtures, scripts, commit history and available earlier investigations. Record known results, failed cases and the remaining question with sources. Preserve the order of multi-command tests. Treat a repeated result as a reproduction. A missing search hit cannot establish novelty.
2. **Run the native decompiler for fresh firmware analysis.** Decode the exact image, run `aeon_export.py --strict` in a new output directory and inspect the relevant pseudo-C. Record the command, image and runtime hashes, scope, exit status and output evidence. Use a full export for discovery. For a known, narrow question list the entries covered by `--only`. Label cached exports explicitly. Strings, disassembly and simulation alone do not count as a decompiler run.
3. **Verify the path.** Check addresses against instructions, resolve indirect calls and replay the relevant input with controls. Report side effects and distinguish inference, simulation and hardware evidence. If a required step fails, document the gap and limit the claim. Use the [report checklist](docs/firmware-analysis.md#report-checklist) before reporting completion.

A summary of published findings can cite its sources directly. Documentation-only edits, transport-only changes and release reproduction follow their respective scope. Investigating a new behavior during any of these tasks still requires the steps above.

## Choose a task

Choose the rows that match **what changed**. The [tool map](tools/README.md) labels components `GENERIC` (reuse), `CONFIGURABLE` (supply target values), `TARGET-SPECIFIC` (re-analyze for a new target) or `ADAPTER` (implement missing support).

| Task | Reuse | Work for this target |
| --- | --- | --- |
| Explain behavior without patching | [Research handoff](docs/research-record.md) and matching fixtures | Run the analysis above on the original input. Leave firmware and hardware untouched. |
| Change behavior on a known build | Matching layout, symbols and fixtures | Trace the affected paths, edit the candidate and compare intended changes with controls. |
| New firmware version, same monitor | AEON R2 tools and compatible MStar format support | Check the layout and RAM map. Relocate functions, data, hardware stubs and test inputs, even if the model name matches. |
| Different monitor or controller | Components whose ISA, image format or ISP protocol matches | Identify the CPU and image format first. See the [Lenovo and MSI offline comparison](docs/mst9u6-comparison.md). For device access, check the display route, bridge, Flash geometry and writer assumptions separately. |
| Only the GPU, OS or driver changed | The same firmware, edits and sector plan on the same device | [Port the transport](#driver-only). No decompilation or firmware rebuild is needed. |
| Reproduce a historical release | [V10 reproduction](docs/reproduce.md) | Use the matching build, hashes and release tests. Those expectations belong to that release. |

## Offline firmware work

Run from the repository root with Python 3.12. Offline work needs no GPU, ISP connection or Flash session.

1. **Decode the image.** For a Flash dump, use [Patchkit](tools/aeon-patchkit/README.md#extract-edit-and-compare). Supply a layout for the target. Omitted fields inherit 27UD-10 values. For an existing decoded runtime, verify its hash and provenance before step 2.
2. **Locate the behavior.** Configure the [decompiler runtime](tools/aeon-decompiler/README.md) with `AEON_RUNTIME` if installed elsewhere. For an unknown build, omit the 27UD-10 symbols. Trace strings, register writes and callers. Function discovery and pseudo-C references are heuristic. Check `xrefs.json` direct `call_sites` against disassembly. Multiple pseudo-C callers can share a single instruction.
3. **Only for requested patches, build a separate candidate.** Use runtime addresses and expected original bytes in the patch spec. Assemble branches at their actual PCs. Compare the decoded before/after bytes and affected functions with the intended edits.
4. **Check a patch.** Use [diff_emu.py](tools/aeon-patchkit/README.md#compare-behavior) on the before/after runtimes. Sweep the intended inputs and controls. Adapt a [fixture](research/runtime_fixtures.py) to the target and run it on the actual candidate. For a LUT change, check the resulting writes as well as the branch destination. Report what was simulated and what remains untested. [Worked examples](docs/dual-verification-workflow.md)

### Command template for a compatible Flash dump

Use fresh output paths for each run. For the original 27UD-10, use the [checked reference commands](docs/firmware-analysis.md#run-the-decompiler). For a different target, prepare `layout.json` with the target layout, including `runtime_base`. Set `$ram` to the target's comma-separated `start:size` ranges. For example, a synthetic map could use `$ram = "0x140000:0x1000,0x150000:0x1000"`. For patch requests, copy the layout fields into `edits.json` and add `patches` once the edit is located. The two invocations read independent specs.

```powershell
$kit = "tools/aeon-patchkit"
$dec = "tools/aeon-decompiler"
$base = (Get-Content -Raw layout.json | ConvertFrom-Json).runtime_base
python "$kit/mstar_patch_engine.py" -i dump.bin -s layout.json --runtime-out work/before.bin
if ($LASTEXITCODE) { throw "Extraction failed" }
python "$dec/aeon_export.py" -i work/before.bin -o work/before --base $base --ram $ram --strict
if ($LASTEXITCODE) { throw "Before export failed" }

# Stop here for analysis only. For a requested patch, keep the same memory map.
python "$kit/mstar_patch_engine.py" -i dump.bin -s edits.json -o work/candidate.bin --runtime-out work/after.bin
if ($LASTEXITCODE) { throw "Candidate build failed" }
python "$dec/aeon_export.py" -i work/after.bin -o work/after --base $base --ram $ram --strict
if ($LASTEXITCODE) { throw "After export failed" }
```

## Driver only

Select an existing [transport or adapter](tools/README.md#device-access) for the actual display route. For a missing backend, implement `IspTransport.open()`, `close()`, `xfer(tx, rx_len)` and same-route `read_edid()`. Register a [display route](src/isp_route.py) and run [the launcher tests](src/test_isp_routes.py). Exercise the framing with the [model](tools/aeon-patchkit/test_patchkit.py). On the intended device, verify the route, chip and repeatable reads. Reuse `flash_link` only when the existing writer's geometry and prefix assumptions match. Device writes need a matching source and an approved sector plan.
