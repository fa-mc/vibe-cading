# SPDX-License-Identifier: Apache-2.0

"""Structural mounting hardware — lazy PEP 562 re-exports.

Deferring sibling module imports keeps package import free of CAD kernels
until a concrete model class is accessed.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .desk_clamp_hook import DeskClampHook
    from .device_stand import DeviceStand
    from .mounting_bracket import MountingBracket
    from .stepper_motor_mount import StepperMotorMount

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "DeskClampHook": (".desk_clamp_hook", "DeskClampHook"),
    "DeviceStand": (".device_stand", "DeviceStand"),
    "MountingBracket": (".mounting_bracket", "MountingBracket"),
    "StepperMotorMount": (".stepper_motor_mount", "StepperMotorMount"),
}

__all__ = [
    "DeskClampHook",
    "DeviceStand",
    "MountingBracket",
    "StepperMotorMount",
]


def __getattr__(name: str):
    if name in _LAZY_EXPORTS:
        module_name, attr_name = _LAZY_EXPORTS[name]
        module = importlib.import_module(module_name, __name__)
        return getattr(module, attr_name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
