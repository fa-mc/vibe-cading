# SPDX-License-Identifier: Apache-2.0

"""Gears package (lazy-loaded).

Contains parametric gear generators and the composable bore primitives that
gear hubs consume.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .base import ISO_STANDARD_MODULES, Gear
    from .bevel import BevelGear
    from .bore import Bore, DBore, HexBore, KeyedBore, RoundBore
    from .helical import HelicalGear
    from .planetary import PlanetaryGearbox
    from .rack import RackGear
    from .ring import InternalRingGear
    from .spur import SpurGear

_EXPORTS: dict[str, tuple[str, str]] = {
    "Gear": ("vibe_cading.mechanical.gears.base", "Gear"),
    "ISO_STANDARD_MODULES": ("vibe_cading.mechanical.gears.base", "ISO_STANDARD_MODULES"),
    "Bore": ("vibe_cading.mechanical.gears.bore", "Bore"),
    "RoundBore": ("vibe_cading.mechanical.gears.bore", "RoundBore"),
    "HexBore": ("vibe_cading.mechanical.gears.bore", "HexBore"),
    "DBore": ("vibe_cading.mechanical.gears.bore", "DBore"),
    "KeyedBore": ("vibe_cading.mechanical.gears.bore", "KeyedBore"),
    "SpurGear": ("vibe_cading.mechanical.gears.spur", "SpurGear"),
    "HelicalGear": ("vibe_cading.mechanical.gears.helical", "HelicalGear"),
    "RackGear": ("vibe_cading.mechanical.gears.rack", "RackGear"),
    "BevelGear": ("vibe_cading.mechanical.gears.bevel", "BevelGear"),
    "InternalRingGear": ("vibe_cading.mechanical.gears.ring", "InternalRingGear"),
    "PlanetaryGearbox": ("vibe_cading.mechanical.gears.planetary", "PlanetaryGearbox"),
}

__all__ = [
    "Gear",
    "ISO_STANDARD_MODULES",
    "Bore",
    "RoundBore",
    "HexBore",
    "DBore",
    "KeyedBore",
    "SpurGear",
    "HelicalGear",
    "RackGear",
    "BevelGear",
    "InternalRingGear",
    "PlanetaryGearbox",
]


def __getattr__(name: str) -> Any:
    if name in _EXPORTS:
        mod_path, attr = _EXPORTS[name]
        val = getattr(importlib.import_module(mod_path), attr)
        globals()[name] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
