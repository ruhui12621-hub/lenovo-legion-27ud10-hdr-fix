"""Read Lenovo Legion Pro 27UD-10 HDR and DDC/CI status on Windows.

Run with no arguments for one reading, or with --minutes 45 --csv hdr.csv
for a timed recording. The script only reads display state.
"""

import argparse
import csv
import ctypes as c
from ctypes import wintypes as w
from datetime import datetime
from pathlib import Path as FilePath
import sys
import time


class Luid(c.Structure):
    _fields_ = [('low', w.DWORD), ('high', w.LONG)]


class Rational(c.Structure):
    _fields_ = [('numerator', w.UINT), ('denominator', w.UINT)]


class Source(c.Structure):
    _fields_ = [('adapter', Luid), ('id', w.UINT), ('mode', w.UINT), ('status', w.UINT)]


class Target(c.Structure):
    _fields_ = [('adapter', Luid), ('id', w.UINT), ('mode', w.UINT), ('technology', w.UINT),
                ('rotation', w.UINT), ('scaling', w.UINT), ('refresh', Rational),
                ('scanline', w.UINT), ('available', w.BOOL), ('status', w.UINT)]


class Path(c.Structure):
    _fields_ = [('source', Source), ('target', Target), ('flags', w.UINT)]


class Mode(c.Structure):
    _fields_ = [('type', w.UINT), ('id', w.UINT), ('adapter', Luid), ('payload', c.c_uint64 * 6)]


class Header(c.Structure):
    _fields_ = [('type', w.UINT), ('size', w.UINT), ('adapter', Luid), ('id', w.UINT)]


class TargetName(c.Structure):
    _fields_ = [('header', Header), ('flags', w.UINT), ('technology', w.UINT),
                ('vendor', w.WORD), ('product', w.WORD), ('instance', w.UINT),
                ('friendly', w.WCHAR * 64), ('device_path', w.WCHAR * 128)]


class SourceName(c.Structure):
    _fields_ = [('header', Header), ('gdi', w.WCHAR * 32)]


class ColorInfo(c.Structure):
    _fields_ = [('header', Header), ('flags', w.UINT), ('encoding', w.UINT),
                ('bits', w.UINT), ('mode', w.UINT)]


class LegacyColorInfo(c.Structure):
    _fields_ = [('header', Header), ('flags', w.UINT), ('encoding', w.UINT), ('bits', w.UINT)]


class MonitorInfo(c.Structure):
    _fields_ = [('size', w.DWORD), ('bounds', w.RECT), ('work', w.RECT), ('flags', w.DWORD),
                ('device', w.WCHAR * 32)]


class PhysicalMonitor(c.Structure):
    _fields_ = [('handle', w.HANDLE), ('description', w.WCHAR * 128)]


user32 = c.WinDLL('user32', use_last_error=True)
dxva2 = c.WinDLL('dxva2', use_last_error=True)
enumerate_monitor_cb = c.WINFUNCTYPE(w.BOOL, w.HMONITOR, w.HDC, c.POINTER(w.RECT), w.LPARAM)
user32.EnumDisplayMonitors.argtypes = [w.HDC, c.POINTER(w.RECT), enumerate_monitor_cb, w.LPARAM]
user32.GetMonitorInfoW.argtypes = [w.HMONITOR, c.POINTER(MonitorInfo)]
dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR.argtypes = [w.HMONITOR, c.POINTER(w.DWORD)]
dxva2.GetPhysicalMonitorsFromHMONITOR.argtypes = [w.HMONITOR, w.DWORD, c.POINTER(PhysicalMonitor)]
dxva2.GetVCPFeatureAndVCPFeatureReply.argtypes = [w.HANDLE, w.BYTE, c.POINTER(w.DWORD), c.POINTER(w.DWORD), c.POINTER(w.DWORD)]
dxva2.DestroyPhysicalMonitors.argtypes = [w.DWORD, c.POINTER(PhysicalMonitor)]

assert c.sizeof(Path) == 72 and c.sizeof(Mode) == 64 and c.sizeof(Header) == 20

VCP_CODES = {'vcp_fa': 0xFA, 'vcp_ef': 0xEF, 'vcp_10': 0x10, 'vcp_60': 0x60}
FIELDS = ('timestamp', 'event', 'monitor', 'output', 'refresh_hz', 'windows_color', 'bpc', *VCP_CODES)


def device_info(record_type, kind, element):
    record = record_type()
    record.header = Header(kind, c.sizeof(record), element.adapter, element.id)
    result = user32.DisplayConfigGetDeviceInfo(c.byref(record))
    return result, record


def paths():
    active = 2
    for _ in range(3):
        path_count, mode_count = w.UINT(), w.UINT()
        status = user32.GetDisplayConfigBufferSizes(active, c.byref(path_count), c.byref(mode_count))
        if status:
            raise c.WinError(status)
        found_paths = (Path * path_count.value)()
        modes = (Mode * mode_count.value)()
        status = user32.QueryDisplayConfig(active, c.byref(path_count), found_paths, c.byref(mode_count), modes, None)
        if status != 122:
            if status:
                raise c.WinError(status)
            return found_paths[:path_count.value]
    raise c.WinError(122)


