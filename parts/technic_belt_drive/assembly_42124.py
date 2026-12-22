# SPDX-License-Identifier: Apache-2.0

"""Assembly entry point for the Lego 42124 4-stud RC differential belt drive."""

from __future__ import annotations

from vibe_cading.print_settings import ProfileSpec
from vibe_cading.protocols import AssemblyPiece

from .diff_pulley_42124 import assemble_42124


def assemble(
    pinion_teeth: int = 16,
    diff_teeth: int = 24,
    stud_distance: float = 4.0,
    pitch: float = 4.0,
    pretension: float = 0.01,
    profile: ProfileSpec = None,
    pinion_one_piece: bool = False,
    diff_one_piece: bool = False,
) -> list[AssemblyPiece]:
    """Build the assembled Lego 42124 4-stud RC differential belt drive."""
    return assemble_42124(
        pinion_teeth=pinion_teeth,
        diff_teeth=diff_teeth,
        stud_distance=stud_distance,
        pitch=pitch,
        pretension=pretension,
        profile=profile,
        pinion_one_piece=pinion_one_piece,
        diff_one_piece=diff_one_piece,
    )
