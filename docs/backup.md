# Read an original Flash backup

[Back to the repair quick start](../README.md) · [Research handoff](research-record.md)

The repair application expects an original 8 MiB `.bin` from the target monitor. The [full Flash reader source](../tools/ADLMstarFullFirmwareReader.cpp) is the one used to acquire the reference image. It reads the entire chip twice and compares the two passes. Entries and exits from MStar ISP change the monitor's operating state briefly. The reader sends Flash identification and read commands only.

## Build the Windows reader

You need the Desktop development with C++ workload for Visual Studio or the equivalent Build Tools. Open an **x64 Native Tools Command Prompt** at the repository root and run the following command.

```cmd
cl /nologo /EHsc /std:c++17 /O2 /utf-8 tools\ADLMstarFullFirmwareReader.cpp /Fe:MstarFullFirmwareReader.exe bcrypt.lib
```

The reader expects a direct HDMI connection to an AMD GPU and uses ADL adapter `0`, display `4`. Those indices are driver indices. Confirm that they refer to your 27UD-10 on your system before running the historical reader. It checks the Flash ID after entering ISP. The repair application's preflight separately checks the expected monitor EDID and live sector contents.

## Read and verify the backup

1. Close HDRReset and other monitor tools. Keep the computer, monitor, and HDMI connection active throughout both passes. Run `MstarFullFirmwareReader.exe`.
2. Wait for both passes. The reader produces a timestamped `MstarFullRead_*.bin` and a text log beside the executable. Use a dump only if the two passes complete, the file size is exactly **8,388,608 bytes**, and the log reports `Byte differences=0` with matching SHA-256 values. Retain a copy separately.
3. Compare the backup with the [required original SHA-256](technical.md#image-hashes). A successful full read can belong to a firmware image that this patch does not support. A hash mismatch will stop both the repair builder and the writer.

```powershell
Get-FileHash -Algorithm SHA256 .\MstarFullRead_YYYYMMDD_HHMMSS.bin
```

Use your own target monitor's dump for any physical write. The date in the example filename is a placeholder. Store the full dump privately because the Flash can contain device-specific data. The repaired image and the full original image are generated locally.

## Inspect the running display

The separate [Windows status probe](../tools/hdr_status_probe.py) records refresh rate, HDR state, output, and readable DDC/CI registers. It can help establish whether the link and monitor firmware still respond during a brightness test. It cannot measure panel luminance or prove that the internal gain register stayed fixed. For optional status logging without entering ISP, run the following command and record any physical measurements independently.

```powershell
python tools/hdr_status_probe.py --minutes 46 --interval 5 --csv .\hdr-status.csv
```
