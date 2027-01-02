# MStar ISP on the 27UD-10

[Task index](../README.md#documentation) · [Back up a monitor](backup.md) · [Firmware and GPU compatibility](reproduce.md#firmware-and-gpu-compatibility) · [Offline tests](reproduce.md#reproduce-the-published-images-offline)

**进入 ISP** · The selector enters ISP automatically for a live Flash check. The current selector and reader use the active HDMI route. Neither asks for a hidden OSD menu, a D6 standby transition or a separate handshake tool. Even read-only ISP can blank the picture and restart the scaler. Avoid it during timed brightness measurements.

## Choose the least access needed

| Question | Use | What the result establishes |
| --- | --- | --- |
| Does an existing file match? | [Offline backup checks](backup.md#verify-an-existing-backup) | Prefix compatibility or exact file identity. No monitor access. |
| Does the fixed HDMI route reach the expected model? | [EDID-only check](backup.md#check-the-hdmi-route) | One 128-byte base block. No ISP. Identical units can share an EDID. |
| Did a VCP command reset the timer? | [HDR gate replay](research-record.md#hdr-gating-by-vcp-command) | Simulated execution of the timer store. A [status probe](backup.md#inspect-the-running-display) can check live DDC/CI responsiveness only. |
| Does the selector recognize this monitor's Flash? | [V12 live checks](../README.md#supported-sources-and-switching) | `--check` samples sectors. `--check-full` also verifies the prefix. Both enter ISP and exit without programming Flash. |
| Do I have a complete copy of this unit? | [Build and run the full reader](backup.md#read-an-original-backup) | Two matching 8 MiB passes. The selector never creates a backup. |

## Entry and read transactions

The [V12 launcher](../src/v12/launch_select.py) selects a [route](../src/isp_route.py). [`interactive_update` and `run_session`](../src/mst9u6_flash.py) own the check and update sequence. For each session, [`main`](../src/mst9u6_flash.py) and `run_session` acquire the [host guard](../src/isp_host.py), open a transport, and validate the [same-route EDID](../src/mst9u6_hdr_repair.py) before the handshake.

On the verified Windows path, [`AdlIspTransport`](../src/isp_adl.py) calls `ADL2_Display_DDCBlockAccess_Get` on adapter 0, display 4. Send-only calls use option `0x00`. A combined send/read uses `0x10`. The adapter requires a successful return code and the exact requested length.

The table shows the hex bytes for identification and a page read. [`MstarIspClient`](../src/mstar_isp.py) passes only the payload to `xfer`. ADL adds `92` once for the 7-bit ISP address `0x49`. EDID uses its own address `0x50`.

| Stage | Payload to the transport | ADL transmit bytes | Expected result |
| --- | --- | --- | --- |
| EDID via `read_edid()` | Separate EDID operation | `A0 00` | 128 bytes, LEN68CE header and valid checksum |
| `enter_isp()` | `4D 53 54 41 52` (ASCII `MSTAR`) | `92 4D 53 54 41 52` | Send only. The selector waits 250 ms. |
| Identify SPI Flash | `10 9F` → `11` → `12` | `92 10 9F` → `92 11` → `92 12` | Read three bytes on `11`. The selector requires `C2 20 17` twice. |
| Read an aligned page | `10 03 aa bb cc` → `11` → `12` | `92 10 03 aa bb cc` → `92 11` → `92 12` | Three address bytes, high first. Read 256 bytes on `11`. |
| `exit_isp()` | `24` | `92 24` | End the session when safe. See [exit conditions](#exit-and-journal). |

**`12` ends one SPI transaction. `24` ends the ISP session.** The Python client sends `12` in the read helper's `finally` block. A successful send of `MSTAR` alone gives no chip identity. The ADL receive option `0x10` and the first payload byte `10` have separate roles. The [separate C++ reader](../tools/ADLMstarFullFirmwareReader.cpp) implements the same framing in `Link` and uses the [backup acceptance criteria](backup.md#save-and-verify-the-dump). The selector checks below belong to the updater.

## What V12 verifies

1. **Device.** `verify_device` checks repeated JEDEC, SFDP and register reads. The expected geometry is 8 MiB, three address bytes and 4 KiB erases. A busy chip, unexpected protection state or conflicting replies stop the session.
2. **Source.** `check_sectors` reads each of the [29 selector sectors](../src/v12/flash_select.py) twice, compares each pair and matches the combined fingerprint. `probe_chunk_transport` checks that a 128-byte payload reaches the bridge using a read-array operation at `0x145000`. This probe leaves Flash intact.
3. **Scope.** A quick check can report a match here. `--check-full` also hashes `[0x000000, 0x1D2000)` (1,908,736 bytes), even for an installed target. Compare the [full and prefix hashes](technical.md#image-hashes). Both checks finish before any write authorization.
4. **Confirmation.** An interactive update completes its read-only session first. Only `APPLY` on a proposed change opens a fresh session. It repeats the checks and compares the route, EDID hash, source and target prefix fingerprints and exact sector order with the confirmed plan. A mismatch stops before erase.
5. **Write and verify.** The writer verifies the live prefix and built candidate, then arms the approved plan and tests the write latch. `replace_sector` checks neighbors around the erase, programs aligned 128-byte chunks, checks pages and complete sectors, then the session checks all audit sectors. Bytes after the prefix stay untouched. The [sector order depends on both images](technical.md#deployed-changes-in-spi-flash).

In the guarded write path, `FlashIsp._write_spi` encloses a send-only SPI command between the bridge prefix `10` and the transaction end `12`. `_enable_write` sends `06` and verifies the latch. A program command uses `02`, a three-byte address and one chunk. `_finish_mutation` checks busy, latch and failure status. The launcher handles these steps inside the confirmed session.

The audit count is independent of the number of changed sectors. V12 uses **29** for either menu choice (adding `0x14B000`, `0x14C000`, `0x14D000` over V11's **26**). The [standalone Dual updater](technical.md#writing-and-verifying-flash) used **27**. The [original dimming-only audit](research-record.md#evidence-map) covered **10**. Choosing Dual in V12 still uses the selector's checks.

## Exit and journal

The launcher prints the path of each session's JSONL journal. On Windows it normally lives under `%LOCALAPPDATA%\Lenovo27UD10HDRFix\logs`. A check and its confirmed update have separate files.

| Last observation | How to interpret it |
| --- | --- |
| EDID rejected before entry | Check the [physical route](backup.md#check-the-hdmi-route). No handshake was sent by that session. |
| Unrecognized firmware, differing reads or a plan mismatch | Stop. The guard rejected the operation. A matching model name cannot establish compatibility. |
| `100% read` or `sector_verified` | One read or sector finished. Continue to keep HDMI and power connected through final verification. |
| `isp_reset_withheld` | An erase may have begun and final verification did not complete. The writer deliberately skips `24`. Keep power and HDMI connected, preserve the journals and seek hardware assistance. Avoid manual reset or a blind retry. |
| `isp_exit_failed` or EDID did not return | Record the last verified stage and the exact error. A verified Flash readback and a successful reconnect are separate checks. |

If the page journal fails after erase, the writer attempts to finish and verify that sector, then stops before another erase. A hardware error stops it immediately. A failed journal may lack the final event. Keep the console error as well.

Normally `run_session` disarms the writer and attempts ISP exit. After successful return, the launcher closes the transport and [reopens the same route](../src/mst9u6_hdr_repair.py) to compare all EDID bytes. Look for `UPDATE COMPLETE` after a write. [Risks and recovery limits](technical.md#risks-and-recovery)

## Porting a driver

- Implement [`IspTransport`](../src/mstar_isp.py) with `open()`, `close()`, `xfer(tx, rx_len)` and same-handle `read_edid()`. Return exactly `rx_len` bytes, including `b""` for send-only. [Linux i2c-dev](../src/isp_linux.py) passes the 7-bit address separately to `I2C_RDWR`. Never add an ADL prefix to that payload.
- Register a stable route name, fresh transport factory and host guard in [`isp_route.py`](../src/isp_route.py). Routes default to read-only. The launcher never scans or changes ports after failure. See [platform support](reproduce.md#firmware-and-gpu-compatibility).
- [Patchkit](../tools/aeon-patchkit/isp_transport.py) re-exports these classes. On an open ISP session, `verify_readonly_transport` compares two reads from offset zero (4 KiB by default). It proves repeatability only over that range. `flash_link` borrows an open transport for the existing 27UD-10 writer. The caller owns locking, session lifetime and confirmation. A different Flash layout needs its own validated writer and plans.
- Run the [mock transport and launcher tests](../src/README.md#testing-a-driver-change). Simulations cover framing, reconnects and failure handling. A new physical route still needs independent EDID, device identity and repeated-read evidence.

## Earlier experiments

The [confirmed Flash capture](archive/KNOWN_STATUS.md#confirmed-spi-flash-result) used AMD DDCBlockAccess. Earlier D6 standby attempts, address-only probes and `ADL2_Display_WriteAndReadI2C` tests belong to the [historical log](archive/KNOWN_STATUS.md). Some failed even on the EDID control. Their error codes cannot establish that ISP was absent. The [SERDB and other driver investigations](research-record.md#other-controls-and-transport) did not establish live timer RAM access. Do not infer RAM access from a successful Flash dump.
