"""Exercise the live launchers with in-memory devices. No monitor or GPU required."""

from contextlib import contextmanager, nullcontext, redirect_stdout
import ctypes as ct
import hashlib
import io
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / d) for d in ("src", "src/v10", "archive/legacy-patches")]

import isp_adl
import isp_host
import isp_linux
import isp_route
import launch_mst9u6_dimming_auto as dual
import launch_select as selector
import mst9u6_flash as flash
import mst9u6_hdr_repair as repair
from mstar_isp import IspTransport
from mst9u6_test_flash import SimulatedIsp


class FakeAdl:
    """Record native DDC calls, including the ADL-only address prefix."""

    def __init__(self, chip):
        self.chip = chip
        self.trace = hashlib.sha256()
        self.count = self.opens = self.closes = 0
        self.ADL2_Main_Control_Create = Mock(side_effect=self.create)
        self.ADL2_Main_Control_Destroy = Mock(side_effect=self.destroy)
        self.ADL2_Display_DDCBlockAccess_Get = self.transfer

    def create(self, allocator, flag, ctx):
        assert flag == 1 and self.opens == self.closes
        self.opens += 1
        ctx._obj.value = self.opens
        return 0

    def destroy(self, ctx):
        assert ctx.value == self.opens and self.closes == self.opens - 1
        self.closes += 1
        return 0

    @property
    def transfer(self):
        def ddc(ctx, adapter, display, flags, reserved, length, tx, rx_len, rx):
            size = rx_len._obj.value
            assert ctx.value == self.opens and self.opens == self.closes + 1
            assert (adapter, display, flags, reserved) == (0, 4, 0x10 if size else 0, 0)
            sent = bytes(tx)
            assert len(sent) == length
            self.trace.update(struct.pack(">III", ctx.value, length, size) + sent)
            self.count += 1
            if sent == b"\xa0\x00":
                assert size == 128
                data = self.chip.edid()
            else:
                data = self.chip._xfer(sent, size)
            if size:
                assert len(data) == size
                rx[:] = data
            return 0
        return ddc

    @contextmanager
    def installed(self):
        with (patch.object(ct, "WinDLL", create=True, return_value=self),
              patch.object(ct, "CDLL", return_value=Mock()),
              patch.object(ct, "WINFUNCTYPE", create=True, return_value=lambda alloc: alloc),
              patch.object(sys, "platform", "win32")):
            yield


