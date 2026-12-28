"""AMD ADL adapter for the verified Windows HDMI route (adapter 0, display 4)."""

import ctypes as ct

from mstar_isp import IspTransport, MSTAR_ISP_WRITE_BYTE


class AdlIspTransport(IspTransport):
    def open(self):
        self.dll = ct.WinDLL(r'C:\Windows\System32\atiadlxx.dll')
        self.crt = ct.CDLL('msvcrt')
        self.crt.malloc.argtypes = [ct.c_size_t]
        self.crt.malloc.restype = ct.c_void_p
        allocator_type = ct.WINFUNCTYPE(ct.c_void_p, ct.c_int)
        self.allocator = allocator_type(self.crt.malloc)
        create = self.dll.ADL2_Main_Control_Create
        create.argtypes = [allocator_type, ct.c_int, ct.POINTER(ct.c_void_p)]
        create.restype = ct.c_int
        self.destroy = self.dll.ADL2_Main_Control_Destroy
        self.destroy.argtypes = [ct.c_void_p]
        self.destroy.restype = ct.c_int
        self.transfer = self.dll.ADL2_Display_DDCBlockAccess_Get
        self.transfer.argtypes = [
            ct.c_void_p, ct.c_int, ct.c_int, ct.c_int, ct.c_int, ct.c_int,
            ct.c_void_p, ct.POINTER(ct.c_int), ct.c_void_p,
        ]
        self.transfer.restype = ct.c_int
        self.context = ct.c_void_p()
        result = create(self.allocator, 1, ct.byref(self.context))
        if result != 0 or not self.context:
            raise RuntimeError(f'AMD ADL initialization failed (rc {result}).')

    def _xfer(self, sent, size=0):
        tx = (ct.c_ubyte * len(sent)).from_buffer_copy(sent)
        rx = (ct.c_ubyte * size)() if size else None
        length = ct.c_int(size)
        result = self.transfer(
            self.context, 0, 4, 0x10 if size else 0, 0, len(sent), tx, ct.byref(length), rx,
        )
        if result != 0 or length.value != size:
            raise RuntimeError(f'ADL transaction failed (rc {result}, rx {length.value}/{size}).')
        return bytes(rx) if size else b''

    def xfer(self, tx, rx_len=0):
        return self._xfer(bytes([MSTAR_ISP_WRITE_BYTE]) + tx, rx_len)

    def read_edid(self):
        return self._xfer(b'\xa0\x00', 128)

    def close(self):
        if self.destroy(self.context) != 0:
            raise RuntimeError('Failed to close the ADL context.')
