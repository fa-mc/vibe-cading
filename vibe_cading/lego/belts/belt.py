# SPDX-License-Identifier: Apache-2.0

"""Lego Technic stud-grid timing belt helpers wrapping :mod:`vibe_cading.mechanical.belts`."""

from __future__ import annotations

from vibe_cading.lego.constants import STUD_PITCH
from vibe_cading.mechanical.belts.belt import TimingBelt, _PulleyLike
from vibe_cading.mechanical.belts.spec import (
    BeltProfileSpec,
    DriveLayout,
    solve_two_pulley_drive,
)
from vibe_cading.protocols import AssemblyPiece


def solve_technic_belt_drive(
    teeth_a: int,
    teeth_b: int,
    stud_distance: float,
    spec: BeltProfileSpec | None = None,
    pretension: float = 0.01,
) -> DriveLayout:
    """Solve a two-pulley Lego Technic belt drive spaced by ``stud_distance`` studs."""
    if stud_distance <= 0.0:
        raise ValueError(f"stud_distance must be > 0, got {stud_distance}")
    return solve_two_pulley_drive(
        teeth_a=teeth_a,
        teeth_b=teeth_b,
        center_distance_mm=float(stud_distance) * STUD_PITCH,
        spec=spec,
        pretension=pretension,
    )


_API_RELATIONS = {
    "TechnicTimingBelt": {
        "related_classes": ["TimingBelt"],
        "mating_plane": (
            "Z=0 flat print-bed side face, extruded to Z=belt_width "
            "(stud-grid drive belt)"
        ),
    },
}


class TechnicTimingBelt(TimingBelt):
    """Printable closed-loop TPU timing belt with Lego Technic stud-grid factories.

    Thin wrapper around :class:`~vibe_cading.mechanical.belts.TimingBelt`
    where center distances are specified in Lego Technic studs
    (``1 stud = 8.0 mm``).
    """

    @classmethod
    def for_drive(
        cls,
        teeth_a: int = 16,
        teeth_b: int = 24,
        stud_distance: float = 6.0,
        pitch: float = 4.0,
        total_width: float = 7.60,
        belt_backing_thickness: float = 1.35,
        pretension: float = 0.01,
        spec: BeltProfileSpec | None = None,
    ) -> TechnicTimingBelt:
        """Factory: build the exact closed-loop belt for a two-pulley Technic drive."""
        if stud_distance <= 0.0:
            raise ValueError(f"stud_distance must be > 0, got {stud_distance}")
        return super().for_drive(
            teeth_a=teeth_a,
            teeth_b=teeth_b,
            center_distance_mm=float(stud_distance) * STUD_PITCH,
            pitch=pitch,
            total_width=total_width,
            belt_backing_thickness=belt_backing_thickness,
            pretension=pretension,
            spec=spec,
        )

    @classmethod
    def for_pulleys(
        cls,
        pulley_a: _PulleyLike,
        pulley_b: _PulleyLike,
        stud_distance: float,
        pretension: float = 0.01,
    ) -> TechnicTimingBelt:
        """Factory: generate the matching belt for two pulleys spaced by ``stud_distance`` studs."""
        if stud_distance <= 0.0:
            raise ValueError(f"stud_distance must be > 0, got {stud_distance}")
        return super().for_pulleys(
            pulley_a=pulley_a,
            pulley_b=pulley_b,
            center_distance_mm=float(stud_distance) * STUD_PITCH,
            pretension=pretension,
        )

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show a printable 44T Technic belt (16T:24T @ 6 studs)."""
        belt = cls.for_drive(teeth_a=16, teeth_b=24, stud_distance=6.0)
        return [(belt.solid, f"TechnicBelt_{belt.teeth}T_TPU95A", "dimgray")]


def technic_belt_for_pulleys(
    pulley_a: _PulleyLike,
    pulley_b: _PulleyLike,
    stud_distance: float,
    pretension: float = 0.01,
) -> TechnicTimingBelt:
    """Generate the matching printable :class:`TechnicTimingBelt` for two pulleys (studs).

    Parameters
    ----------
    pulley_a, pulley_b:
        Any two pulley objects exposing ``.teeth`` and ``.spec`` (e.g.
        :class:`TechnicTimingPulley`, ``DiffPulleyInnerHalf``, or generic
        :class:`~vibe_cading.mechanical.belts.TimingPulley`).
    stud_distance:
        Center-to-center distance in Lego Technic studs (``1 stud = 8.0 mm``).
    pretension:
        Fractional belt stretch when installed (default ``0.01`` = 1.0%).
    """
    return TechnicTimingBelt.for_pulleys(
        pulley_a=pulley_a,
        pulley_b=pulley_b,
        stud_distance=stud_distance,
        pretension=pretension,
    )
