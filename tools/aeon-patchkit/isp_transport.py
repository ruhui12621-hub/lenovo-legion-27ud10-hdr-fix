"""Patchkit compatibility imports for the ISP stack shared by the updaters."""

from pathlib import Path
import sys

src = str(Path(__file__).resolve().parents[2] / "src")
if src not in sys.path:
    sys.path.insert(0, src)

from mstar_isp import (IspTransport, MstarIspClient, verify_readonly_transport,
                       MSTAR_ISP_ADDR_7BIT, MSTAR_ISP_WRITE_BYTE, MSTAR_ISP_MAGIC)
from isp_adl import AdlIspTransport
from isp_linux import LinuxI2cIspTransport


def flash_link(transport: IspTransport, read_edid, update):
    """Borrow an open bus and a same-route EDID callback for the 27UD-10 writer."""
    from mst9u6_flash import FlashIsp
    return FlashIsp(transport, update, read_edid=read_edid)
