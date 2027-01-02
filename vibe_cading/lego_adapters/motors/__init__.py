# SPDX-License-Identifier: Apache-2.0

"""540/550 RC motor LEGO Control+ XL adapters — lazy PEP 562 re-exports.

Deferring sibling module imports keeps package import free of CAD kernels
until a concrete model class or builder is accessed.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .mod1_hex_gear import Mod1HexGear
    from .motor_540_couplers import Motor540AxleCoupler, Motor540HexCoupler
    from .motor_540_kit import Motor540MountKit, assemble, build_print_plate
    from .motor_540_mount import (
        Motor540FrontNose,
        Motor540MountAssembly,
        Motor540RearPlate,
    )

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "Mod1HexGear": (".mod1_hex_gear", "Mod1HexGear"),
    "Motor540AxleCoupler": (".motor_540_couplers", "Motor540AxleCoupler"),
    "Motor540FrontNose": (".motor_540_mount", "Motor540FrontNose"),
    "Motor540HexCoupler": (".motor_540_couplers", "Motor540HexCoupler"),
    "Motor540MountAssembly": (".motor_540_mount", "Motor540MountAssembly"),
    "Motor540MountKit": (".motor_540_kit", "Motor540MountKit"),
    "Motor540RearPlate": (".motor_540_mount", "Motor540RearPlate"),
    "assemble": (".motor_540_kit", "assemble"),
    "build_print_plate": (".motor_540_kit", "build_print_plate"),
}

__all__ = [
    "Mod1HexGear",
    "Motor540AxleCoupler",
    "Motor540FrontNose",
    "Motor540HexCoupler",
    "Motor540MountAssembly",
    "Motor540MountKit",
    "Motor540RearPlate",
    "assemble",
    "build_print_plate",
]


def __getattr__(name: str):
    if name in _LAZY_EXPORTS:
        module_name, attr_name = _LAZY_EXPORTS[name]
        module = importlib.import_module(module_name, __name__)
        return getattr(module, attr_name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
