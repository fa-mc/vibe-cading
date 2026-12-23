# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the Lego 42124 / 65414 differential 24T belt pulley."""

from __future__ import annotations

import pytest

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.lego.technic_axle import TechnicAxle

from parts.technic_belt_drive.assembly_42124 import assemble
from parts.technic_belt_drive.diff_pulley_42124 import (
    DiffPulleyInnerHalf,
    DiffPulleyOuterHalf,
    Lego65414InterfaceSpec,
)


def _mock_65414_and_6589() -> tuple[Solid, Solid]:
    bd = require_build123d("test_42124_diff")
    align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
    iface = Lego65414InterfaceSpec()

    housing = Solid.from_native(
        bd.Pos(0.0, 0.0, -4.0) * bd.Cylinder(radius=10.52, height=6.80, align=align_min)
    )
    for ang_deg in iface.tab_angles_deg:
        flat_cut = Solid.from_native(
            bd.Pos(0.0, 9.60 + 2.0, -4.5)
            * bd.Box(24.0, 4.0, 7.80, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
        ).rotate("Z", ang_deg - 90.0)
        housing = housing.cut(flat_cut)
        tab = Solid.from_native(
            bd.Pos(0.0, 8.80, 2.75)
            * bd.Box(6.80, 1.60, 4.05, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
        )
        barb = Solid.from_native(
            bd.Pos(0.0, 0.5 * (9.55 + 10.28), 2.92)
            * bd.Box(
                4.00,
                10.28 - 9.55,
                4.76 - 2.92,
                align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
            )
        )
        housing = housing.union(tab.union(barb).rotate("Z", ang_deg - 90.0))

    gear_back = Solid.from_native(
        bd.Pos(0.0, 0.0, 1.0) * bd.Cylinder(radius=6.40, height=1.80, align=align_min)
    )
    gear_collar = Solid.from_native(
        bd.Pos(0.0, 0.0, 2.75) * bd.Cylinder(radius=4.80, height=1.25, align=align_min)
    )
    return housing, gear_back.union(gear_collar)


def test_diff_pulley_parts_mating_and_65414_interface() -> None:
    part_a = DiffPulleyInnerHalf(teeth=24, profile="petg")
    part_b = DiffPulleyOuterHalf(teeth=24, profile="petg")

    sa = part_a.solid
    sb_print = part_b.solid
    sb_asm = part_b.assembled_solid()

    assert sa.solid_count == 1
    assert sb_print.solid_count == 1
    assert sa.bounding_box().zmax == pytest.approx(4.00, abs=1e-4)
    assert sb_print.bounding_box().zmax == pytest.approx(5.00, abs=1e-4)
    assert sb_asm.bounding_box().zmax == pytest.approx(7.80, abs=1e-4)

    # Part A <-> Part B zero seated interference + positive phase-key lock
    assert sa.intersect(sb_asm).volume < 1e-4
    assert sa.intersect(sb_asm.rotate("Z", 15.0)).volume > 5.0

    # Real LDraw 65414 + 6589 seated clearance + snap retention + 3-lug torque lock
    housing, bevel_6589 = _mock_65414_and_6589()
    assert sa.intersect(housing).volume < 1e-4
    assert sb_asm.intersect(housing).volume < 1e-4
    assert sa.intersect(bevel_6589).volume < 1e-4
    assert sb_asm.intersect(bevel_6589).volume < 1e-4
    # 6589 bevel collar positive control (+0.60 mm axial shift hits outer hub floor)
    assert sb_asm.intersect(bevel_6589.translate((0.0, 0.0, 0.60))).volume > 10.0

    # Snap-fit retention positive control (-0.60 mm pull hits catch ledges)
    assert sa.intersect(housing.translate((0.0, 0.0, -0.60))).volume > 1.0
    # 3-lug torque-drive positive control (10 deg rotation hits drive slots)
    assert sb_asm.intersect(housing.rotate("Z", 10.0)).volume > 10.0

    # Output cross-axle spins freely at all angles
    axle = TechnicAxle(studs=3).solid.translate((0.0, 0.0, -4.0))
    for deg in (0.0, 22.5, 45.0):
        assert sb_asm.intersect(axle.rotate("Z", deg)).volume < 1e-4


    # Undersized diff pulley teeth rejected on BOTH halves before cavity/keyways/slots breach roots
    with pytest.raises(ValueError, match="teeth >= 24"):
        DiffPulleyInnerHalf(teeth=21, profile="petg")
    with pytest.raises(ValueError, match="teeth >= 24"):
        DiffPulleyOuterHalf(teeth=21, profile="petg")

    # Loose custom profile that pushes keyway notch wall below 0.90 mm is rejected cleanly
    from vibe_cading.print_settings import FitGrade, ToleranceProfile

    loose_prof = ToleranceProfile(
        name="too_loose_test",
        process="fdm",
        free=FitGrade(radial=0.35, axial=0.20, slot=0.0),
        slip=FitGrade(radial=0.25, axial=0.20, slot=0.0),
        press=FitGrade(radial=0.06, axial=0.20, slot=0.0),
    )
    with pytest.raises(ValueError, match="teeth >="):
        DiffPulleyInnerHalf(teeth=24, profile=loose_prof)


def test_42124_assembly_builds_cleanly() -> None:
    from vibe_cading.lego.belts import (
        TechnicBeltDrive,
        TechnicTimingPulley,
        technic_belt_for_pulleys,
    )

    pinion = TechnicTimingPulley(teeth=16, bore="axle", profile="petg")
    diff_a = DiffPulleyInnerHalf(teeth=24, profile="petg")
    belt = technic_belt_for_pulleys(pinion, diff_a, stud_distance=4.0)
    assert belt.teeth == 36
    assert belt.spec.belt_width == pytest.approx(5.60)

    # Custom half-pulleys are rejected cleanly by TechnicBeltDrive.from_pulleys
    with pytest.raises(TypeError, match="technic_belt_for_pulleys"):
        TechnicBeltDrive.from_pulleys(pinion, diff_a, stud_distance=4.0)

    # Default 42124 assembly: robust 2-piece pinion + 2-piece diff + TPU belt (5 pieces)
    pieces = assemble(pinion_teeth=16, diff_teeth=24, stud_distance=4.0, profile="petg")
    assert len(pieces) == 5
    for solid, _name, _color in pieces:
        assert solid.solid_count == 1

    # Non-1:1 seated belt-to-pulley clearance across all 4 halves + half-tooth positive controls
    p_bot, p_top, d_a, d_b, installed_belt = [solid for solid, _, _ in pieces]
    for half in (p_bot, p_top, d_a, d_b):
        assert half.intersect(installed_belt).volume < 1e-4
    assert p_bot.rotate("Z", 180.0 / 16).intersect(installed_belt).volume > 10.0
    assert d_a.rotate("Z", 180.0 / 24, origin=(32.0, 0.0, 0.0)).intersect(installed_belt).volume > 10.0

    # Opt-in all-one-piece 42124 assembly: 1-piece pinion + 1-piece diff + TPU belt (3 pieces)
    pieces_1p = assemble(
        pinion_teeth=16,
        diff_teeth=24,
        stud_distance=4.0,
        profile="petg",
        pinion_one_piece=True,
        diff_one_piece=True,
    )
    assert len(pieces_1p) == 3
    pinion_1p, diff_1p, belt_1p = [solid for solid, _, _ in pieces_1p]
    for part in (pinion_1p, diff_1p, belt_1p):
        assert part.solid_count == 1
    assert pinion_1p.intersect(belt_1p).volume < 1e-4
    assert diff_1p.intersect(belt_1p).volume < 1e-4
    assert pinion_1p.rotate("Z", 180.0 / 16).intersect(belt_1p).volume > 20.0
    assert diff_1p.rotate("Z", 180.0 / 24, origin=(32.0, 0.0, 0.0)).intersect(belt_1p).volume > 20.0
