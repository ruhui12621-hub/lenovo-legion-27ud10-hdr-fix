# MStar HDMI Firmware Reading: Known Facts and Failed Approaches

> **Historical acquisition record.** The status and scope below describe the early read-only investigation. For the final patch, successful write, and remaining unknowns, see the [research handoff](../research-record.md). The [backup guide](../backup.md) describes the reader included in this repository. Historical probe names and commit IDs identify earlier experiments. The original Flash dump is a local input to the current workflow.

> **Read this document before testing or changing the code.** It records verified facts, failed approaches, and next steps to avoid repeating unsuccessful experiments.
>
> **Sole objective: use Windows 11 + HDMI/DDC/I²C to read the monitor's SPI Flash in read-only mode and produce a verifiable \`.bin\` file.**
>
> **Updated status (2026-12-01): the 8 MiB SPI Flash dump has been completed and stored as `MstarFullRead_20261201_100021.bin` (8,388,608 bytes). The user reports two full reads matched; SHA-256 prefix/suffix: `AA4284D0…FAFC`.** This verifies the SPI Flash path, not SERDB runtime RAM. No XDATA/IRAM/SFR bytes have yet been read.

Last updated: 2026-12-01

## 1. Target device and environment

- Monitor: Lenovo Legion Pro 27UD-10 QD-OLED
- PnP/EDID product identifier: \`MONITOR\\LEN68CE\` / \`0x68CE\`
- GPU: AMD Radeon RX 9060 XT
- OS: Windows 11
- Current required route: **Windows + HDMI**. Do not use USB or switch to Linux/WSL unless the user explicitly changes direction.
- Goal: communicate with the MStar ISP and read the SPI Flash, saving the raw firmware as a \`.bin\` file.

## 2. Verified facts

### Windows Dxva2 / Monitor Configuration API

The Windows APIs associated with \`Dxva2.dll\` have been used successfully:

- DDC/CI VCP features can be read (for example D6, 10, and 12).
- The MCCS capabilities string can be read; it identifies the Legion Pro 27UD-10 / MCCS 2.1.
- **Limitation:** this provides monitor-control/capability information. It is not a general-purpose raw I²C interface and cannot, by itself, read the MStar ISP or SPI Flash.

Therefore, \`MstarADLProbe.exe\` (a historical filename) is not a firmware reader.

### AMD ADL — DDCBlockAccess has worked; the hardware I²C API has not

- **Verified HDMI DDCBlockAccess success on 2026-10-31:** AMD RX 9060 XT, ADL \`iAdapterIndex=0\`, HDMI \`iDisplayIndex=4\`.
  - DDC/CI VCP C8: TX \`6E 51 82 01 C8 74\`, RX \`6E 88 02 00 C8 01 00 00 56 05 2E\`; ADL returned 0 and the checksum was valid.
  - DDC/CI VCP C9: TX \`6E 51 82 01 C9 75\`, RX \`6E 88 02 00 C9 01 FF FF 03 00 7F\`; ADL returned 0 and the checksum was valid.
  - EDID combined read: \`iOption=0x10\`, TX \`A0 00\`, RX length 8; returned \`00 FF FF FF FF FF FF 00\`. This is a successful DDCBlockAccess I²C transaction. It proves that EDID address 0x50 is readable, not that ISP address 0x49 is accessible.
- **Failures recorded in the same session on 2026-10-31:** DDCBlockAccess quick-write attempts to 0x50/0x49 both returned -1; ADL hardware I²C read attempts on Lines 1–7 also all returned -1. No MStar ISP handshake or JEDEC ID was obtained.
- **Follow-up tests on 2026-11-30:** with \`iDisplayIndex=4\`, adapters 0–4 were tested using \`iOption=0x10/0x11\`, sendLen=5, recvLen=64; all returned -1 and the receive buffer did not change. Adapter 0 is the actual RX 9060 XT HDMI display path. Adapter index and display index must not be confused.
- AMD ADL constants also define \`ADL_DDC_OPTION_COMBOWRITEREAD=0x10\` and \`ADL_DDC_OPTION_SENDTOIMMEDIATEDEVICE=0x20\`. Thus \`0x30\` combines these options, and \`0x31\` additionally sets \`SWITCHDDC2\`. There is no evidence that 0x30/0x31 had been tested in the earlier attempts.
- AMD documentation says \`ADL2_Display_DDCBlockAccess_Get\` can send and receive data over I²C. To receive data, the caller must send a command sequence that conforms to the I²C protocol. The function has no separate slave-address parameter; the target address must be included in the transmitted buffer according to the actual DDC/I²C message format. References: [ADL DDCBlockAccess documentation](https://gpuopen-librariesandsdks.github.io/adl/group__I2CDDCEDIDAPI.html) and [ADL constants](https://gpuopen-librariesandsdks.github.io/adl/group__define__misc.html).
- \`rc=-1\` only means that the particular ADL call failed. It does not establish that the monitor NACKed the ISP address.
- **A successful re-test on Windows 11 / RX 9060 XT / HDMI on 2026-12-01:** ADL adapter 0 / display 4. VCP C8 returned API rc=0. EDID TX \`A0 00\` returned the correct header with options \`0x10\`, \`0x30\`, and \`0x31\`. Option \`0x10\` read 128 bytes and passed the EDID checksum. This confirms that the current Windows HDMI ADL DDCBlockAccess path can return real, valid raw EDID data.
- In the same session, the C8 comparison response was \`46 44 29 6D 63 63 73 5F 76 6E 88\`, which did not match the expected VCP C8 response prefix. Do not treat that C8 output as a valid VCP response. The EDID result is independently valid.
- AMD's official ADL documentation specifies the send-only parameter form: send length must be nonzero and TX must be non-NULL; receive length must be zero and RX must be NULL. The API does not expose a separate slave-ACK result. Therefore, rc=0 can only be recorded as “the API accepted the address-phase transaction”; it does not, by itself, prove that the target chip ACKed.
- A new \`ADLISPAddressProbe.cpp\` attempted to send only the I²C address byte \`A0\` (EDID 0x50 control) or \`92\` (MStar ISP 0x49 target), using options \`0x00\` and \`0x20\`; each transaction used sendLen=1, recvLen=0, and receiveBuffer=NULL. The user tested all four transactions and all returned \`rc=-1\`, including the known-working EDID 0x50 control. This transaction construction was rejected by the ADL API and **cannot be used to conclude that 0x49 NACKed or ISP is unavailable**.
- AMD's official ADL documentation does describe the send-only parameter form (nonzero sendLen, non-NULL TX, recvLen=0, RX=NULL), but also requires a valid I²C command sequence for communication. Sending a lone address byte was not a valid EDID command sequence. Reference: [AMD ADL DDCBlockAccess documentation](https://gpuopen-librariesandsdks.github.io/adl/group__I2CDDCEDIDAPI.html).
- A new \`ADLSendOnlyControlProbe.cpp\` sends the valid EDID pointer command \`A0 00\` to the known-working EDID 0x50 path, with option \`0x10\`, sendLen=2, recvLen=0, and RX=NULL. The user's test returned \`rc=0\`, confirming that the current driver accepts this send-only parameter form on the EDID path. This still does not prove an ACK from ISP address 0x49.

**Conclusion:** HDMI EDID reading through DDCBlockAccess and a correctly formatted send-only call have both been restored successfully. The address-only probe has no diagnostic value. A controlled MSTAR handshake test can now be attempted, but API acceptance must be distinguished from actual ISP entry.

### Windows display miniport I²C interface — not the preferred route

The \`DXGK_I2C_INTERFACE\` was previously considered. Further review of Microsoft's DDI documentation shows that it is not a general-purpose raw HDMI I²C channel:

- Microsoft's \`DXGKDDI_DPI2CIOTRANSMISSION\` is specifically documented for DisplayPort I²C-over-AUX, not arbitrary-address access over HDMI DDC.
- The documented data buffer is limited to 128 bytes. Windows 10 2004 also imposes MCCS-address restrictions on writes (0x6E). This does not establish that the interface can send arbitrary ISP handshakes to MStar address 0x49 or transfer 256-byte SPI payloads.
- Therefore, developing this kernel driver should not be prioritized for reading this monitor's firmware. Reference: [Microsoft DPI2C transmission documentation](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/dispmprt/nc-dispmprt-dxgkddi_dpi2ciotransmission).

The successful 8 MiB SPI Flash read later confirmed the Windows 11 + HDMI `ADL2_Display_DDCBlockAccess_Get` path. The separate ADLI2C hardware-line API failure does not invalidate that DDCBlockAccess result. Do not mistake successful Dxva2 MCCS VCP operations for raw I²C access. Also, do not attribute firmware-reading records from the USB GCREADER work to HDMI DDC.

### AMD ADLX — not validated by a real read

- AMD ADLX SDK \`IADLXI2C\` has been integrated.
- \`IsSupported\` reported not supported for Lines 1–7 and addresses 0x49 (MStar ISP), 0x37 (DDC/CI), and 0x50 (EDID), with API result 0.
- \`result=0 + not supported\` means the capability-query API call succeeded but that combination was not reported as supported. It is not a bus read and does not mean the device NACKed.
- Real EDID \`RepeatedStartRead\` tests: Lines 1–7 all returned \`result=3 ADLX_FAIL\`; successful reads 0/7, valid EDID blocks 0/7.
- A normal \`Read\` control test was subsequently added. The user's results: all 14 \`Read\` and \`RepeatedStartRead\` attempts across Lines 1–7 returned \`result=3 ADLX_FAIL\`; all 14 buffers remained \`UNCHANGED\` (pre-filled with \`0xCC\`); API success 0/14, valid EDID 0/14.
- This proves that neither ADLX I²C read method returned data in the current environment. \`ADLX_FAIL\` is an API failure; it does not establish a fault in the HDMI DDC line or monitor.
- **Conclusion: stop further ISP/Flash attempts over the current RX 9060 XT / ADLX \`IADLXI2C\` path.** Do not treat changes to the ISP address or SPI opcode as a solution when the baseline EDID read has not passed.

### USB — stopped at the user's request

USB/HID/MStar device information was inspected previously. The user explicitly requested that USB attempts stop. USB is not part of the current route; do not propose another USB firmware-reading approach.

### Linux / WSL — not the current route; no firmware has been read

- Ubuntu was previously used with \`ddcutil\` to read DDC/CI VCP values such as D6. This is still control information, not Flash contents.
- MStar ISP / flashrom implementations were explored under Linux, but encountered permission and command-execution problems.
- No repeatable JEDEC ID, complete image, or hash-verified dump was obtained.
- The project is now back on the Windows 11 + HDMI path. Do not move it back to Linux/WSL without a reason.

## 3. What the current programs and commands actually do

- \`MstarFirmwareReader.exe\`: experimental C++ / AMD ADLX reader.
- \`MstarADLProbe.exe\`: historical name; currently checks DDC/CI VCP and MCCS through Windows Dxva2. It is not an ADL raw-I²C firmware reader.
- \`MstarWindowsProbe.exe\`: Windows PnP/driver diagnostic.

| Command | Actual operation | Does not mean |
|---|---|---|
| \`--probe\` | Queries ADLX I²C Line/address capabilities | No bus transaction; does not read firmware |
| \`--edid-test\` | Performs a read-only I²C read from EDID address 0x50 and validates EDID | Does not enter MStar ISP or read Flash |
| \`--dump ...\` | Experimental ISP/SPI read flow with prerequisite checks and explicit confirmation | Not yet verified on this monitor |

**Note: launching without arguments runs \`--probe\` by default.** A test must be invoked with an explicit argument. Default probe output must not be mistaken for a real read.

## 4. MStar / SPI protocol research status

The current code follows the implementation approach in flashrom's \`mstarddc_spi\` programmer and involves:

- MStar ISP handshake
- SPI JEDEC ID: \`0x9F\`
- SPI READ DATA: \`0x03\`
- Chunked reads (the current code uses chunks of up to 256 bytes)

Reference source: [flashrom mstarddc_spi.c](https://github.com/platinasystems/flashrom/blob/master/mstarddc_spi.c)

These are protocol implementation references awaiting hardware validation, not confirmed working behavior on this monitor. Do not send the ISP handshake until the transport has passed an independent read-only test. Even if the driver API accepts a write request, that alone does not prove that the monitor entered ISP; an interpretable and repeatable device response, such as a plausible JEDEC ID, is required.

## 5. Safety boundaries

- Flash access must be read-only. No writes or erases.
- Do not add WREN, Page Program, Sector Erase, Chip Erase, or status-register write commands.
- Standby/wake may only use the previously verified DDC/CI D6 values: 0x0002 for Standby and 0x0001 for On. A new test must first read and confirm D6=On, then request Standby and read back to confirm Standby. If confirmation fails, do not send the ISP handshake. Do not send MStar RESET.
- Do not skip transport validation and enter ISP directly.
- Logs must distinguish four separate levels: **API call accepted, real bus data returned, data format validated, complete firmware image obtained**. These are not interchangeable.

## 6. Historical next steps (superseded by Section 13)

1. Stop the current ADLX I²C route: all 14 EDID tests using normal \`Read\` and \`RepeatedStartRead\` failed.
2. **The ADL DDCBlockAccess EDID baseline has been restored:** adapter 0, HDMI display 4, option \`0x10\`, TX \`A0 00\`, RX 128 bytes; the EDID header and checksum are valid. The 8-byte EDID header was also valid with options \`0x30\` and \`0x31\`.
3. The user ran \`MstarADLISPAddressProbe.exe\`: all four address-only send-only transactions (0x50/0x49 × option 0x00/0x20) returned rc=-1. Since the 0x50 control also failed, no conclusion about the ISP address can be drawn.
4. The user's \`MstarADLSendOnlyControlProbe.exe\` test returned \`rc=0\`: the current ADL send-only parameter form is accepted on the known EDID path. This still does not mean ISP address 0x49 ACKed.
5. The user explicitly approved one automatic standby + MSTAR handshake test over HDMI. The new \`ADLMstarHandshakeProbe.cpp\` first reads D6 and requires the current state to be On; it then requests D6=Standby and reads it back to confirm Standby. Only after confirmation does it send \`92 4D 53 54 41 52\` once (I²C 7-bit address 0x49 plus ASCII \`MSTAR\`). It then requests D6=On and reads back to verify. The program sends no SPI opcode or JEDEC command, no MStar END/RESET, and does not read, write, or erase Flash. \`rc=0\` only means ADL accepted the call; ISP entry still requires an independent device-response check.
6. The flashrom reference implementation uses 7-bit slave address 0x49 and sends the five ASCII bytes \`MSTAR\`; its DDC programmer documentation also requires standby + inactive VGA. The user has explicitly chosen HDMI, so this test is an experiment under HDMI standby conditions and must not be described as satisfying flashrom's documented hardware connection conditions. If DDC wake cannot be verified after the handshake, recovery may require using the monitor's physical power control. The program does not send MStar RESET automatically.
7. Only after an interpretable, repeatable JEDEC ID is obtained should a small read-only Flash read be attempted. A complete dump must be read again and compared.

## 7. Criteria for a successful firmware read

Success may be declared only when all of the following are met:

- The JEDEC ID is plausible and repeatable.
- The firmware data length matches the expected size.
- All data has been read with no missing chunks or error-filled data.
- At least one repeat read has been compared and the images match.
- The \`.bin\` file, length, SHA-256, and complete log have been saved.

These criteria were subsequently met for the 8 MiB SPI Flash read on 2026-12-01. They remain unmet for runtime RAM/SERDB reads.

## 8. Added in this round: single-step ADL HDMI standby and MSTAR handshake test

- Source: \`src/MstarReader/ADLMstarHandshakeProbe.cpp\`
- Executable: \`MstarADLMstarHandshakeProbe.exe\`
- Fixed target: ADL adapter 0 / HDMI display 4.
- Interactive confirmation: the earlier version required the user to type \`HANDSHAKE\` before running.
- Sequence: read D6 and require current state On (0x0001) → write D6 Standby (0x0002) → read back and confirm Standby → send I²C address byte 0x92 plus ASCII \`MSTAR\` → attempt to write D6 On (0x0001) and read back to verify.
- D6 requests and replies are checked for protocol format and checksum. If Standby cannot be verified, the handshake is not sent.
- **This program only tests the handshake-call stage. It sends no JEDEC ID or SPI opcode, no MStar END/RESET, and performs no Flash read, write, or erase.**
- ADL DDCBlockAccess has no separate slave-ACK return value. Handshake \`rc=0\` means only that the API accepted the request; it does not prove chip ACK or ISP entry.
- If DDC wake is unavailable after ISP takes control, recovery may require physical power control on the monitor. The program does not send MStar RESET.

## 9. 2026-12-01: Corrected the D6 read/standby transaction option

- The user ran the first \`ADLMstarHandshakeProbe.exe\`. The initial D6 Get VCP returned an abnormal 11-byte response: \`46 44 29 6E 88 02 00 D6 01 00 FF\`. Checksum validation failed, and the program correctly aborted without standby or MSTAR handshake.
- Source review found that D6 Get/Set incorrectly used \`iOption=0x10\`. This option is the verified EDID COMBO WRITE/READ path; the same project's historically successful VCP C8 control used \`iOption=0x00\`.
- D6 Get VCP and Set VCP Standby/On were changed to \`iOption=0x00\`, matching the routing used by the historical successful VCP C8/C9 transactions. The 11-byte response length, response-prefix checks, and checksum validation were retained; validation was not weakened.
- If the next test returns a valid D6 frame, the program may proceed to automatic standby, standby verification, one MSTAR handshake, and a wake request. No JEDEC/SPI command or firmware data is involved at this stage.
- This correction still requires an MSVC build and user hardware test. Do not claim that firmware reading is complete.

## 10. 2026-12-01: Switched to automatic read-only raw-response comparison

- The user ran the build with the corrected option. The raw D6 response was \`46 44 6E 88 02 00 D6 01 00 FF 00\`. The program did not perform standby, MSTAR handshake, or SPI operations.
- This response did not match the program's original assumption about the standard 11-byte VCP reply layout. Do not strip bytes based only on the \`46 44\` prefix, and do not guess the checksum or field offsets.
- \`ADLMstarHandshakeProbe.cpp\` was changed into an **automatic read-only comparison diagnostic**: it starts without requiring input and reads the historical VCP C8 control and D6 using the same ADL adapter 0 / display 4 / option 0x00. It prints the 32-byte raw receive buffer and API-reported length for each.
- This version does not send Set VCP, put the monitor into standby, send the MSTAR handshake, send SPI/JEDEC commands, or write/erase Flash. The purpose is to establish the ADL RX-buffer layout and determine whether the C8 and D6 responses share the same framing.
- The next run's output is needed to establish the correct response framing. Do not restore the automatic standby/ISP sequence before that. Build and hardware verification were pending.

## 11. 2026-12-01: Increased the ADL raw receive length

- The user supplied C8 RX: \`46 44 29 6D 6E 88 02 00 C8 01 00\`; D6 RX: \`00 56 05 2E 46 44 6E 88 02 00 D6\`. Both API calls reported returnedRX=11.
- These data show that the 11-byte C8 and D6 results have different layouts. They do not establish the meaning of the prefixes or prove that the D6 response is complete. The D6 data may have been truncated by the 11-byte receive length, but that still needed verification.
- The read-only diagnostic receive request was increased from 11 to 32 bytes. It continues to print the complete buffer and the API-reported actual length for each response. It still performs no VCP writes, standby, ISP handshake, or SPI operations.
- A new build and hardware test were pending.

## 12. 2026-12-01: Identified the D6 reply-frame offset and restored the guarded handshake flow

- The user ran the 32-byte raw-response probe again. The C8 raw buffer began with \`46 44 29 6D 63\`, followed by a complete C8 frame. The D6 raw buffer began with \`6D 73 77 68 71\`, followed by a complete D6 frame.
- In both responses, the valid DDC/CI frame began at RX offset 5, not offset 0. D6 frame: \`6E 88 02 00 D6 01 00 FF 00 01 9D\`; C8 frame: \`6E 88 02 00 C8 01 00 00 56 05 2E\`.
- The D6 frame passes XOR validation (the XOR of its 11 bytes is \`0x50\`; including the host address under the DDC/CI checksum rule yields zero). D6 current is at frame bytes[8..9] and is \`0x0001\` (On); maximum is at bytes[6..7] and is \`0x00FF\`.
- The five preceding bytes are not fixed, and an MCCS capabilities string may follow the frame. The parser must not strip a hard-coded prefix. It must scan the receive buffer for the D6 reply frame and validate the VCP code, reply prefix, and XOR checksum together.
- \`ADLMstarHandshakeProbe.cpp\` has been restored as a guarded handshake program: it requests 32 bytes for D6 RX; scans for exactly one checksum-valid D6 frame; requests Standby only if the initial current value is On; sends \`92 4D 53 54 41 52\` once only after Standby is read back and confirmed; then requests On and reads back to verify.
- D6 Get/Set use ADL option \`0x00\`. MSTAR send-only uses option \`0x10\`, sendLen=6, recvLen=0, and RX=nullptr. Logs distinguish ADL API acceptance from ISP ACK/confirmed entry.
- This version sends no JEDEC/SPI command, MStar END/RESET, and does not read, write, or erase Flash. If DDC wake cannot be verified after the handshake, physical power control on the monitor may be required.
- The updated source was committed: \`96d2a07ab242e732a5a6209835bfd5a30955f3cb\`. MSVC build and hardware verification were still pending.

## 13. 2026-12-01: Standby request accepted by ADL, but D6 state could not be verified

- The user ran MstarADLMstarHandshakeProbe.exe built from commit 96d2a07ab242e732a5a6209835bfd5a30955f3cb.
- Initial D6 read succeeded. The valid frame was found at RX offset 6: 6E 88 02 00 D6 01 00 FF 00 01 9D; maximum=0x00FF, current=0x0001 (On).
- The standby Set VCP request was 6E 51 84 03 D6 00 02 6C, option 0x00. ADL returned rc=0 with returnedRX=0. This means the API accepted the call; it does not confirm that the monitor changed power state.
- The subsequent 32-byte read began with 6E 80 BE 00 D6 01 00 FF 00 01 9D, followed by MCCS-like text. This does not match the validated D6 reply prefix 6E 88 02 00 D6; its 11-byte XOR is 0xE4, not the expected 0x50. Although bytes at the usual field positions resemble current=0x0001, this candidate is not a valid standard D6 frame and must not be decoded as a VCP value.
- The program correctly aborted before sending MSTAR. It then sent a D6=On recovery request (ADL rc=0), but the next read contained no unique checksum-valid D6 frame. A further wake retry was sent; the final physical monitor state was not established by the log.
- No MSTAR handshake was attempted. No JEDEC/SPI command, MStar END/RESET, or Flash read/write/erase was performed.
- Do not repeat the standby/handshake test yet. First ensure the monitor is visibly operating normally. The next test is a new read-only diagnostic that performs eight D6 Get VCP reads, 500 ms apart, and logs all 32 RX bytes each time. It performs no Set VCP, standby/wake, ISP handshake, or SPI/Flash operation.
- New diagnostic source: src/MstarReader/ADLD6ReadOnlyDiagnostic.cpp; expected executable: MstarADLD6ReadOnlyDiagnostic.exe. It separately reports standard checksum-valid D6 frames and the observed alternate header 6E 80 BE 00 D6, but deliberately does not interpret the alternate header as a VCP response.
- The diagnostic's purpose is to determine whether the alternate response is repeatable, transient, or accompanied by changes in the raw buffer. It does not itself determine why the response changed.

## 13. 2026-12-01: Confirmed SPI Flash transport; separate SERDB investigation

### Confirmed SPI Flash result

- Full image: `MstarFullRead_20261201_100021.bin`, the original sample used for this investigation, exact size 8,388,608 bytes.
- User-reported verification: two complete 8 MiB reads matched; SHA-256 prefix/suffix `AA4284D0…FAFC`.
- The successful transport is **ADL `ADL2_Display_DDCBlockAccess_Get`**, adapter 0 / HDMI display 4, not `ADL2_Display_WriteAndReadI2C`.
- The reader's proven transaction pattern:
  - ISP bridge 7-bit address 0x49, write byte 0x92.
  - Write-only operations use DDCBlockAccess option 0x00 and TX beginning with 0x92.
  - Combined write/read operations use option 0x10; e.g. TX `92 11` to receive SPI bytes.
  - SPI bridge commands: `10` write SPI payload, `11` receive, `12` end transaction.
  - Flash commands used were JEDEC ID `9F` and READ DATA `03`; no Flash write/erase command.
- Supporting 4 KiB test log: `MstarFirmwareTest4K_20261201_090717.txt` in the user's Library. It records two stable JEDEC responses `C2 20 17`, 16 successful 256-byte reads, and SHA-256 `5CE63DC571487C53DAFD84DEFE48AFF121AF4FD3FDE7337EE09F6C2416CC59AB`.
- The recent `MStarRuntimeMemoryProbe` did **not** use this proven DDCBlockAccess SERDB path for address 0x59. It tested ADL raw-I²C lines 1–8 using `ADL2_Display_WriteAndReadI2C`; all EDID attempts failed. This result does not invalidate DDCBlockAccess.

### SERDB protocol facts from public reverse-engineering references

- Candidate SERDB 7-bit address: `0x59`; write address byte `0xB2`.
- Interface activation string: ASCII `SERDB` (`53 45 52 44 42`) as one transfer.
- Command `0x10`: bus access, followed by a 2-byte or 4-byte big-endian address, depending on chip generation.
- Public protocol notes distinguish an older 16-bit 8051 XDATA-only variant from a newer 32-bit RIU/channel-switching variant; an intermediate variant may combine 16-bit addressing with channel switching.
- Channel selectors include `0x80`–`0x85`; bus access controls include `0x34` (disable) and `0x35` (enable); MCU controls include `0x36` (resume) and `0x37` (stop). `0x45` is described as an exit command that may be NAKed.
- Public register/memory-dump traces include additional setup commands such as `0x35` and `0x71`; some channel-0 traces also use `0x37`.
- Reference: https://linux-chenxing.org/isp/ (SERDB command overview and observed traces); https://github.com/shinyquagsire23/lg_display_manager/blob/main/mstar_spi_dump.py (example host-side routines).

### Safety gate / current state

- The recent failed ADLI2C EDID probe does not establish whether SERDB 0x59 exists or is reachable. The known-good DDCBlockAccess transport is the correct candidate for a future SERDB test.
- No SERDB synchronization, channel selection, bus enable, MCU stop/resume, or memory-read command has been sent by the current runtime probe.
- The target chip's SERDB generation/address width and safe channel have not yet been established from this monitor's firmware.
- Under the current safety boundary, do not send `0x35`, `0x37`, channel-select commands, or an unverified memory-read sequence. A real XDATA/RIU read cannot be claimed until the required setup sequence is validated and explicitly authorized.
- Next work: statically identify the scaler/SoC family and SERDB variant from the saved firmware, then prepare a narrowly scoped, read-only transaction plan. Do not reuse the failed ADLI2C line scan as the SERDB transport.


## 14. 2026-12-01: ADL hardware-I²C ACTIONIS_PRESENT and ACTIONREAD both fail the EDID control

This section supersedes any earlier suggestion that the ADL hardware-I²C line API was ready for MStar probing.

### ACTIONIS_PRESENT test — failed / inconclusive

- A read-only presence probe used AMD ADL `ADL2_Display_WriteAndReadI2C`, `ACTIONIS_PRESENT=4`, ADL adapter 0, 100 kHz, and tested 7-bit addresses EDID `0x50`, MStar ISP `0x49`, and candidate SERDB `0x59` across lines 1–8.
- On lines 1–7, all three addresses returned `rc=-1`. On line 8 (GPIO), all three returned `rc=-3`.
- Crucially, the known EDID positive-control address `0x50` failed in exactly the same way as both MStar candidates. Therefore this test does **not** show that either MStar address is absent or NACKing. It shows only that this ACTIONIS_PRESENT request/configuration did not produce a usable result in this environment.
- No activation string, register selection, bus enable, MCU control, memory read, or Flash operation was sent.

### ACTIONREAD test — failed EDID positive control

- The follow-up read-only probe used the documented `ADLI2C.iAction=1` (`ACTIONREAD`), OEM line 1, adapter 0, 100 kHz, address `0x50`, offset 0, and requested 16 bytes.
- Environment: Lenovo Legion Pro 27UD-10, Windows 11, AMD RX 9060 XT, HDMI; API revision query returned `rc=0, major=1, minor=1`; `sizeof(ADLI2C)=40`, `pcData` offset 32.
- Independent control: `ADL2_Display_DDCBlockAccess_Get` successfully read the EDID through the established DDCBlockAccess path; the EDID header was valid.
- Hardware-I²C call result: `ADL2_Display_WriteAndReadI2C` ACTIONREAD for EDID `0x50` returned `rc=-1`. The 16-byte buffer remained the program's prefill value `CC` repeated. Those `CC` bytes are **not** device data.
- The program correctly stopped at the failed EDID control. It did **not** attempt addresses `0x49` or `0x59`.
- This is a confirmed failure of this ACTIONREAD test configuration to read even the known-good EDID address. It is **not** evidence of an EDID/DDC hardware fault, MStar NAK, or SERDB unavailability, because the separate DDCBlockAccess EDID control still works.
- Do not repeat line/address matrices with the same unvalidated hardware-I²C call, and do not use its `rc=-1` as a bus-level NAK. The hardware-I²C path must first pass a real EDID read with returned bytes matching `00 FF FF FF FF FF FF 00`.

### Transport distinction and current decision

- **Known-good transport:** `ADL2_Display_DDCBlockAccess_Get`, adapter 0 / HDMI display 4. This is the path that successfully read EDID and the 8 MiB SPI Flash through the MStar ISP bridge at 7-bit address `0x49`.
- **Failed transport:** `ADL2_Display_WriteAndReadI2C` hardware-I²C API. Both ACTIONIS_PRESENT and ACTIONREAD tests failed their EDID positive control. This API is separate from DDCBlockAccess; its failure does not invalidate the known-good DDCBlockAccess path.
- Neither the ACTIONIS_PRESENT nor ACTIONREAD test obtained any data from SERDB `0x59`; in the ACTIONREAD run, the SERDB address was never attempted.
- A different ADL entry point, `ADL2_Display_WriteAndReadSMUI2C`, has been proposed for investigation, but **has not yet been tested**. It must be treated as an unverified hypothesis, not as a known working route. Any future test must remain read-only and first validate a real EDID `0x50` read before attempting MStar addresses.
- Do not claim that SERDB is inaccessible based on these failures. Do not send SERDB activation/setup/memory commands until the transport and target protocol variant are established. No XDATA/IRAM/SFR/RIU runtime RAM has been read.
- Safety status for these probes: no I²C write action, SERDB activation, channel selection, bus enable, MCU stop/resume, single-step, SPI access, or Flash write/erase/program operation was issued.


## 15. 2026-12-02: MST9U6 firmware static analysis

- Report: [MST9U6_firmware_static_analysis_20261202.md](MST9U6_firmware_static_analysis_20261202.md).
- Sample: `MstarFullRead_20261201_100021.bin`, 8 MiB; SHA-256 recorded in the report.
- Confirmed: package/header CRC checks match; a standalone raw DEFLATE stream was extracted and decompressed to `0x1F59B0` bytes; OLED and timer-related strings were located; AEON R2 decoding was tested on a 256-byte sample.
- Not confirmed: complete firmware decompression, full disassembly, pseudo-C output, or a causal link between the timer callback strings and the observed ~30-minute brightness behavior.
- The report is an initial static-analysis record, not proof of the timer's implementation. Next step is to establish code/data ranges and cross-references for the timer and OLED state-machine strings.


## 2026-12-03: Tail partition structure and two MCS-51 candidates

- Rechecked the original sample's tail candidate range [0x1A0C22, 0x1D0C40).
- The first 64 KiB window [0x1A0C22, 0x1B0C22) contains SECU_R2 / interrupt / PIC / timer-callback strings, including `Timer_SECU_R2` and timer callback buffer/period diagnostics.
- The next two 64 KiB windows are [0x1B0C22, 0x1C0C22) and [0x1C0C22, 0x1D0C22). Both contain a matching 8051-like jump/vector sequence beginning near relative offset +0x0E. Bytes at +0x0E..+0x0FF and +0x80..+0x0FFF are identical between the windows; code/data diverge after +0x1000.
- This supports two MCS-51/8051 candidate image slots, but does not establish two physical chips, which image is active, or a causal relationship with HDR dimming.
- Keep the first SECU_R2/timer-callback region analytically separate from the two 8051 candidate slots until code mapping and references are established.
- Full details: MST9U6_firmware_static_analysis_20261202.md.
