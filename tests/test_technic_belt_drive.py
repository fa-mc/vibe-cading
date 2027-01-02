# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the Lego Technic timing belt wrapper and assembly."""

from __future__ import annotations

import pytest

from vibe_cading.lego.belts import (
    TechnicBeltDrive,
    TechnicTimingBelt,
    TechnicTimingPulley,
    solve_technic_belt_drive,
    technic_belt_for_pulleys,
)
from vibe_cading.lego.technic_axle import TechnicAxle
from vibe_cading.mechanical.belts import BeltProfileSpec

from parts.technic_belt_drive.assembly import assemble


def test_spec_and_solver_exact_1to1_grid() -> None:
    spec = BeltProfileSpec()
    assert spec.total_width == pytest.approx(7.60)
    assert spec.half_width == pytest.approx(3.80)
    assert spec.belt_width == pytest.approx(5.60)

    # At P=4.0 mm, every integer stud spacing gives exact integer teeth on 1:1
    for studs in (3, 4, 6, 8, 10):
        lay = solve_technic_belt_drive(12, 12, studs, spec=spec)
        assert lay.center_distance_mm == pytest.approx(studs * 8.0)
        assert lay.belt_teeth == 12 + 4 * studs
        assert lay.pitch_error_per_tooth_mm == pytest.approx(0.0, abs=1e-9)


def test_solver_rejects_colliding_pulleys() -> None:
    with pytest.raises(ValueError, match="too short"):
        solve_technic_belt_drive(12, 24, stud_distance=2.0)


def test_pulleys_and_belt_topology_and_envelope() -> None:
    # Default two-piece mode (one_piece=False): printable symmetric halves + mating pins
    p12 = TechnicTimingPulley(teeth=12, bore="axle", profile="fdm_standard")
    p14 = TechnicTimingPulley(teeth=14, bore="axle", profile="petg")
    p16 = TechnicTimingPulley(teeth=16, bore="axle", profile="petg")
    p24 = TechnicTimingPulley(teeth=24, bore="axle", profile="petg")
    idler = TechnicTimingPulley(teeth=14, bore="pin_free", profile="petg")
    belt = technic_belt_for_pulleys(p16, p24, stud_distance=6.0)

    # Compact 12T hubs under wider petg tolerances reject two-piece mating_pins (< 0.90 mm wall)
    # and succeed cleanly with one_piece=True; non-4 mm pitches balance pins.
    with pytest.raises(ValueError, match="hub wall for mating_pins"):
        TechnicTimingPulley(teeth=12, bore="axle", profile="petg")
    assert (
        TechnicTimingPulley(teeth=12, bore="axle", one_piece=True, profile="petg")
        .solid.solid_count
        == 1
    )
    assert (
        TechnicTimingPulley(teeth=16, bore="axle", pitch=3.0, profile="petg")
        .solid.solid_count
        == 1
    )
    with pytest.raises(ValueError, match="hub wall for mating_pins"):
        TechnicTimingPulley(teeth=12, bore="pin_free", profile="petg")
    idler_12 = TechnicTimingPulley(teeth=12, bore="pin_free", one_piece=True, profile="petg")
    assert idler_12.solid.solid_count == 1
    assert idler_12.solid.bounding_box().zmax == pytest.approx(7.60, abs=1e-4)

    assert belt.layout is not None
    assert isinstance(belt, TechnicTimingBelt)
    assert belt.layout.center_distance_mm == pytest.approx(48.0)
    assert belt.teeth == TechnicTimingBelt.for_drive(16, 24, stud_distance=6.0).teeth

    for pulley in (p12, p14, p24, idler):
        # Printable single half: body Z in [0, 3.80] + 1.20 mm locating pins -> Z max 5.00 mm
        assert pulley.one_piece is False
        assert pulley.solid.solid_count == 1
        bb = pulley.solid.bounding_box()
        assert bb.zmin == pytest.approx(0.0, abs=1e-4)
        assert bb.zmax == pytest.approx(5.00, abs=1e-4)

        # Assembled two halves: Z in [0, 7.60 mm], strictly non-overlapping seated,
        # and pins positively lock rotational phase when rotated 15 deg!
        bot, top = pulley.assembled_halves()
        assert bot.intersect(top).volume < 1e-4
        assert bot.intersect(top.rotate("Z", 15.0)).volume > 1.0
        bb_top = top.bounding_box()
        assert bb_top.zmin == pytest.approx(2.60, abs=1e-4)
        assert bb_top.zmax == pytest.approx(7.60, abs=1e-4)

    assert not p12.pin_holes
    assert p24.pin_holes
    assert belt.teeth == 44
    assert belt.solid.solid_count == 1
    bb_b = belt.solid.bounding_box()
    assert bb_b.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb_b.zmax == pytest.approx(5.60, abs=1e-4)


