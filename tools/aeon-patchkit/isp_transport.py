#!/usr/bin/env python3
"""
Pluggable MStar ISP (I2C 0x49) Transport Abstraction
====================================================
Decouples the MStar SPI-over-I2C ISP protocol from any specific GPU/OS driver
so contributors porting to NVIDIA NVAPI, Intel IGCL, Linux `/dev/i2c-N`, or
AMD ADL only implement a tiny `IspTransport.xfer(tx, rx_len)` adapter.

The client reads through any transport. The optional repeat-read probe checks
only the requested range. Device-specific flash geometry and update plans live
outside this module.
"""

from abc import ABC, abstractmethod
import hashlib
import os
from pathlib import Path
import sys
from typing import Optional, Tuple

MSTAR_ISP_ADDR_7BIT = 0x49
MSTAR_ISP_WRITE_BYTE = MSTAR_ISP_ADDR_7BIT << 1  # 0x92
MSTAR_ISP_MAGIC = b"MSTAR"


class IspTransport(ABC):
    """Minimal raw I2C transport contract for MStar ISP bridge (7-bit 0x49)."""

    @abstractmethod
    def open(self) -> None:
        """Open the display DDC/I2C handle."""

    @abstractmethod
    def close(self) -> None:
        """Release the display DDC/I2C handle."""

    @abstractmethod
    def xfer(self, tx: bytes, rx_len: int = 0) -> bytes:
        """
        Send `tx` bytes to MStar ISP bridge (7-bit 0x49).
        If `rx_len > 0`, perform a read of `rx_len` bytes and return them.
        Note: `tx` does NOT include the 0x92 address byte; adapters that expect
        an address prefix (like AMD ADL `ADL2_Display_DDCBlockAccess_Get`) should
        prepend `b'\\x92'` inside their `xfer()` implementation.
        """

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False


class MstarIspClient:
    """Driver-agnostic MStar ISP SPI client built on top of `IspTransport`."""

    def __init__(self, transport: IspTransport):
        self.t = transport

    def enter_isp(self) -> None:
        self.t.xfer(MSTAR_ISP_MAGIC)

    def exit_isp(self) -> None:
        self.t.xfer(b"\x24")

    def _read(self, command: bytes, size: int) -> bytes:
        try:
            self.t.xfer(b"\x10" + command)
            reply = self.t.xfer(b"\x11", size)
            if len(reply) != size:
                raise IOError(f"ISP read returned {len(reply)} of {size} bytes")
            return reply
        finally:
            self.t.xfer(b"\x12")

    def spi_read_jedec_id(self) -> bytes:
        return self._read(b"\x9f", 3)

    def spi_read_status(self) -> int:
        return self._read(b"\x05", 1)[0]

    def spi_read_page(self, address: int, size: int = 256) -> bytes:
        return self._read(b"\x03" + address.to_bytes(3, "big"), size)

    def read_range(self, start: int, length: int, page_size: int = 256) -> bytes:
        if page_size <= 0 or start < 0 or length <= 0 or start + length > 1 << 24:
            raise ValueError("Expected a non-empty 24-bit address range and positive page size")
        out = bytearray()
        addr = start
        end = start + length
        while addr < end:
            chunk = min(page_size, end - addr)
            out.extend(self.spi_read_page(addr, chunk))
            addr += chunk
        return bytes(out)


def verify_readonly_transport(
    client: MstarIspClient,
    expected_jedec: Optional[bytes] = None,
    probe_size: int = 0x1000,
) -> Tuple[bytes, str]:
    """Compare two reads of probe_size bytes (4 KiB by default) on an open ISP session."""
    jedec = client.spi_read_jedec_id()
    if expected_jedec is not None and jedec != expected_jedec:
        raise RuntimeError(f"JEDEC ID mismatch: got {jedec.hex()}, expected {expected_jedec.hex()}")
    pass1 = client.read_range(0, probe_size)
    pass2 = client.read_range(0, probe_size)
    h1 = hashlib.sha256(pass1).hexdigest()
    if pass1 != pass2:
        raise RuntimeError("Unstable I2C readback")
    return jedec, h1


