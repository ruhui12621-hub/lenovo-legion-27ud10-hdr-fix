# Read-only acquisition and diagnostics

| Tool | Purpose |
| --- | --- |
| [check_adl_route.py](check_adl_route.py) | Checks the AMD ADL display route |
| [hdr_status_probe.py](hdr_status_probe.py) | Records Windows HDR and readable display status |
| [read_isp.py](read_isp.py) | Reads and prints the live Flash prefix fingerprint |
| [ADLMstarFullFirmwareReader.cpp](ADLMstarFullFirmwareReader.cpp) · [Windows executable](windows/MstarFullFirmwareReader.exe) | Reads the full 8 MiB Flash twice and compares the two passes |

Entering ISP for a read can briefly interrupt the display. [Backup guide](../docs/backup.md) · [Research reference image](../research/reference/README.md)
