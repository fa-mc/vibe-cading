# SPDX-License-Identifier: Apache-2.0

"""Lego Technic timing belt and pulley wrapper package (lazy-loaded).

Thin stud-grid wrapper around :mod:`vibe_cading.mechanical.belts`: uses Lego
Technic stud spacings (``stud_distance * STUD_PITCH``), profile-driven
cross-axle / pin bores, and optional 8 mm grid pin holes.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .belt import (
        TechnicTimingBelt,
        solve_technic_belt_drive,
        technic_belt_for_pulleys,
    )
    from .diff_pulley import TechnicDiffTimingPulley
    from .drive import TechnicBeltDrive
    from .pulley import TechnicTimingPulley

_EXPORTS: dict[str, tuple[str, str]] = {
    "TechnicDiffTimingPulley": (
        "vibe_cading.lego.belts.diff_pulley",
        "TechnicDiffTimingPulley",
    ),
    "TechnicTimingPulley": ("vibe_cading.lego.belts.pulley", "TechnicTimingPulley"),
    "TechnicTimingBelt": ("vibe_cading.lego.belts.belt", "TechnicTimingBelt"),
    "solve_technic_belt_drive": (
        "vibe_cading.lego.belts.belt",
        "solve_technic_belt_drive",
    ),
    "technic_belt_for_pulleys": (
        "vibe_cading.lego.belts.belt",
        "technic_belt_for_pulleys",
    ),
    "TechnicBeltDrive": ("vibe_cading.lego.belts.drive", "TechnicBeltDrive"),
}

__all__ = [
    "TechnicDiffTimingPulley",
    "TechnicTimingPulley",
    "TechnicTimingBelt",
    "solve_technic_belt_drive",
    "technic_belt_for_pulleys",
    "TechnicBeltDrive",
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
