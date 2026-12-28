"""Host session protection, independent of the display driver."""

import ctypes as ct
from contextlib import contextmanager


@contextmanager
def exclusive_access():
    kernel = ct.WinDLL('kernel32', use_last_error=True)
    create = kernel.CreateMutexW
    create.argtypes = (ct.c_void_p, ct.c_int, ct.c_wchar_p)
    create.restype = ct.c_void_p
    close = kernel.CloseHandle
    close.argtypes = (ct.c_void_p,)
    close.restype = ct.c_int
    handle = create(None, False, r'Local\Codex_MST9U6_Legion_27UD10_HDMI_ISP')
    last_error = ct.get_last_error()
    if not handle:
        raise RuntimeError(f'Could not create the ISP session lock (Win32 {last_error}).')
    try:
        if last_error == 183:
            raise RuntimeError('Another copy of this program already owns the ISP session.')
        yield
    finally:
        close(handle)


@contextmanager
def keep_system_awake():
    set_state = ct.WinDLL('kernel32').SetThreadExecutionState
    set_state.argtypes = (ct.c_uint32,)
    set_state.restype = ct.c_uint32
    continuous, system, display = 0x80000000, 0x01, 0x02
    previous = set_state(continuous | system | display)
    if not previous:
        raise RuntimeError('Windows could not inhibit idle sleep during the write.')
    try:
        yield
    finally:
        set_state(continuous | previous)


@contextmanager
def windows_session():
    with exclusive_access(), keep_system_awake():
        yield


@contextmanager
def linux_session():
    # A process-scoped abstract socket holds the lock across close/reopen.
    import socket
    with socket.socket(socket.AF_UNIX) as lock:
        lock.bind(b'\0MST9U6_Legion_27UD10_HDMI_ISP')
        yield
