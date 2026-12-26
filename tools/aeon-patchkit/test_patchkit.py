"""Offline smoke test for a different layout and a non-ADL transport."""
import struct
import sys
import tempfile
import zlib
from pathlib import Path

from diff_emu import load_runtime_auto
from isp_transport import IspTransport, MstarIspClient, flash_link, verify_readonly_transport
from mstar_patch_engine import apply_patch_spec, inflate_runtime

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "archive/legacy-patches")]
import mst9u6_flash as flash
from mst9u6_test_flash import SimulatedIsp


def test_layout():
    # No 27UD-10 offsets, CRC fields or fingerprints in this synthetic layout.
    code = b"test" * 256
    stream = zlib.compress(code, wbits=-15)
    header = b"\xbe\xad\xde" + struct.pack("<II", 32 + len(stream) + 6, 32)
    image = bytes(64) + header.ljust(32, b"\0") + stream + struct.pack("<IH", len(code), 0)
    spec = dict(main_start=64, runtime_base="0x100000", main_crc_offset=None, package_crc_offset=None,
                patches=[dict(address=0x100010, copy_from=0x100020, length=4)])
    result, layout, sectors = apply_patch_spec(image, spec)
    assert inflate_runtime(result, layout)[16:20] == b"test"
    assert result[96:] == image[96:] and sectors == [0]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "sample.bin"
        path.write_bytes(result)
        assert load_runtime_auto(path, 0x100000, "flash", 64) == inflate_runtime(result, layout)
        assert load_runtime_auto(path, 0x100000, "runtime") == result


class ModelTransport(IspTransport):
    def open(self):
        self.chip = SimulatedIsp((ROOT / "research/reference/original-8m.bin").read_bytes())

    def close(self):
        assert not self.chip.isp

    def xfer(self, tx, rx_len=0):
        # The model emulates an API with address-prefixed frames.
        return self.chip._xfer(b"\x92" + tx, rx_len)


def test_transport():
    with ModelTransport() as bus:
        client = MstarIspClient(bus)
        client.enter_isp()
        try:
            jedec, digest = verify_readonly_transport(client)
            assert jedec == flash.repair.EXPECTED_JEDEC
            assert digest == flash.repair.sha(bus.chip.data[:4096])
        finally:
            client.exit_isp()

        link = flash_link(bus, bus.chip.edid, flash.DIMMING_UPDATE)
        log = lambda *a, **k: None
        _, result = flash.run_session(link, False, log, settle=lambda _: None)
        assert result == "read_only_checks_passed" and not bus.chip.writes
        _, result = flash.run_session(link, True, log, settle=lambda _: None)
        assert result == "repair_written_and_verified"
        assert flash.repair.sha(bus.chip.data) == flash.CANDIDATE_SHA


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run the smoke test with assertions enabled.")
    test_layout()
    test_transport()
    print("PASS synthetic layout and simulated ISP driver")
