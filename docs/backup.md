# Optional Flash backup

[Back to the repair quick start](../README.md) · [Research handoff](research-record.md)

The current repair app verifies live Flash against built-in fingerprints and runs without a backup file. This guide is for optionally saving the original 8 MiB `.bin` before flashing or using it for offline research. The app has no recovery function. [Verify an existing backup](#verify-an-existing-backup) · [Read an original backup](#read-an-original-backup)

To reproduce the published analysis, use the [included original firmware sample](../research/reference/README.md). Use the reader below to save a backup from your own monitor.

## Verify an existing backup

In PowerShell, open the folder containing the downloaded EXE. If your backup is in the same folder, replace `original-backup.bin` with its filename. You can also use its full path in quotes.

```powershell
.\Lenovo-27UD10-HDR-Dimming-Auto.exe --verify-reference '.\original-backup.bin'
```

For the current V10 source build use `Lenovo-27UD10-HDR-Select-V10.exe --target v10 --check-backup original-backup.bin` to check prefix compatibility offline. The command reports exact 8 MiB identity separately. Tail differences can occur outside the live write range. Use `--verify-reference` when an exact reference match is required. Neither command connects to a display.

For the standalone Dual command above, look for `Offline candidate verified.` This optional command checks the file and candidate hash locally. The normal repair checks the monitor's live Flash in its own sessions. Keep the backup even after a successful repair.

## Read an original backup

The [full Flash reader](../tools/ADLMstarFullFirmwareReader.cpp) is the tool used to acquire the reference image. It enters MStar ISP, reads the Flash twice, and compares the two passes. ISP exit may briefly reinitialize the display. The reader only sends Flash identification and read commands.

The [reference files page](../research/reference/README.md) includes a prebuilt Windows x64 reader and its SHA-256. The prebuilt reader predates the safety checks on main. Build the current reader below to enforce EDID validation before ISP, the shared ISP lock, rejection of all-zero/all-FF dumps and finalization only after both passes agree. The older binary can create a .bin after only one pass. Never use a partial file or a uniform dump.

### Check the HDMI route

The reader and repair EXE both use fixed AMD ADL indices `adapter=0`, `display=4`. These indices can differ from the display numbers shown in Windows Settings. On a PC with multiple monitors of this model, disconnect the others before the route check so the model match identifies your intended monitor. Use the same connections for the route check and the reader.

From the repository root, with Python installed, run the [EDID-only route check](../tools/check_adl_route.py).

```powershell
python tools/check_adl_route.py
```

Continue only if it reports `ADL route matched` for your monitor. It checks the model and EDID checksum on that exact route without entering ISP or reading Flash. If the check fails, confirm the direct AMD HDMI connection and retry. A setup requiring different ADL indices needs a different build. The reader identifies the Flash chip after entering ISP, and the repair EXE verifies the live Flash contents independently.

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
