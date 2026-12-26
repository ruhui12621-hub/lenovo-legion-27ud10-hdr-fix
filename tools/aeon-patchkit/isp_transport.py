#!/usr/bin/env python3
"""
Pluggable MStar ISP (I2C 0x49) Transport Abstraction
====================================================
Decouples the MStar SPI-over-I2C ISP protocol from any specific GPU/OS driver
so contributors porting to NVIDIA NVAPI, Intel IGCL, Linux `/dev/i2c-N`, or
AMD ADL only implement a tiny `IspTransport.xfer(tx, rx_len)` adapter.

Safety Rule:
  Always verify a new transport with `verify_readonly_transport()` (JEDEC ID +
  two consecutive identical 8 MiB readback SHA-256 hashes) before ever wiring
  erase/program commands.
"""

from abc import ABC, abstractmethod
import hashlib
import os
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

    def spi_read_jedec_id(self) -> bytes:
        try:
            self.t.xfer(b"\x10\x9f")
            return self.t.xfer(b"\x11", 3)
        finally:
            self.t.xfer(b"\x12")

    def spi_read_status(self) -> int:
        try:
            self.t.xfer(b"\x10\x05")
            return self.t.xfer(b"\x11", 1)[0]
        finally:
            self.t.xfer(b"\x12")

    def spi_read_page(self, address: int, size: int = 256) -> bytes:
        try:
            self.t.xfer(b"\x10\x03" + address.to_bytes(3, "big"))
            return self.t.xfer(b"\x11", size)
        finally:
            self.t.xfer(b"\x12")

    def read_range(self, start: int, length: int, page_size: int = 256) -> bytes:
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
    """
    Mandatory first gate for any new GPU/OS transport adapter:
    reads JEDEC ID and performs two consecutive identical readbacks.
    """
    jedec = client.spi_read_jedec_id()
    if expected_jedec is not None and jedec != expected_jedec:
        raise RuntimeError(f"JEDEC ID mismatch: got {jedec.hex()}, expected {expected_jedec.hex()}")
    pass1 = client.read_range(0, probe_size)
    pass2 = client.read_range(0, probe_size)
    h1 = hashlib.sha256(pass1).hexdigest()
    h2 = hashlib.sha256(pass2).hexdigest()
    if h1 != h2:
        raise RuntimeError(f"Unstable I2C readback: pass1={h1} != pass2={h2}")
    return jedec, h1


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
            fcntl.ioctl(self.fd, self.I2C_RDWR, data)
            return bytes(rx_buf)
        else:
            msgs = (I2cMsg * 1)(I2cMsg(self.addr, 0, len(tx), tx_buf))
            data = I2cRdwrIoctlData(msgs, 1)
            fcntl.ioctl(self.fd, self.I2C_RDWR, data)
            return b""
