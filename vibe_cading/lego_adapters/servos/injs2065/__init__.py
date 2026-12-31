# SPDX-License-Identifier: Apache-2.0

"""INJORA INJS2065 LEGO Technic 2-piece interlocking servo mount package."""

from __future__ import annotations

__all__ = [
    "Injs2065ServoMountAssembly",
    "Injs2065ServoMountBase",
    "Injs2065ServoMountClamp",
]


def __getattr__(name: str):
    if name in __all__:
        from . import servo_mount

        return getattr(servo_mount, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
