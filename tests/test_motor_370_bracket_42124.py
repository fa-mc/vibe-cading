# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the Lego 42124 Tamiya RK-370 motor bracket."""

from __future__ import annotations

import pytest

from parts.lego_42124 import Motor370Bracket
from parts.lego_42124.motor_370_bracket import RK370_DIAMETER, RK370_LENGTH
from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.lego.constants import BEAM_THICKNESS, STUD_PITCH
from vibe_cading.lego.technic_beam import LegoTechnicBeam
from vibe_cading.print_settings import FitGrade, ToleranceProfile


def _tpu72d_test_profile() -> ToleranceProfile:
    return ToleranceProfile(
        name="test_tpu72d",
        process="fdm",
        free=FitGrade(radial=0.075, axial=0.20, slot=0.0),
        slip=FitGrade(radial=0.125, axial=0.20, slot=0.075),
        press=FitGrade(radial=0.075, axial=0.20, slot=0.0),
    )


def _mock_2l_pin(bd) -> Solid:
    align_c = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.CENTER)
    return (
        Solid.from_native(bd.Cylinder(radius=2.4, height=16.0, align=align_c))
        .rotate("Y", 90.0)
        .union(
            Solid.from_native(bd.Cylinder(radius=3.0, height=1.8, align=align_c))
            .rotate("Y", 90.0)
        )
    )


def test_motor_370_bracket_geometry_tapered_bore_and_zip_tie_groove() -> None:
    bd = require_build123d("test_motor_370_bracket")
    prof = _tpu72d_test_profile()
    bracket = Motor370Bracket(profile=prof)
    solid = bracket.solid
    bb = solid.bounding_box()

    assert solid.solid_count == 1
    assert bb.xmin == pytest.approx(-11.9, abs=0.05)
    assert bb.xmax == pytest.approx(11.9, abs=0.05)
    assert bb.zmin == pytest.approx(0.0, abs=0.02)
    assert bb.zmax == pytest.approx(BEAM_THICKNESS + STUD_PITCH, abs=0.05)

    # Tapered inner bore: Ø25.2 mm gauge clears rigid base, hits flexible opening
    align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
    gauge_base = Solid.from_native(
        bd.Pos(0.0, 0.0, BEAM_THICKNESS + 0.1)
        * bd.Cylinder(radius=12.60, height=0.8, align=align_min)
    )
    gauge_open = Solid.from_native(
        bd.Pos(0.0, 0.0, BEAM_THICKNESS + STUD_PITCH - 1.5)
        * bd.Cylinder(radius=12.60, height=0.8, align=align_min)
    )
    assert solid.intersect(gauge_base).volume < 1e-4
    assert solid.intersect(gauge_open).volume > 5.0

    # Zip-tie groove probe at Z ∈ [9.8, 13.0]: recessed ring clears groove floor
    # (r_groove = outer_jaw_radius - 1.0 = 14.325) while hitting the front rim.
    r_groove = bracket.outer_jaw_radius - bracket.zip_tie_depth
    zip_ring_seated = Solid.from_native(
        bd.Pos(0.0, 0.0, 9.8)
        * (
            bd.Cylinder(radius=r_groove + 1.5, height=3.2, align=align_min)
            - bd.Cylinder(radius=r_groove + 0.05, height=3.2, align=align_min)
        )
    )
    zip_ring_rim = zip_ring_seated.translate((0.0, 0.0, 4.4))
    assert solid.intersect(zip_ring_seated).volume < 1e-4
    assert solid.intersect(zip_ring_rim).volume > 10.0

    # Nominal RK-370 clears full height; +0.6 mm positive control interferes
    motor_nom = Solid.from_native(
        bd.Pos(0.0, 0.0, BEAM_THICKNESS)
        * bd.Cylinder(radius=RK370_DIAMETER / 2.0, height=RK370_LENGTH, align=align_min)
    )
    motor_ctrl = Solid.from_native(
        bd.Pos(0.0, 0.0, BEAM_THICKNESS)
        * bd.Cylinder(
            radius=RK370_DIAMETER / 2.0 + 0.6,
            height=RK370_LENGTH,
            align=align_min,
        )
    )
    assert solid.intersect(motor_nom).volume < 1e-4
    assert solid.intersect(motor_ctrl).volume > 30.0


