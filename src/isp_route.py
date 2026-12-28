"""Resolve one explicit display route for a complete check or update."""

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from functools import partial
import sys

import isp_host
from mstar_isp import IspTransport


@dataclass(frozen=True)
class DisplayRoute:
    name: str
    factory: Callable[[], IspTransport]
    protect: Callable[[], AbstractContextManager]
    writable: bool = False

    def require_operation(self, operation):
        if operation == "apply" and not self.writable:
            raise RuntimeError(f"{self.name} is read-only. Use --check or --check-full.")


def add_arguments(parser):
    parser.add_argument("--backend", choices=("adl", "linux-i2c"), default="adl",
                        help="Live display access. Default: AMD ADL. Linux I2C is read-only.")
    parser.add_argument("--bus", type=int, help="Explicit /dev/i2c-N number for linux-i2c only.")


def select(args) -> DisplayRoute:
    # No scanning or fallback. Reopening must target the route the user selected.
    if args.backend == "adl":
        if args.bus is not None:
            raise RuntimeError("--bus requires --backend linux-i2c.")
        if sys.platform != "win32":
            raise RuntimeError("AMD ADL requires Windows. For Linux checks select linux-i2c and --bus.")
        from isp_adl import AdlIspTransport
        return DisplayRoute("AMD ADL adapter 0 / display 4", AdlIspTransport,
                            isp_host.windows_session, writable=True)
    if args.backend == "linux-i2c":
        if sys.platform != "linux" or args.bus is None or args.bus < 0:
            raise RuntimeError("linux-i2c requires Linux and an explicit non-negative --bus N.")
        from isp_linux import LinuxI2cIspTransport
        return DisplayRoute(f"Linux /dev/i2c-{args.bus}", partial(LinuxI2cIspTransport, args.bus),
                            isp_host.linux_session)
    raise RuntimeError(f"Unknown display backend: {args.backend}")