def test_exact_mesh_interference_and_axle_fit() -> None:
    # Default two-piece 16T:24T @ 6 studs has strictly 0.0 seated interference on all 4 halves
    drive = TechnicBeltDrive.create(16, 24, stud_distance=6.0, profile="petg")
    assert drive.stud_distance == pytest.approx(6.0)
    assert len(drive.assembly_pieces()) == 5
    a_bot, a_top = drive.positioned_pulley_a_halves()
    b_bot, b_top = drive.positioned_pulley_b_halves()
    belt = drive.installed_belt_solid

    for half in (a_bot, a_top, b_bot, b_top):
        assert half.intersect(belt).volume < 1e-4

    # Positive controls: half-tooth phase shift on either pulley must interfere strongly
    assert a_bot.rotate("Z", 180.0 / 16).intersect(belt).volume > 10.0
    assert a_top.rotate("Z", 180.0 / 16).intersect(belt).volume > 10.0
    assert b_bot.rotate("Z", 180.0 / 24, origin=(48.0, 0.0, 0.0)).intersect(belt).volume > 10.0

    # Real Lego Technic cross-axle passes cleanly through BOTH mated halves
    axle = TechnicAxle(studs=3).solid.translate((0.0, 0.0, -4.0))
    assert a_bot.intersect(axle).volume < 1e-4
    assert a_top.intersect(axle).volume < 1e-4
    assert a_bot.intersect(axle.rotate("Z", 20.0)).volume > 2.0
    assert a_top.intersect(axle.rotate("Z", 20.0)).volume > 2.0


def test_assemble_returns_expected_pieces() -> None:
    pieces_2p = assemble(16, 24, 6.0, profile="petg")
    assert len(pieces_2p) == 5
    for solid, name, _color in pieces_2p:
        assert solid.solid_count == 1
        assert name

    pieces_1p = assemble(16, 24, 6.0, profile="petg", one_piece=True)
    assert len(pieces_1p) == 3
    for solid, name, _color in pieces_1p:
        assert solid.solid_count == 1
        assert name


def test_technic_one_piece_pulley_and_drive() -> None:
    # Opt-in one_piece=True: even compact 12T hubs (axle & pin_free) work cleanly under petg
    p12_axle = TechnicTimingPulley(teeth=12, bore="axle", one_piece=True, profile="petg")
    p12_pin = TechnicTimingPulley(teeth=12, bore="pin_free", one_piece=True, profile="petg")
    p20 = TechnicTimingPulley(teeth=20, bore="axle", one_piece=True, profile="petg")
    p24 = TechnicTimingPulley(teeth=24, bore="axle", one_piece=True, profile="petg")

    for p in (p12_axle, p12_pin, p20, p24):
        assert p.one_piece is True
        assert p.mating_pins is False
        assert p.solid.solid_count == 1
        bb = p.solid.bounding_box()
        assert bb.zmin == pytest.approx(0.0, abs=1e-4)
        assert bb.zmax == pytest.approx(7.60, abs=1e-4)
    assert not p12_axle.pin_holes
    assert p24.pin_holes

    # Real cross-axle passes cleanly through full 7.60 mm one-piece hub
    axle = TechnicAxle(studs=3).solid.translate((0.0, 0.0, -4.0))
    assert p20.solid.intersect(axle).volume < 1e-4
    assert p20.solid.intersect(axle.rotate("Z", 20.0)).volume > 4.0

    # All-one-piece TechnicBeltDrive.create(..., one_piece=True) emits 3 pieces, zero interference
    drive = TechnicBeltDrive.create(16, 24, stud_distance=6.0, one_piece=True, profile="petg")
    assert len(drive.assembly_pieces()) == 3
    with pytest.raises(TypeError, match="mating_pins"):
        TechnicTimingPulley(teeth=16, bore="axle", mating_pins=False)  # type: ignore[call-arg]
    with pytest.raises(TypeError, match="mating_pins"):
        TechnicBeltDrive.create(16, 24, mating_pins=False)  # type: ignore[call-arg]
    pa = drive.positioned_pulley_a()
    pb = drive.positioned_pulley_b()
    belt = drive.installed_belt_solid
    assert pa.intersect(belt).volume < 1e-4
    assert pb.intersect(belt).volume < 1e-4
    assert pa.rotate("Z", 180.0 / 16).intersect(belt).volume > 20.0
    assert pb.rotate("Z", 180.0 / 24, origin=(48.0, 0.0, 0.0)).intersect(belt).volume > 20.0

    # Mixed 1-piece 16T pinion + 2-piece 24T diff pulley @ 4 studs has zero interference
    from vibe_cading.lego.belts import TechnicDiffTimingPulley

    pinion_1p = TechnicTimingPulley(teeth=16, bore="axle", one_piece=True, profile="petg")
    diff_2p = TechnicDiffTimingPulley(teeth=24, profile="petg")
    mixed = TechnicBeltDrive.from_pulleys(pinion_1p, diff_2p, stud_distance=4.0)
    assert len(mixed.assembly_pieces()) == 4
    m_a = mixed.positioned_pulley_a()
    m_b_a, m_b_b = mixed.positioned_pulley_b_halves()
    m_belt = mixed.installed_belt_solid
    for part in (m_a, m_b_a, m_b_b):
        assert part.intersect(m_belt).volume < 1e-4
    assert m_a.rotate("Z", 180.0 / 16).intersect(m_belt).volume > 20.0
    assert m_b_a.rotate("Z", 180.0 / 24, origin=(32.0, 0.0, 0.0)).intersect(m_belt).volume > 10.0

    # demo() builds cleanly
    demo_pieces = TechnicTimingPulley.demo(profile="petg")
    assert len(demo_pieces) == 4
    for solid, _name, _color in demo_pieces:
        assert solid.solid_count == 1


