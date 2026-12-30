# Reference firmware and read-only reader

| File | Purpose | SHA-256 |
| --- | --- | --- |
| [`original-8m.bin`](original-8m.bin) | Exact original 8,388,608-byte Flash image used for the offline research | `aa4284d0e4117760b77be1b2447a08244858262a7c9475f52fe966c3dab3fafc` |
| [`MstarFullFirmwareReader.exe`](../../tools/windows/MstarFullFirmwareReader.exe) | Read-only Windows x64 acquisition program with progress for both passes | `72bbe4fcc7901a77c3ff7507a484364b7c8de45fb958524db289fbe28f1ba1e0` |

Use `original-8m.bin` for the offline extraction, patch builder, and simulator. V11 verifies live Flash independently. This reference belongs to the tested firmware build. A backup for a particular monitor comes from that monitor.

The **older unsigned binary** predates the current reader safeguards. It can leave a `.bin` after just one pass. For a new backup, [build the current reader](../../docs/backup.md#build-the-windows-reader) and require both passes to agree.

The reader works over direct AMD HDMI on ADL adapter `0`, display `4`. It checks the Flash ID, reads all 8 MiB twice, and compares the two passes. Both passes report progress every 64 KiB. Entering and exiting ISP may briefly interrupt the display. The backup guide explains how to check the route, verify the new dump, or build the reader yourself. [Backup guide](../../docs/backup.md) · [Reader source](../../tools/ADLMstarFullFirmwareReader.cpp)

The original image is vendor firmware and is outside the repository's 0BSD software license grant.
