# Reference firmware and read-only reader

| File | Purpose | SHA-256 |
| --- | --- | --- |
| [`original-8m.bin`](original-8m.bin) | Exact original 8,388,608-byte Flash image used for the offline research | `aa4284d0e4117760b77be1b2447a08244858262a7c9475f52fe966c3dab3fafc` |
| [`MstarFullFirmwareReader.exe`](MstarFullFirmwareReader.exe) | Read-only Windows x64 acquisition program, rebuilt from the original reader source | `cb4d3c42f6bf78faafbb6dbd0aaf7b23ae62382f25039533b75661a50cc3434d` |

Use `original-8m.bin` for the offline extraction, patch builder, and simulator. The repair EXE checks the connected monitor's live Flash and requires no backup file. This reference belongs to the tested firmware build. A backup for a particular monitor comes from that monitor.

The unsigned reader works over direct AMD HDMI on ADL adapter `0`, display `4`. It checks the Flash ID, reads all 8 MiB twice, and compares the two passes. Entering and exiting ISP may briefly interrupt the display. The backup guide explains how to check the route, verify the new dump, or build the reader yourself. [Backup guide](../../docs/backup.md) · [Reader source](../../tools/ADLMstarFullFirmwareReader.cpp)

The original image is vendor firmware and is outside the repository's 0BSD software license grant.
