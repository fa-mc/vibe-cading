# SPDX-License-Identifier: Apache-2.0

"""Lego 42124 / 65414-compatible timing pulley wrappers and 4-stud RC drive assembly.

Thin project-specific wrappers over the reusable library primitives:
- :class:`vibe_cading.lego.cutters.Lego65414InterfaceSpec`
- :class:`vibe_cading.lego.cutters.TechnicDiff65414Coupler`
- :class:`vibe_cading.lego.belts.TechnicDiffTimingPulley`
- :class:`vibe_cading.lego.belts.TechnicBeltDrive`
"""

from __future__ import annotations

from vibe_cading.geometry import Solid
from vibe_cading.lego.belts import (
    TechnicBeltDrive,
    TechnicDiffTimingPulley,
    TechnicTimingPulley,
)
from vibe_cading.lego.cutters.technic_diff_65414_coupler import Lego65414InterfaceSpec
from vibe_cading.print_settings import ProfileSpec
from vibe_cading.protocols import AssemblyPiece

__all__ = [
    "DiffPulleyInnerHalf",
    "DiffPulleyOuterHalf",
    "Lego65414InterfaceSpec",
    "assemble_42124",
]


class DiffPulleyInnerHalf:
    """Part A (diff-housing side, ``Z in [0.00, 4.00 mm]``) wrapper for 42124 export."""

    def __init__(
        self,
        teeth: int = 24,
        pitch: float = 4.0,
        belt_backing_thickness: float = 1.35,
        profile: ProfileSpec = None,
    ) -> None:
        self._pulley = TechnicDiffTimingPulley(
            teeth=teeth,
            pitch=pitch,
            belt_backing_thickness=belt_backing_thickness,
            profile=profile,
        )
        self.teeth = self._pulley.teeth
        self.iface = self._pulley.iface
        self.spec = self._pulley.spec
        self.root_radius = self._pulley.root_radius
        self.flange_radius = self._pulley.flange_radius

    @property
    def solid(self) -> Solid:
        """Printable Part A solid (diff-housing side, flat on ``Z = 0``)."""
        return self._pulley.inner_half

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        p = cls(teeth=24, profile=kwargs.get("profile"))
        return [(p.solid, "Diff_24T_PartA_HousingSide", "darkorange")]


class DiffPulleyOuterHalf:
    """Part B (outer hub, ``Z_print in [0.00, 5.00 mm]``) wrapper for 42124 export."""

    def __init__(
        self,
        teeth: int = 24,
        pitch: float = 4.0,
        belt_backing_thickness: float = 1.35,
        profile: ProfileSpec = None,
    ) -> None:
        self._pulley = TechnicDiffTimingPulley(
            teeth=teeth,
            pitch=pitch,
            belt_backing_thickness=belt_backing_thickness,
            profile=profile,
        )
        self.teeth = self._pulley.teeth
        self.iface = self._pulley.iface
        self.spec = self._pulley.spec
        self.root_radius = self._pulley.root_radius
        self.flange_radius = self._pulley.flange_radius

    @property
    def solid(self) -> Solid:
        """Printable Part B solid (outer face flat on ``Z = 0``)."""
        return self._pulley.outer_half

    def assembled_solid(self) -> Solid:
        """Return Part B flipped into assembly coordinates (``Z in [2.80, 7.80 mm]``)."""
        return self._pulley.coupler.assemble_outer_half(self.solid)

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        p = cls(teeth=24, profile=kwargs.get("profile"))
        return [(p.solid, "Diff_24T_PartB_OuterHub_Print", "goldenrod")]


def assemble_42124(
    pinion_teeth: int = 16,
    diff_teeth: int = 24,
    stud_distance: float = 4.0,
    pitch: float = 4.0,
    pretension: float = 0.01,
    profile: ProfileSpec = None,
    pinion_one_piece: bool = False,
    diff_one_piece: bool = False,
) -> list[AssemblyPiece]:
    """Assemble the complete Lego 42124 4-stud RC differential timing belt drive.

    Default ``16T : 24T`` @ 4 studs (32.0 mm, stock 42124 spacing) gives a
    **1.50:1** reduction with robust 2-piece PETG pulleys (full-thickness square
    flange rims) and a wide 5.60 mm TPU 95A timing belt. Pass
    ``pinion_one_piece=True`` and/or ``diff_one_piece=True`` for zero-glue
    one-piece prints.
    """
    pinion = TechnicTimingPulley(
        teeth=int(pinion_teeth),
        bore="axle",
        pitch=pitch,
        total_width=7.60,
        profile=profile,
        one_piece=bool(pinion_one_piece),
    )
    diff = TechnicDiffTimingPulley(
        teeth=int(diff_teeth),
        pitch=pitch,
        profile=profile,
        one_piece=bool(diff_one_piece),
    )
    drive = TechnicBeltDrive.from_pulleys(
        pinion,
        diff,
        stud_distance=float(stud_distance),
        pretension=float(pretension),
    )

    pieces: list[AssemblyPiece] = []
    if pinion.one_piece:
        pieces.append(
            (drive.positioned_pulley_a(), f"Pinion_{pinion.teeth}T_OnePiece_PETG", "steelblue")
        )
    else:
        p_bot, p_top = drive.positioned_pulley_a_halves()
        pieces.append((p_bot, f"Pinion_{pinion.teeth}T_BottomHalf_PETG", "steelblue"))
        pieces.append((p_top, f"Pinion_{pinion.teeth}T_TopHalf_PETG", "cornflowerblue"))

    if diff.one_piece:
        pieces.append(
            (drive.positioned_pulley_b(), f"Diff_{diff.teeth}T_OnePiece_PETG", "darkorange")
        )
    else:
        d_a, d_b = drive.positioned_pulley_b_halves()
        pieces.append((d_a, f"Diff_{diff.teeth}T_PartA_HousingSide_PETG", "darkorange"))
        pieces.append((d_b, f"Diff_{diff.teeth}T_PartB_OuterHub_PETG", "goldenrod"))

    pieces.append(
        (
            drive.installed_belt_solid,
            f"Belt_{drive.layout.belt_teeth}T_5p6mm_TPU95A",
            "dimgray",
        )
    )
    return pieces
