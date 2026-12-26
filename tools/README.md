# Firmware tools

| Tool | Purpose |
| --- | --- |
| [AEON decompiler](aeon-decompiler/README.md) | Recover pseudo-C from a decoded runtime, with optional symbols |
| [AEON Patchkit](aeon-patchkit/README.md) | Extract a runtime, assemble instructions, repack a candidate or adapt a display driver |
| [check_adl_route.py](check_adl_route.py) | Checks the AMD ADL display route |
| [hdr_status_probe.py](hdr_status_probe.py) | Records Windows HDR and readable display status |
| [ADLMstarFullFirmwareReader.cpp](ADLMstarFullFirmwareReader.cpp) · [Windows executable](windows/MstarFullFirmwareReader.exe) | Reads the full 8 MiB Flash twice. Build from source for EDID, session lock and delayed finalization checks |

Entering ISP for a read can briefly interrupt the display. [Backup guide](../docs/backup.md) · [Research reference image](../research/reference/README.md)
