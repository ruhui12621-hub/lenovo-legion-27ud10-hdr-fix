# Read-only acquisition and diagnostics

| Tool | Purpose |
| --- | --- |
| [check_adl_route.py](check_adl_route.py) | Checks the AMD ADL display route |
| [hdr_status_probe.py](hdr_status_probe.py) | Records Windows HDR and readable display status |
| [ADLMstarFullFirmwareReader.cpp](ADLMstarFullFirmwareReader.cpp) · [Windows executable](windows/MstarFullFirmwareReader.exe) | Reads the full 8 MiB Flash twice. Build from source for EDID, session lock and delayed finalization checks |

[AEON decompiler setup and strict export](aeon-decompiler/README.md) · [Generic AEON R2 / MStar Patchkit (mini-assembler, declarative patch engine, ISP transport)](aeon-patchkit/README.md)

Entering ISP for a read can briefly interrupt the display. [Backup guide](../docs/backup.md) · [Research reference image](../research/reference/README.md)