def test_motor_370_bracket_beams_and_technic_pins(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PRINT_PROFILE", "fdm_standard")
    bd = require_build123d("test_motor_370_bracket_pins")
    prof = _tpu72d_test_profile()
    solid = Motor370Bracket(profile=prof).solid

    # External 5L vertical Technic beams at X = ±16.0 mm + positive control
    beam_base = LegoTechnicBeam(length_in_studs=5).solid
    beam_vert = (
        beam_base.translate((-20.0, 0.0, -3.9))
        .rotate("X", 90.0)
        .rotate("Z", 90.0)
        .translate((0.0, 0.0, 3.9))
    )
    for sign in (-1.0, 1.0):
        assert solid.intersect(beam_vert.translate((sign * 16.0, 0.0, 0.0))).volume < 1e-4
        assert solid.intersect(beam_vert.translate((sign * 15.5, 0.0, 0.0))).volume > 5.0

    # Standard 2L Technic pins at all 4 holes (2 holes/side)
    pin_2l = _mock_2l_pin(bd)
    for sign in (-1.0, 1.0):
        for y_pos in (-STUD_PITCH, STUD_PITCH):
            seated = pin_2l.translate((sign * 12.0, y_pos, BEAM_THICKNESS / 2.0))
            shifted = pin_2l.translate((sign * 12.0, y_pos + 0.6, BEAM_THICKNESS / 2.0))
            assert solid.intersect(seated).volume < 1e-4
            assert solid.intersect(shifted).volume > 1.0

    # 3 holes/side variant: all 6 pins seat cleanly + shifted positive control
    solid_3 = Motor370Bracket(holes_per_side=3, profile=prof).solid
    assert solid_3.solid_count == 1
    for sign in (-1.0, 1.0):
        for y_pos in (-STUD_PITCH, 0.0, STUD_PITCH):
            seated = pin_2l.translate((sign * 12.0, y_pos, BEAM_THICKNESS / 2.0))
            shifted = pin_2l.translate((sign * 12.0, y_pos + 0.6, BEAM_THICKNESS / 2.0))
            assert solid_3.intersect(seated).volume < 1e-4
            assert solid_3.intersect(shifted).volume > 1.0


def test_motor_370_bracket_variants_demo_and_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PRINT_PROFILE", "fdm_standard")

    b_std = Motor370Bracket(profile="fdm_standard")
    assert b_std.solid.solid_count == 1

    # Compact motor where outer_jaw_radius <= half_plate (no corbel flare needed)
    b_small = Motor370Bracket(motor_diameter=16.0, profile="fdm_standard")
    assert b_small.solid.solid_count == 1

    pieces = Motor370Bracket.demo(profile="petg")
    assert len(pieces) == 4
    assert all(isinstance(p[0], Solid) and p[0].solid_count == 1 for p in pieces)

    with pytest.raises(ValueError, match="motor_diameter"):
        Motor370Bracket(motor_diameter=0.0)
    with pytest.raises(ValueError, match="jaw_length"):
        Motor370Bracket(jaw_length=6.5)
    with pytest.raises(ValueError, match="jaw_length"):
        Motor370Bracket(zip_tie_width=5.0)
    with pytest.raises(ValueError, match="zip_tie_width"):
        Motor370Bracket(zip_tie_width=0.0)
    with pytest.raises(ValueError, match="zip_tie_depth"):
        Motor370Bracket(zip_tie_depth=-0.5)
    with pytest.raises(ValueError, match="holes_per_side"):
        Motor370Bracket(holes_per_side=4)
    with pytest.raises(ValueError, match="pin_fit"):
        Motor370Bracket(pin_fit="invalid")
    with pytest.raises(ValueError, match="base_radial_relief"):
        Motor370Bracket(base_radial_relief=-0.1)
    with pytest.raises(ValueError, match="FDM strength"):
        Motor370Bracket(jaw_wall=2.0, zip_tie_depth=1.0, base_radial_relief=0.5)

    # Profile-aware groove-wall guard catches wide free.radial profiles
    wide_free = ToleranceProfile(
        name="wide_free_test",
        process="fdm",
        free=FitGrade(radial=0.60, axial=0.20, slot=0.0),
        slip=FitGrade(radial=0.05, axial=0.20, slot=0.0),
        press=FitGrade(radial=0.04, axial=0.20, slot=0.0),
    )
    with pytest.raises(ValueError, match="FDM strength"):
        Motor370Bracket(jaw_wall=2.70, profile=wide_free)

    # Oversized jaw/motor that would push 45° corbel below Z=3.9 mm midline
    with pytest.raises(ValueError, match="bottom-corner midline"):
        Motor370Bracket(motor_diameter=24.4, jaw_wall=4.5, profile="fdm_standard")
    with pytest.raises(ValueError, match="bottom-corner midline"):
        Motor370Bracket(motor_diameter=30.0, profile="fdm_standard")
