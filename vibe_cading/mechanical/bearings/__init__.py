# SPDX-License-Identifier: Apache-2.0

"""Parametric ball bearings and bearing mounts — lazy PEP 562 re-exports.

Deferring sibling module imports keeps package import free of CAD kernels
until a concrete model class is accessed, while exposing pure-float standard
dimension constants directly with zero kernel overhead.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

# MR85-2RS standard dimensions -- the single source of truth for the whole
# vibe_cading.rc.* hex-hub family (FreespinHexHub, HexHubNut,
# BearingHexHousing), which previously each defined their own copy.
MR85_ID: float = 5.0  # mm -- inner (shaft) diameter
MR85_OD: float = 8.0  # mm -- outer diameter
MR85_W: float = 2.5   # mm -- axial width

if TYPE_CHECKING:
    from .bearing import Bearing
    from .pillow_block import PillowBlockMount

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "Bearing": (".bearing", "Bearing"),
    "PillowBlockMount": (".pillow_block", "PillowBlockMount"),
}

__all__ = [
    "MR85_ID",
    "MR85_OD",
    "MR85_W",
    "Bearing",
    "PillowBlockMount",
]


def __getattr__(name: str):
    if name in _LAZY_EXPORTS:
        module_name, attr_name = _LAZY_EXPORTS[name]
        module = importlib.import_module(module_name, __name__)
        return getattr(module, attr_name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