def _load_flash():
    src = str(Path(__file__).resolve().parents[2] / "src")
    if src not in sys.path:
        sys.path.insert(0, src)
    import mst9u6_flash
    return mst9u6_flash


def flash_link(transport: IspTransport, read_edid, update):
    """Adapt an open transport and same-route EDID callback to the existing 27UD-10 writer.

    The caller owns the transport lifetime. This does not open ISP or issue commands.
    Use only with the existing writer's geometry and prefix assumptions.
    """
    flash = _load_flash()

    class Link(flash.FlashIsp):
        def __init__(self):
            self.update = update
            self.armed = self.mutation_attempted = False

        def edid(self):
            return read_edid()

        def _xfer(self, sent, size=0):
            if sent[0] != MSTAR_ISP_WRITE_BYTE:
                raise ValueError("Expected MStar bridge address")
            data = transport.xfer(sent[1:], size)
            if len(data) != size:
                raise IOError(f"ISP reply length {len(data)} != {size}")
            return data

        def close(self):
            pass  # The surrounding transport context owns the handle.

    return Link()


class AdlIspTransport(IspTransport):
    """Reuse the existing Windows AMD route."""

    def open(self):
        self.link = _load_flash().repair.AdlReadOnly()

    def close(self):
        self.link.close()

    def xfer(self, tx, rx_len=0):
        return self.link._xfer(bytes([MSTAR_ISP_WRITE_BYTE]) + tx, rx_len)


class LinuxI2cIspTransport(IspTransport):
    """
    Ready-to-use Linux `/dev/i2c-N` transport (works with AMD/Intel/Nouveau DRM
    HDMI DDC buses without proprietary Windows GPU SDKs).
    """

    I2C_RDWR = 0x0707
    I2C_M_RD = 0x0001

    def __init__(self, bus_number: int, addr_7bit: int = MSTAR_ISP_ADDR_7BIT):
        self.bus_path = f"/dev/i2c-{bus_number}"
        self.addr = addr_7bit
        self.fd: Optional[int] = None

    def open(self) -> None:
        if os.name != "posix":
            raise RuntimeError("LinuxI2cIspTransport requires Linux /dev/i2c-N")
        self.fd = os.open(self.bus_path, os.O_RDWR)

    def close(self) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def xfer(self, tx: bytes, rx_len: int = 0) -> bytes:
        import ctypes as ct
        import fcntl

        class I2cMsg(ct.Structure):
            _fields_ = [
                ("addr", ct.c_uint16),
                ("flags", ct.c_uint16),
                ("len", ct.c_uint16),
                ("buf", ct.POINTER(ct.c_uint8)),
            ]

        class I2cRdwrIoctlData(ct.Structure):
            _fields_ = [
                ("msgs", ct.POINTER(I2cMsg)),
                ("nmsgs", ct.c_uint32),
            ]

        if self.fd is None:
            raise RuntimeError("Transport not opened")

        tx_buf = (ct.c_uint8 * len(tx))(*tx)
        if rx_len > 0:
            rx_buf = (ct.c_uint8 * rx_len)()
            msgs = (I2cMsg * 2)(
                I2cMsg(self.addr, 0, len(tx), tx_buf),
                I2cMsg(self.addr, self.I2C_M_RD, rx_len, rx_buf),
            )
            data = I2cRdwrIoctlData(msgs, 2)
            if fcntl.ioctl(self.fd, self.I2C_RDWR, data) != 2:
                raise IOError("Incomplete Linux I2C write/read")
            return bytes(rx_buf)
        else:
            msgs = (I2cMsg * 1)(I2cMsg(self.addr, 0, len(tx), tx_buf))
            data = I2cRdwrIoctlData(msgs, 1)
            if fcntl.ioctl(self.fd, self.I2C_RDWR, data) != 1:
                raise IOError("Incomplete Linux I2C write")
            return b""
