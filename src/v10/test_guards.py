"""Offline regression tests for the production menu, ISP model and release audit."""
import contextlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(ROOT / "src"), str(ROOT / "research"),
                str(ROOT / "archive/legacy-patches")]

import launch_select
import mst9u6_flash as flash
import mst9u6_hdr_repair as repair
import verify_dual_audit as audit
from verify_isp import model
from verify_flash_select import source_images


class Guards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.images = source_images()

    def menu(self, links, *options, answer="APPLY"):
        # Real launcher and journal, simulated hardware and post-reset EDID.
        for link in links:
            link.close = lambda: None
        with (tempfile.TemporaryDirectory() as folder,
              patch.dict(os.environ, {"LOCALAPPDATA": folder}),
              patch.object(sys, "platform", "win32"),
              patch.object(flash, "FlashIsp", side_effect=links) as open_isp,
              patch.object(flash, "exclusive_access", contextlib.nullcontext),
              patch.object(flash, "keep_system_awake", contextlib.nullcontext),
              patch.object(repair, "wait_for_edid", return_value={"same_bytes": True}),
              patch("builtins.input", return_value=answer),
              patch("os.fsync"), contextlib.redirect_stdout(io.StringIO()) as output):
            result = launch_select.main(["--target", "v10", *options])
            self.assertEqual(result, 0)
            self.assertEqual(open_isp.call_count, len(links))
            return output.getvalue()

    def test_reject_changed_confirmation(self):
        for change in ("EDID", "source", "already-installed", "write-order", "target"):
            with self.subTest(change=change):
                check = model(self.images["V9"], "V10")
                source = {"source": "FACTORY", "already-installed": "V10"}.get(change, "V9")
                apply = model(self.images[source], "DUAL" if change == "target" else "V10")
                if change == "EDID":
                    apply.edid = lambda: b"another EDID"
                if change == "write-order":
                    from dataclasses import replace
                    plans = tuple(replace(p, write_order=p.write_order[::-1])
                                  for p in apply.update.alternates)
                    apply.update = replace(apply.update, alternates=plans)
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    self.menu([check, apply])
                self.assertEqual(check.writes + apply.writes, [])
                self.assertFalse(apply.armed)

    def test_confirmed_and_cancelled(self):
        check = model(self.images["V9"], "V10")
        self.menu([check], answer="")
        self.assertFalse(check.writes)
        apply = model(self.images["V9"], "V10")
        text = self.menu([check, apply])
        self.assertIn("Source: V9", text)
        self.assertIn("0x010000, 0x09D000, 0x1D0000", text)
        self.assertEqual(apply.data, self.images["V10"])

    def test_full_read_only(self):
        for source in ("V9", "V10"):
            link = model(self.images[source], "V10")
            self.menu([link], "--check-full")
            link.data[0x80000] ^= 1
            self.menu([link], "--check")
            with self.assertRaisesRegex(RuntimeError, "live firmware range"):
                self.menu([link], "--check-full")
            self.assertFalse(link.writes)

    def test_journal_failure(self):
        for failure in ("erase_start", "page_start", "page_verified"):
            link = model(self.images["V9"], "V10")

            def log(event, **details):
                if event == failure:
                    raise OSError("simulated disk full")

            with (self.assertRaises(OSError), contextlib.redirect_stdout(io.StringIO()),
                  contextlib.redirect_stderr(io.StringIO()) as warnings):
                flash.run_session(link, True, log, settle=lambda _: None)
            erases = [a for op, a in link.writes if op == 0x20]
            if failure == "erase_start":
                self.assertEqual(erases, [])
                self.assertEqual(link.resets, 1)
            else:
                self.assertEqual(erases, [0x10000])
                self.assertEqual(link.data[0x10000:0x11000], self.images["V10"][0x10000:0x11000])
                self.assertEqual(link.resets, 0)
                self.assertIn("ISP reset withheld", warnings.getvalue())

    def test_reference_and_device_tail(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.bin"
            for name in ("V9", "V10"):
                image = bytearray(self.images[name])
                path.write_bytes(image)
                self.assertEqual(launch_select.verify_reference("V10", path), 0)
                image[0x700000] ^= 1
                path.write_bytes(image)
                with self.assertRaisesRegex(RuntimeError, "check-backup"):
                    launch_select.verify_reference("V10", path)
                self.assertEqual(launch_select.main(["--target", "v10", "--check-backup", str(path)]), 0)

    def test_release_identity(self):
        factory, v10 = self.images["FACTORY"], self.images["V10"]
        audit.check_identity(factory, v10)
        with self.assertRaisesRegex(ValueError, "Factory SHA"):
            audit.check_identity(v10, v10)
        for offset, reason in ((0x1D1000, "sector set"), (0x4B680, "V10 SHA")):
            change = bytearray(v10)
            change[offset] ^= 1
            with self.assertRaisesRegex(ValueError, reason):
                audit.check_identity(factory, change)

    def test_optimized_python_rejected(self):
        for filename in [audit.__file__, HERE / "verify_v10.py", HERE / "verify_flash_select.py",
                         HERE / "gen_flash_select.py"]:
            result = subprocess.run([sys.executable, "-O", str(filename)], text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("assertions enabled", result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
