"""Linux i2c-dev adapter. Both addresses use the same bus descriptor."""

import ctypes as ct
import os
import sys

from mstar_isp import IspTransport, MSTAR_ISP_ADDR_7BIT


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


class LinuxI2cIspTransport(IspTransport):
    I2C_RDWR = 0x0707
    I2C_M_RD = 0x0001

    def __init__(self, bus_number: int, addr_7bit: int = MSTAR_ISP_ADDR_7BIT):
        if bus_number < 0 or not 0 <= addr_7bit <= 0x7f:
            raise ValueError("Invalid I2C bus or address")
        self.bus_path = f"/dev/i2c-{bus_number}"
        self.addr = addr_7bit
        self.fd: int | None = None

    def open(self) -> None:
        if sys.platform != "linux":
            raise RuntimeError("LinuxI2cIspTransport requires Linux /dev/i2c-N")
        self.fd = os.open(self.bus_path, os.O_RDWR)

    def close(self) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def xfer(self, tx: bytes, rx_len: int = 0) -> bytes:
        return self._transfer(self.addr, tx, rx_len)

    def read_edid(self):
        return self._transfer(0x50, b"\x00", 128)

    def _transfer(self, addr, tx, rx_len):
        import fcntl

        if self.fd is None:
            raise RuntimeError("Transport not opened")

        if not 0 < len(tx) <= 0xffff or not 0 <= rx_len <= 0xffff:
            raise ValueError("I2C message length out of range")
        tx_buf = (ct.c_uint8 * len(tx))(*tx)
        if rx_len > 0:
            rx_buf = (ct.c_uint8 * rx_len)()
            msgs = (I2cMsg * 2)(
                I2cMsg(addr, 0, len(tx), tx_buf),
                I2cMsg(addr, self.I2C_M_RD, rx_len, rx_buf),
            )
            data = I2cRdwrIoctlData(msgs, 2)
            if fcntl.ioctl(self.fd, self.I2C_RDWR, data) != 2:
                raise IOError("Incomplete Linux I2C write/read")
            return bytes(rx_buf)
        else:
            msgs = (I2cMsg * 1)(I2cMsg(addr, 0, len(tx), tx_buf))
            data = I2cRdwrIoctlData(msgs, 1)
            if fcntl.ioctl(self.fd, self.I2C_RDWR, data) != 1:
                raise IOError("Incomplete Linux I2C write")
            return b""