def read_vcp(device):
    result = dict.fromkeys(VCP_CODES, 'unavailable')

    def set_error(error):
        result.update(dict.fromkeys(VCP_CODES, error))

    @enumerate_monitor_cb
    def visit(hmonitor, _hdc, _rect, _data):
        info = MonitorInfo()
        info.size = c.sizeof(info)
        if not user32.GetMonitorInfoW(hmonitor, c.byref(info)) or info.device != device:
            return True
        count = w.DWORD()
        if not dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR(hmonitor, c.byref(count)):
            set_error(f'handle error {c.get_last_error() & 0xFFFFFFFF:#010x}')
            return True
        if count.value != 1:
            set_error(f'{count.value} monitors on this display path')
            return True
        monitors = (PhysicalMonitor * count.value)()
        if not dxva2.GetPhysicalMonitorsFromHMONITOR(hmonitor, count, monitors):
            set_error(f'physical handle error {c.get_last_error() & 0xFFFFFFFF:#010x}')
            return True
        try:
            for field, code in VCP_CODES.items():
                current, maximum = w.DWORD(), w.DWORD()
                if dxva2.GetVCPFeatureAndVCPFeatureReply(monitors[0].handle, code, None,
                                                       c.byref(current), c.byref(maximum)):
                    result[field] = f'{current.value:#04x}'
                else:
                    result[field] = f'Get error {c.get_last_error() & 0xFFFFFFFF:#010x}'
        finally:
            dxva2.DestroyPhysicalMonitors(count, monitors)
        return True

    user32.EnumDisplayMonitors(None, None, visit, 0)
    return result


def snapshot(event):
    timestamp = datetime.now().astimezone().isoformat(timespec='seconds')
    try:
        active_paths = paths()
    except OSError as error:
        yield {'timestamp': timestamp, 'event': event, 'windows_color': f'Display query error {error.winerror}'}
        return

    found = False
    for path in active_paths:
        status, monitor = device_info(TargetName, 2, path.target)
        if status or 'LEN68CE' not in monitor.device_path.upper():
            continue
        found = True
        refresh = path.target.refresh
        row = {
            'timestamp': timestamp,
            'event': event,
            'monitor': monitor.friendly,
            'output': {5: 'HDMI', 10: 'DisplayPort'}.get(path.target.technology, path.target.technology),
            'refresh_hz': round(refresh.numerator / refresh.denominator, 3) if refresh.denominator else '',
        }
        status, color = device_info(ColorInfo, 15, path.target)
        if not status:
            row['windows_color'] = {0: 'SDR', 1: 'WCG', 2: 'HDR'}.get(color.mode, color.mode)
            row['bpc'] = color.bits
        else:
            status, color = device_info(LegacyColorInfo, 9, path.target)
            if not status:
                row['windows_color'] = 'Advanced color on' if color.flags & 2 else 'Advanced color off'
                row['bpc'] = color.bits
            else:
                row['windows_color'] = f'Color query error {status}'
        status, source = device_info(SourceName, 1, path.source)
        if not status:
            row.update(read_vcp(source.gdi))
        yield row
    if not found:
        yield {'timestamp': timestamp, 'event': event, 'monitor': 'LEN68CE not found on an active display path'}


def record(writer, minutes, interval, event):
    writer.writeheader()
    deadline = time.monotonic() + minutes * 60
    while True:
        for row in snapshot(event):
            writer.writerow(row)
        remaining = deadline - time.monotonic()
        if remaining < interval:
            return
        time.sleep(interval)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--minutes', type=float, default=0, help='monitoring duration, default is one reading')
    parser.add_argument('--interval', type=float, default=5, help='seconds between readings')
    parser.add_argument('--csv', type=FilePath, help='write a new CSV file instead of printing to the console')
    parser.add_argument('--event', default='', help='an optional tag such as bright, dim, or recovered')
    args = parser.parse_args()
    if not (0 <= args.minutes < float('inf') and 0 < args.interval < float('inf')):
        parser.error('minutes must be non-negative and interval must be positive')

    class FlushingCsv:
        def __init__(self, file):
            self.file = file
            self.writer = csv.DictWriter(file, fieldnames=FIELDS)

        def writeheader(self):
            self.writer.writeheader()
            self.file.flush()

        def writerow(self, row):
            self.writer.writerow(row)
            self.file.flush()

    if args.csv:
        with args.csv.open('x', newline='', encoding='utf-8-sig') as file:
            record(FlushingCsv(file), args.minutes, args.interval, args.event)
    else:
        record(FlushingCsv(sys.stdout), args.minutes, args.interval, args.event)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
    except FileExistsError as error:
        sys.exit(f'CSV already exists: {error.filename}')
