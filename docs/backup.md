# Optional Flash backup

[Task index](../README.md#documentation) · [Read an original backup](#read-an-original-backup) · [Check the HDMI route](#check-the-hdmi-route) · [ISP stages and journal](isp.md)

**Save your own unit's 8 MiB dump before updating.** The V11 selector verifies live Flash independently. It has no backup or factory-restore function. For offline reproduction use the [bundled reference](../research/reference/README.md). A sample from another unit cannot replace your backup.

## Verify an existing backup

In PowerShell, run one command from the V11 download folder. Replace `original-backup.bin` with your path. Both commands work offline. Choose the intended target with `--target v10` or `--target dual`.

```powershell
.\Lenovo-27UD10-HDR-Select-V11.exe --target v10 --check-backup '.\original-backup.bin'
```

`--check-backup` requires an 8 MiB file, valid known checksums and a recognized prefix. `First 1,908,736 bytes only` means the remaining bytes differ from the reference. V11 leaves those bytes untouched. Keep the entire original file.

```powershell
.\Lenovo-27UD10-HDR-Select-V11.exe --target dual --verify-reference '.\original-backup.bin'
```

`--verify-reference` also requires an exact full-file match with a known source. `Exact 8 MiB image` identifies that source. If a change is needed, the selector checks the resulting candidate. Neither command tests a cable or the live device.

For the historical standalone Dual EXE use [its verification command](build-release.md#verify-locally-without-a-monitor).

## Read an original backup

Use the [current reader source](../tools/ADLMstarFullFirmwareReader.cpp) for a new backup. It enters MStar ISP, reads the Flash twice, and compares the two passes. ISP exit may briefly reinitialize the display. Its SPI operations identify and read the chip. The bridge handshake and exit are separate operations.

The [reference files page](../research/reference/README.md) includes a prebuilt Windows x64 reader and its SHA-256. The prebuilt reader predates the safety checks on main. Build the current reader below to enforce EDID validation before ISP, the shared ISP lock, rejection of all-zero/all-FF dumps and finalization only after both passes agree. The older binary can create a .bin after only one pass. Never use a partial file or a uniform dump.

### Check the HDMI route

The current reader and V11 Windows selector both use fixed AMD ADL indices `adapter=0`, `display=4`. These indices can differ from the display numbers shown in Windows Settings. On a PC with multiple monitors of this model, disconnect the others before the route check so the model match identifies your intended monitor. Use the same connections for the route check and the reader.

From the repository root, with Python installed, run the [EDID-only route check](../tools/check_adl_route.py).

```powershell
python tools/check_adl_route.py
```

Continue only if it reports `ADL route matched` for your monitor. It checks the model and EDID checksum on that exact route without entering ISP or reading Flash. If the check fails, confirm the direct AMD HDMI connection and retry. A setup requiring different ADL indices needs a different build. The [ISP handshake and device checks](isp.md#entry-and-read-transactions) occur later, inside the reader or selector.

### Build the Windows reader

Install the **Desktop development with C++** workload in Visual Studio or Visual Studio Build Tools. Open an **x64 Native Tools Command Prompt** at the repository root and run the following command.

```cmd
cl /nologo /EHsc /std:c++17 /O2 /utf-8 tools\ADLMstarFullFirmwareReader.cpp /Fe:MstarFullFirmwareReader.exe bcrypt.lib
```

### Save and verify the dump

1. Close HDRReset and other monitor tools. Keep the computer, monitor, and HDMI connection active throughout both passes. Run the newly built `MstarFullFirmwareReader.exe` from a writable directory.
2. Wait for both passes. The reader prints progress every 64 KiB for each pass, with a separate percentage and elapsed time. `Pass 2: 0/128` marks the start of the comparison pass. The first pass took about 14 minutes in the reference capture. After both passes agree, the current reader finalizes a timestamped `MstarFullRead_*.bin` and a text log beside the executable. Use the dump only after the final `PASS`, with exactly **8,388,608 bytes**, `Byte differences=0`, and matching SHA-256 values. Retain a copy separately.
3. [Verify the backup offline](#verify-an-existing-backup) if you want to check its compatibility. You can also compare the file's SHA-256 with the [verified original hash](technical.md#image-hashes). A successful read can belong to a different firmware version.

```powershell
Get-FileHash -Algorithm SHA256 .\MstarFullRead_YYYYMMDD_HHMMSS.bin
```

Use your own monitor's dump for an optional backup of that unit. The date in the example filename is a placeholder. Store personal dumps privately because Flash can contain device-specific data.

## Inspect the running display

The separate [Windows status probe](../tools/hdr_status_probe.py) records refresh rate, HDR state, output, and readable DDC/CI registers. It can help establish whether the link and monitor firmware still respond during a brightness test. It cannot measure panel luminance or prove that the internal gain register stayed fixed. For optional status logging without entering ISP, run the following command and record any physical measurements independently.

```powershell
python tools/hdr_status_probe.py --minutes 46 --interval 5 --csv .\hdr-status.csv
```
