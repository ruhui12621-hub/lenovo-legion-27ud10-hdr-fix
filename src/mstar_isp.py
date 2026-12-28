"""MStar ISP framing over an already-open, address-free I2C transport."""

from abc import ABC, abstractmethod
import hashlib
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
        The adapter handles any required address prefix. Return exactly
        rx_len bytes, including empty bytes for a send-only exchange.
        """

    def read_edid(self) -> bytes:
        """Read the 128-byte base block on the same route. Required for live sessions."""
        raise RuntimeError("This transport cannot verify the display on its ISP route.")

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

    def _exchange(self, tx: bytes, rx_len: int = 0) -> bytes:
        reply = self.t.xfer(tx, rx_len)
        if not isinstance(reply, bytes) or len(reply) != rx_len:
            raise IOError(f"Expected exactly {rx_len} bytes from the ISP transport")
        return reply

    def enter_isp(self) -> None:
        self._exchange(MSTAR_ISP_MAGIC)

    def exit_isp(self) -> None:
        self._exchange(b"\x24")

    def _read_spi(self, command: bytes, size: int) -> bytes:
        try:
            self._exchange(b"\x10" + command)
            return self._exchange(b"\x11", size)
        finally:
            self._exchange(b"\x12")

    def spi_read_jedec_id(self) -> bytes:
        return self._read_spi(b"\x9f", 3)

    def spi_read_status(self) -> int:
        return self._read_spi(b"\x05", 1)[0]

    def spi_read_page(self, address: int, size: int = 256) -> bytes:
        return self._read_spi(b"\x03" + address.to_bytes(3, "big"), size)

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
