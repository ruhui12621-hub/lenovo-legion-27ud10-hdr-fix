# AEON R2 / MStar patching guide for agents

Choose the task below. A new firmware layout and a new GPU driver are independent changes. Work from the repository root with Python 3.12.

## New firmware or behavior change

1. **Extract the runtime.** Use [Patchkit](tools/aeon-patchkit/README.md). For a different layout, pass a JSON file with the image start, load address and applicable CRC offsets. The defaults are for the 27UD-10 sample.
2. **Find the code.** Use the [zero-JDK decompiler](tools/aeon-decompiler/README.md). Set `AEON_RUNTIME` if the native tools live elsewhere. For an unknown build, omit the 27UD-10 symbol preset. Use strings, I²C register writes and callers to relocate the behavior. Check `xrefs.json` direct `call_sites` against the disassembly. Function discovery and pseudocode references are heuristic.
3. **Build a separate candidate.** Put the relevant edits and expected original bytes in a JSON spec. Use the assembler for branches. The engine handles raw DEFLATE and CRCs. Compare the changed runtime, including the modified functions, with the intended edits.
4. **Exercise the changed behavior.** Use [diff_emu.py](tools/aeon-patchkit/README.md#compare-behavior) to sweep affected inputs and controls. Adapt the relevant [AEON fixture](research/runtime_fixtures.py) to the build and run it on the actual candidate. State what was simulated and what remains untested. See [worked examples](docs/dual-verification-workflow.md).

```powershell
$kit = "tools/aeon-patchkit"
$dec = "tools/aeon-decompiler"
python "$kit/mstar_patch_engine.py" -i dump.bin --runtime-out work/before.bin
python "$dec/aeon_export.py" -i work/before.bin -o work/before
python "$kit/mstar_patch_engine.py" -i dump.bin -s edits.json -o work/candidate.bin --runtime-out work/after.bin
python "$dec/aeon_export.py" -i work/after.bin -o work/after
```

## New GPU or OS driver

Implement `open`, `close` and `xfer` in [isp_transport.py](tools/aeon-patchkit/isp_transport.py). Use the same image and plan when only the transport changes. Test the framing on the [model](tools/aeon-patchkit/test_patchkit.py), then verify the route, chip and repeatable reads on the intended device. Reuse `flash_link` only for matching geometry. Device writes need a matching source and an approved sector plan.

## Existing release

Use [V10 reproduction](docs/reproduce.md) to rebuild the historical images. The fixed V10 hashes, HDR assertions and full release suite apply to that release only. Driver work does not require decompilation. Offline patching does not require a GPU, live ISP access or a flash session.