def test_technic_pulley_and_diff_compact_topology_and_grid_probes() -> None:
    """Verify TechnicTimingPulley & TechnicDiffTimingPulley B-Rep validity, face bounds & pin holes."""
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp
    from OCP.TopTools import TopTools_IndexedMapOfShape

    from vibe_cading._b123d_utils import require_build123d
    from vibe_cading.geometry import Solid
    from vibe_cading.lego.belts import TechnicDiffTimingPulley
    from vibe_cading.lego.constants import HOLE_SPACING

    def _face_count(solid: Solid) -> int:
        smap = TopTools_IndexedMapOfShape()
        TopExp.MapShapes_s(solid.to_ocp(), TopAbs_FACE, smap)
        return smap.Extent()

    p24_2p = TechnicTimingPulley(teeth=24, bore="axle", one_piece=False, profile="petg")
    p24_1p = TechnicTimingPulley(teeth=24, bore="axle", one_piece=True, profile="petg")
    assert BRepCheck_Analyzer(p24_2p.solid.to_ocp()).IsValid()
    assert BRepCheck_Analyzer(p24_1p.solid.to_ocp()).IsValid()
    # Regression guard against faceted 576-face tooth prisms (baseline: 612 / 840 faces)
    assert _face_count(p24_2p.solid) < 400
    assert _face_count(p24_1p.solid) < 450

    # All 4 Technic 8 mm grid pin holes are genuinely open through-bores
    bd = require_build123d("test_technic_grid_probes")
    align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
    for dx, dy in (
        (HOLE_SPACING, 0.0),
        (-HOLE_SPACING, 0.0),
        (0.0, HOLE_SPACING),
        (0.0, -HOLE_SPACING),
    ):
        probe_2p = Solid.from_native(
            bd.Pos(dx, dy, 0.0)
            * bd.Cylinder(radius=2.0, height=p24_2p.spec.half_width, align=align_min)
        )
        probe_1p = Solid.from_native(
            bd.Pos(dx, dy, 0.0)
            * bd.Cylinder(radius=2.0, height=p24_1p.spec.total_width, align=align_min)
        )
        assert p24_2p.solid.intersect(probe_2p).volume < 1e-5
        assert p24_1p.solid.intersect(probe_1p).volume < 1e-5

    # TechnicDiffTimingPulley (2-piece & 1-piece): valid B-Rep & compact face counts
    diff_2p = TechnicDiffTimingPulley(teeth=24, profile="petg")
    diff_1p = TechnicDiffTimingPulley(teeth=24, one_piece=True, profile="petg")
    for s, max_faces in (
        (diff_2p.inner_half, 400),
        (diff_2p.outer_half, 400),
        (diff_1p.solid, 450),
    ):
        assert s.solid_count == 1
        assert BRepCheck_Analyzer(s.to_ocp()).IsValid()
        assert _face_count(s) < max_faces
