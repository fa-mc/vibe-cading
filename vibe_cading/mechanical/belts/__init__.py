# SPDX-License-Identifier: Apache-2.0

"""Generic parametric timing belt and pulley package (lazy-loaded).

Provides kernel-free belt/pulley math (:class:`BeltProfileSpec`,
:class:`DriveLayout`, :func:`solve_two_pulley_drive`), printable symmetric
double-flanged timing pulleys (:class:`TimingPulley`), closed-loop TPU timing
belts (:class:`TimingBelt`, :func:`belt_for_pulleys`), and complete two-pulley
drive assemblies (:class:`TimingBeltDrive`).
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .belt import TimingBelt, belt_for_pulleys
    from .drive import TimingBeltDrive
    from .pulley import TimingPulley
    from .spec import (
        BeltProfileSpec,
        DriveLayout,
        belt_tooth_height_at,
        pulley_groove_depth_at,
        pulley_tooth_profile_2d,
        sample_installed_pitch_path,
        solve_two_pulley_drive,
        specs_are_belt_compatible,
    )

_EXPORTS: dict[str, tuple[str, str]] = {
    "BeltProfileSpec": ("vibe_cading.mechanical.belts.spec", "BeltProfileSpec"),
    "DriveLayout": ("vibe_cading.mechanical.belts.spec", "DriveLayout"),
    "belt_tooth_height_at": ("vibe_cading.mechanical.belts.spec", "belt_tooth_height_at"),
    "pulley_groove_depth_at": ("vibe_cading.mechanical.belts.spec", "pulley_groove_depth_at"),
    "pulley_tooth_profile_2d": ("vibe_cading.mechanical.belts.spec", "pulley_tooth_profile_2d"),
    "solve_two_pulley_drive": ("vibe_cading.mechanical.belts.spec", "solve_two_pulley_drive"),
    "sample_installed_pitch_path": (
        "vibe_cading.mechanical.belts.spec",
        "sample_installed_pitch_path",
    ),
    "specs_are_belt_compatible": (
        "vibe_cading.mechanical.belts.spec",
        "specs_are_belt_compatible",
    ),
    "TimingPulley": ("vibe_cading.mechanical.belts.pulley", "TimingPulley"),
    "TimingBelt": ("vibe_cading.mechanical.belts.belt", "TimingBelt"),
    "belt_for_pulleys": ("vibe_cading.mechanical.belts.belt", "belt_for_pulleys"),
    "TimingBeltDrive": ("vibe_cading.mechanical.belts.drive", "TimingBeltDrive"),
}

__all__ = [
    "BeltProfileSpec",
    "DriveLayout",
    "belt_tooth_height_at",
    "pulley_groove_depth_at",
    "pulley_tooth_profile_2d",
    "solve_two_pulley_drive",
    "sample_installed_pitch_path",
    "specs_are_belt_compatible",
    "TimingPulley",
    "TimingBelt",
    "belt_for_pulleys",
    "TimingBeltDrive",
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