class Routes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stock = (ROOT / "research/reference/original-8m.bin").read_bytes()

    def setUp(self):
        self.chip = SimulatedIsp(self.stock)
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"LOCALAPPDATA": str(self.folder)}))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch("os.fsync"))
        self.enterContext(patch("time.sleep"))
        self.enterContext(patch("builtins.input", return_value="APPLY"))
        self.enterContext(patch.object(ct, "WinDLL", create=True,
                                       side_effect=AssertionError("Unexpected Windows DLL")))

    def test_default_amd_full_update(self):
        api = FakeAdl(self.chip)
        with (api.installed(), patch.object(isp_host, "exclusive_access", side_effect=nullcontext) as lock,
              patch.object(isp_host, "keep_system_awake", side_effect=nullcontext) as awake):
            self.assertEqual(dual.main([]), 0)
        self.assertEqual((api.opens, api.closes), (4, 4))
        self.assertEqual((lock.call_count, awake.call_count), (2, 2))
        self.assertEqual(repair.sha(self.chip.data), dual.DUAL_UPDATE.target_sha)
        self.assertEqual(self.chip.resets, 2)
        # Captured from the same factory -> Dual simulation on 2b3cbd3.
        self.assertEqual((api.count, api.trace.hexdigest()), (
            31436, "fa80ea1ac8c50d8725e68d95c90eee6af2727557664cc8fcdd9364594abf3ff5"))

    @unittest.skipUnless((ROOT / "src/v10/firmware-v10.bin").exists(), "requires generated images")
    def test_amd_selector_traces(self):
        for target, count, digest in (
            ("v10", 34229, "2d2699a8d3f316a94b0c70f30c31d3fb6df14c89b014c1bad0f9ef4225b6c4c0"),
            ("dual", 31196, "226ae1e0878a9192496620abce5b326ce9e860bc573d308d69b70bcffc6e4e29")
        ):
            chip = SimulatedIsp(self.stock)
            api = FakeAdl(chip)
            with api.installed(), patch.object(isp_host, "windows_session", nullcontext):
                self.assertEqual(selector.main(["--target", target, "--backend", "adl"]), 0)
            self.assertEqual((api.opens, api.closes), (4, 4))
            self.assertEqual((api.count, api.trace.hexdigest()), (count, digest))
            self.assertEqual(repair.sha(chip.data), selector.plan.TARGETS[target.upper()]["sha"])

    def test_windows_lock_and_power_fail_closed(self):
        kernel = Mock()
        kernel.CreateMutexW.return_value = 17
        kernel.SetThreadExecutionState.return_value = 0
        with (patch.object(ct, "WinDLL", create=True, return_value=kernel),
              patch.object(ct, "get_last_error", create=True, side_effect=[183, 0, 0])):
            with self.assertRaisesRegex(RuntimeError, "Another copy"), isp_host.windows_session():
                self.fail("Duplicate session")
            kernel.SetThreadExecutionState.assert_not_called()
            with self.assertRaisesRegex(RuntimeError, "idle sleep"), isp_host.windows_session():
                self.fail("Power guard failed")
            kernel.SetThreadExecutionState.return_value = 0x80000001
            with self.assertRaisesRegex(RuntimeError, "interrupted"), isp_host.windows_session():
                raise RuntimeError("interrupted")
        self.assertEqual(kernel.CloseHandle.call_count, 3)
        self.assertEqual(kernel.CreateMutexW.call_args.args[2], r"Local\Codex_MST9U6_Legion_27UD10_HDMI_ISP")
        self.assertEqual([call.args[0] for call in kernel.SetThreadExecutionState.call_args_list],
                         [0x80000003, 0x80000003, 0x80000001])

    def test_amd_link_loss_withholds_reset_and_reopen(self):
        self.chip.fault = "link_lost_mid_write"
        api = FakeAdl(self.chip)
        with (api.installed(), patch.object(isp_host, "windows_session", nullcontext),
              patch.object(sys, "stderr", io.StringIO()) as warning,
              self.assertRaisesRegex(RuntimeError, "Simulated link loss")):
            dual.main([])
        self.assertIn("ISP reset withheld", warning.getvalue())
        self.assertEqual((api.opens, api.closes), (3, 3))
        self.assertTrue(self.chip.isp)
        self.assertEqual(self.chip.resets, 1)

    def test_amd_error_and_short_read(self):
        for rc, size in ((-1, 128), (0, 127)):
            api = FakeAdl(self.chip)
            def fail(*args):
                args[-2]._obj.value = size
                return rc
            api.ADL2_Display_DDCBlockAccess_Get = fail
            with api.installed(), isp_adl.AdlIspTransport() as bus:
                with self.assertRaisesRegex(RuntimeError, "ADL transaction failed"):
                    bus.read_edid()
            self.assertEqual(api.closes, 1)

    def memory_route(self, edids, *, short=False):
        chip = self.chip
        self.lifecycle = []
        calls = self.lifecycle

        class Bus(IspTransport):
            def open(self):
                calls.append("open")

            def close(self):
                calls.append("close")

            def read_edid(self):
                return next(edids)

            def xfer(self, tx, rx_len=0):
                data = chip.xfer(tx, rx_len)
                return data[:-1] if short and rx_len else data

        return isp_route.DisplayRoute("memory-7", Bus, nullcontext, writable=True)

    def test_other_backend_through_menu_and_reconnect(self):
        edid = self.chip.edid()
        route = self.memory_route(iter([edid, b"", edid, edid, edid]))
        with patch.object(isp_route, "select", return_value=route) as select:
            self.assertEqual(dual.main([]), 0)
            select.assert_called_once()
        self.assertEqual(self.lifecycle, ["open", "close"] * 5)
        self.assertEqual(repair.sha(self.chip.data), dual.DUAL_UPDATE.target_sha)
        journals = list(self.folder.rglob("*.jsonl"))
        self.assertEqual(len(journals), 2)
        for path in journals:
            records = [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual(records[0]["route"], route.name)
            self.assertEqual(records[-1]["event"], "complete")
            self.assertTrue(records[-2]["same_bytes"])

    def test_edid_required_before_isp(self):
        valid = self.chip.edid()
        for i, bad in enumerate((valid[:-1], bytes(128), valid[:-1] + bytes([valid[-1] ^ 1]))):
            route = self.memory_route(iter([bad]))
            with self.assertRaisesRegex(RuntimeError, "LEN68CE"):
                flash.main(["check", "--journal", str(self.folder / f"bad-edid-{i}")],
                           route=route)
            self.assertEqual(self.lifecycle, ["open", "close"])
        self.assertEqual(self.chip.resets, 0)
        self.assertFalse(self.chip.writes)

    def test_changed_edid_on_reopen_stops_confirmation(self):
        edid = self.chip.edid()
        other = edid[:12] + b"\x01\xff" + edid[14:]
        route = self.memory_route(iter([edid, other]))
        with (patch.object(isp_route, "select", return_value=route),
              self.assertRaisesRegex(RuntimeError, "same EDID did not return")):
            selector.main(["--target", "v10"])
        self.assertEqual(self.lifecycle, ["open", "close"] * 2)
        self.assertFalse(self.chip.writes)

    def test_route_change_rejected_before_isp(self):
        edid = self.chip.edid()
        route = self.memory_route(iter([edid]))
        confirmed = flash.ConfirmedPlan(repair.sha(edid), "", "", (), "memory-8")
        with self.assertRaisesRegex(RuntimeError, "route changed"):
            flash.main(["apply", "--journal", str(self.folder / "log")], route=route, confirmed=confirmed)
        self.assertEqual(self.chip.resets, 0)
        self.assertFalse(self.chip.writes)

    def test_short_response_closes_transaction(self):
        route = self.memory_route(iter([self.chip.edid()]), short=True)
        with (patch.object(isp_route, "select", return_value=route),
              self.assertRaisesRegex(OSError, "exactly 3 bytes")):
            dual.main(["--check"])
        self.assertEqual(self.lifecycle, ["open", "close"])
        self.assertIsNone(self.chip.pending)
        self.assertFalse(self.chip.isp or self.chip.writes)

    def test_preflight_uses_selected_route(self):
        edid = self.chip.edid()
        route = self.memory_route(iter([edid, edid]))
        with patch.object(sys, "stderr", io.StringIO()):
            records, status = repair.preflight(self.stock, route)
        self.assertEqual(len(records), len(repair.VERIFY_SECTORS))
        self.assertTrue(status["same_bytes"] and all(row["identical"] for row in records))
        self.assertEqual(self.lifecycle, ["open", "close"] * 2)
        self.assertFalse(self.chip.writes)

    def test_linux_selector_same_bus_and_no_fallback(self):
        def ioctl(fd, opcode, data):
            self.assertEqual(fd, 71)
            self.assertEqual(opcode, 0x0707)
            w = data.msgs[0]
            self.assertEqual(w.flags, 0)
            tx = bytes(w.buf[:w.len])
            size = 0
            if data.nmsgs == 2:
                r = data.msgs[1]
                self.assertEqual((r.addr, r.flags), (w.addr, 1))
                size = r.len
            if w.addr == 0x50:
                self.assertEqual((tx, size), (b"\0", 128))
                reply = self.chip.edid()
            else:
                self.assertEqual(w.addr, 0x49)
                reply = self.chip.xfer(tx, size)
            if size:
                ct.memmove(r.buf, reply, size)
            return data.nmsgs

        fake_os = SimpleNamespace(open=Mock(return_value=71), close=Mock(), O_RDWR=2)
        args = ["--backend", "linux-i2c", "--bus", "7"]
        with (patch.object(sys, "platform", "linux"), patch.object(isp_linux, "os", fake_os),
              patch.object(isp_host, "linux_session", nullcontext),
              patch.dict(sys.modules, {"fcntl": SimpleNamespace(ioctl=ioctl)})):
            with self.assertRaisesRegex(RuntimeError, "read-only"):
                dual.main(args)
            with self.assertRaisesRegex(RuntimeError, "read-only"):
                flash.main(["apply", *args])
            with self.assertRaisesRegex(RuntimeError, "explicit"):
                dual.main(["--backend", "linux-i2c", "--check"])
            with self.assertRaisesRegex(RuntimeError, "Windows"):
                dual.main(["--check"])
            fake_os.open.assert_not_called()
            self.assertEqual(selector.main(["--target", "v10", "--check", *args]), 0)
        self.assertEqual(fake_os.open.call_count, 2)
        self.assertEqual(fake_os.close.call_count, 2)
        for call in fake_os.open.call_args_list:
            self.assertEqual(call.args, ("/dev/i2c-7", 2))
        self.assertFalse(self.chip.writes)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions for the SPI model.")
    unittest.main(verbosity=2)
