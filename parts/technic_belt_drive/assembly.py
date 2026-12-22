# SPDX-License-Identifier: Apache-2.0

"""Assembled 1-stud Lego Technic timed belt drive.

Thin assembly entry point delegating to :class:`vibe_cading.lego.belts.TechnicBeltDrive`.
Defaults to support-free one-piece pulleys (``one_piece=True``); pass
``one_piece=False`` for the two-half split pulleys. Use with
``render_3d.py --assembly parts.technic_belt_drive.assembly`` or
``render_png.py --assembly parts.technic_belt_drive.assembly --sheet``.
"""

from __future__ import annotations

from vibe_cading.lego.belts import TechnicBeltDrive
from vibe_cading.print_settings import ProfileSpec
from vibe_cading.protocols import AssemblyPiece


def assemble(
    teeth_a: int = 16,
    teeth_b: int = 24,
    stud_distance: float = 6.0,
    pitch: float = 4.0,
    pretension: float = 0.01,
    profile: ProfileSpec = None,
    one_piece: bool = True,
) -> list[AssemblyPiece]:
    """Build the assembled Technic timing belt drive for preview."""
    drive = TechnicBeltDrive.create(
        teeth_a=int(teeth_a),
        teeth_b=int(teeth_b),
        stud_distance=float(stud_distance),
        pitch=float(pitch),
        pretension=float(pretension),
        profile=profile,
        one_piece=bool(one_piece),
    )
    belt_piece: AssemblyPiece = (
        drive.installed_belt_solid,
        f"Belt_{drive.layout.belt_teeth}T_5p6mm_TPU95A",
        "dimgray",
    )
    if drive.pulley_a.one_piece:
        return [
            (drive.positioned_pulley_a(), f"Pulley_{drive.layout.teeth_a}T_OnePiece_PETG", "steelblue"),
            (drive.positioned_pulley_b(), f"Pulley_{drive.layout.teeth_b}T_OnePiece_PETG", "darkorange"),
            belt_piece,
        ]
    a_bot, a_top = drive.positioned_pulley_a_halves()
    b_bot, b_top = drive.positioned_pulley_b_halves()
    return [
        (a_bot, f"Pulley_{drive.layout.teeth_a}T_BottomHalf_PETG", "steelblue"),
        (a_top, f"Pulley_{drive.layout.teeth_a}T_TopHalf_PETG", "cornflowerblue"),
        (b_bot, f"Pulley_{drive.layout.teeth_b}T_BottomHalf_PETG", "darkorange"),
        (b_top, f"Pulley_{drive.layout.teeth_b}T_TopHalf_PETG", "sandybrown"),
        belt_piece,
    ]
