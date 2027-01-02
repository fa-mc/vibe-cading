# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the generic mechanical timing belt and pulley library."""

from __future__ import annotations

import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

from vibe_cading.mechanical.belts import (
    BeltProfileSpec,
    TimingBelt,
    TimingBeltDrive,
    TimingPulley,
    belt_for_pulleys,
    solve_two_pulley_drive,
)
from vibe_cading.mechanical.gears.base import Gear
from vibe_cading.mechanical.gears.bore import DBore, HexBore, KeyedBore, RoundBore

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def test_lazy_instantiation_imports_zero_cad_kernels() -> None:
    """Instantiating TimingPulley and TimingBelt must not import build123d/cadquery/OCP."""
    code = (
        "import sys\n"
        "from vibe_cading.mechanical.belts import TimingPulley, TimingBelt, belt_for_pulleys\n"
        "p1 = TimingPulley(teeth=16, bore=5.0)\n"
        "p2 = TimingPulley(teeth=24, bore=5.0)\n"
        "b = belt_for_pulleys(p1, p2, center_distance_mm=50.0)\n"
        "leaked = [m for m in sys.modules if m == 'cadquery' or m.startswith('cadquery.') "
        "or m == 'build123d' or m.startswith('build123d.') or m == 'OCP' or m.startswith('OCP.')]\n"
        "assert not leaked, f'Leaked CAD kernels on init: {leaked}'\n"
        "assert b.teeth > 0 and b.layout is not None\n"
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = str(_REPO_ROOT)
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(_REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr


def test_generic_solver_mm_and_validation() -> None:
    spec = BeltProfileSpec()
    # 1:1 drive at 40.0 mm center distance -> exact 20 + 2*40/4 = 40T belt
    lay = solve_two_pulley_drive(20, 20, center_distance_mm=40.0, spec=spec)
    assert lay.center_distance_mm == pytest.approx(40.0)
    assert lay.belt_teeth == 40
    assert lay.pitch_error_per_tooth_mm == pytest.approx(0.0, abs=1e-9)
    assert lay.gear_ratio == pytest.approx(1.0)

    # Arbitrary non-grid mm spacing
    lay_arb = solve_two_pulley_drive(16, 24, center_distance_mm=53.5, spec=spec)
    assert lay_arb.center_distance_mm == pytest.approx(53.5)
    assert lay_arb.gear_ratio == pytest.approx(1.5)
    assert lay_arb.belt_teeth == int(round(lay_arb.geometric_pitch_length_mm / spec.pitch))

    with pytest.raises(ValueError, match="too short"):
        solve_two_pulley_drive(16, 24, center_distance_mm=20.0, spec=spec)
    with pytest.raises(ValueError, match=">= 8"):
        solve_two_pulley_drive(6, 20, center_distance_mm=40.0, spec=spec)

    # Negative clearances/overhangs rejected in BeltProfileSpec
    with pytest.raises(ValueError, match="axial_clearance"):
        BeltProfileSpec(axial_clearance=-0.1)
    with pytest.raises(ValueError, match="flank_clearance"):
        BeltProfileSpec(flank_clearance=-0.05)
    with pytest.raises(ValueError, match="flange_radial_overhang"):
        BeltProfileSpec(flange_radial_overhang=-0.2)

    # Excessive entry/exit wrap pitch drift emits UserWarning
    with pytest.warns(UserWarning, match="wrap pitch drift"):
        solve_two_pulley_drive(12, 24, center_distance_mm=48.0, spec=spec)


def test_timing_pulley_composable_bores_and_mating_pins() -> None:
    bores = [
        None,
        5.0,
        RoundBore(diameter=6.0),
        HexBore(across_flats=5.0),
        DBore(diameter=6.0, flat_offset=2.2),
        KeyedBore(diameter=6.0, key_width=2.0, key_depth=1.0),
    ]
    # Default TimingPulley is one_piece=False (robust 2-half split, Z in [0, 5.00] with pins)
    for bore in bores:
        p = TimingPulley(teeth=20, bore=bore, profile="petg")
        assert p.one_piece is False
        assert p.mating_pins is True
        assert p.solid.solid_count == 1
        bb = p.solid.bounding_box()
        assert bb.zmin == pytest.approx(0.0, abs=1e-4)
        assert bb.zmax == pytest.approx(5.00, abs=1e-4)

    # Asymmetric DBore & KeyedBore orient flat/keyway on +X so a matching shaft
    # passes cleanly through BOTH default flipped 2-piece halves and opt-in 1-piece pulleys.
    for asym_bore, shaft_bore in (
        (DBore(diameter=6.0, flat_offset=2.2), DBore(diameter=5.90, flat_offset=2.15)),
        (
            KeyedBore(diameter=6.0, key_width=2.0, key_depth=1.0),
            KeyedBore(diameter=5.90, key_width=1.90, key_depth=0.95),
        ),
    ):
        shaft = Gear.bore_cutter(shaft_bore, face_width=10.0, overcut=1.0).rotate("Z", -90.0)
        p_1p = TimingPulley(teeth=20, bore=asym_bore, one_piece=True, profile="petg")
        assert p_1p.solid.intersect(shaft).volume < 1e-4
        assert p_1p.solid.intersect(shaft.rotate("Z", 180.0)).volume > 2.0

        p_asym = TimingPulley(teeth=20, bore=asym_bore, profile="petg")
        a_bot, a_top = p_asym.assembled_halves()
        assert a_bot.intersect(shaft).volume < 1e-4
        assert a_top.intersect(shaft).volume < 1e-4
        # Positive control: rotating the shaft 180 deg must interfere with BOTH halves
        assert a_bot.intersect(shaft.rotate("Z", 180.0)).volume > 1.0
        assert a_top.intersect(shaft.rotate("Z", 180.0)).volume > 1.0

    # Default two-piece mode: seated mating pins have zero interference and lock rotation positively
    p_pins = TimingPulley(teeth=16, bore=5.0, profile="petg")
    assert p_pins.mating_pins is True
    assert p_pins.solid.bounding_box().zmax == pytest.approx(5.00, abs=1e-4)
    bot, top = p_pins.assembled_halves()
    assert bot.intersect(top).volume < 1e-4
    assert bot.intersect(top.rotate("Z", 15.0)).volume > 1.0
    # assembled_solid preserves exact total_width envelope
    asm = p_pins.assembled_solid()
    assert asm.solid_count == 1
    assert asm.bounding_box().zmax == pytest.approx(7.60, abs=1e-4)

    # Flangeless two-piece pulley (flange_height=0.0) builds cleanly without OCCT errors
    p_flangeless = TimingPulley(
        teeth=16,
        bore=5.0,
        spec=BeltProfileSpec(flange_height=0.0),
        profile="petg",
    )
    assert p_flangeless.solid.solid_count == 1
    assert p_flangeless.flange_radius == pytest.approx(p_flangeless.tip_radius)
    f_bot, f_top = p_flangeless.assembled_halves()
    assert f_bot.intersect(f_top).volume < 1e-4

    # Thin valid two-piece pulley rejects mating_pins when h_pin cannot seat with glue well,
    # and succeeds cleanly with one_piece=True.
    thin_spec = BeltProfileSpec(total_width=2.2, flange_height=0.5)
    with pytest.raises(ValueError, match="too thin for mating_pins"):
        TimingPulley(teeth=16, bore=5.0, spec=thin_spec, profile="petg")
    assert (
        TimingPulley(teeth=16, bore=5.0, spec=thin_spec, one_piece=True, profile="petg")
        .solid.solid_count
        == 1
    )

    # Tiny 8T hub rejects two-piece mating_pins, succeeds with one_piece=True
    with pytest.raises(ValueError, match="hub wall for mating_pins"):
        TimingPulley(teeth=8, bore=None, profile="petg")
    assert TimingPulley(teeth=8, bore=None, one_piece=True, profile="petg").solid.solid_count == 1

    # Oversized bore fails wall validation cleanly
    with pytest.raises(ValueError, match="hub wall"):
        TimingPulley(teeth=12, bore=11.0, one_piece=True, profile="petg")

    # demo() builds cleanly with default two-piece + opt-in one-piece
    demo_pieces = TimingPulley.demo(profile="petg")
    assert len(demo_pieces) == 4
    for solid, _name, _color in demo_pieces:
        assert solid.solid_count == 1


def test_belt_for_pulleys_helper_and_compatibility() -> None:
    p1 = TimingPulley(teeth=16, bore=5.0, total_width=7.60, profile="petg")
    p2 = TimingPulley(teeth=24, bore=6.0, total_width=8.00, profile="petg")
    belt = belt_for_pulleys(p1, p2, center_distance_mm=50.0, pretension=0.01)

    assert isinstance(belt, TimingBelt)
    assert belt.layout is not None
    assert belt.layout.center_distance_mm == pytest.approx(50.0)
    # Narrower channel (7.60 mm -> 5.60 mm belt) chosen automatically regardless of order
    assert belt.spec.belt_width == pytest.approx(5.60)
    belt_rev = belt_for_pulleys(p2, p1, center_distance_mm=50.0, pretension=0.01)
    assert belt_rev.spec.belt_width == pytest.approx(5.60)
    assert belt_rev.teeth == belt.teeth

    bb = belt.solid.bounding_box()
    assert belt.solid.solid_count == 1
    assert bb.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb.zmax == pytest.approx(5.60, abs=1e-4)

    # Incompatible pitch must raise cleanly
    p_other_pitch = TimingPulley(teeth=20, pitch=5.0, bore=5.0, profile="petg")
    with pytest.raises(ValueError, match="Incompatible pulley belt specs"):
        belt_for_pulleys(p1, p_other_pitch, center_distance_mm=60.0)

    # Incompatible flange Z-channel (thick flange collides with narrower belt's Z offset)
    p_thick_flange = TimingPulley(
        teeth=24,
        bore=6.0,
        spec=BeltProfileSpec(total_width=9.00, flange_height=1.50),
        profile="petg",
    )
    with pytest.raises(ValueError, match="Incompatible pulley flange channels"):
        belt_for_pulleys(p1, p_thick_flange, center_distance_mm=50.0)

    # Mismatched radial flange overhangs (default two-piece uncapped): collision check is
    # commutative; opt-in one-piece caps flange_radial_overhang to flange_height.
    p_big_fl = TimingPulley(
        teeth=16,
        bore=5.0,
        spec=BeltProfileSpec(flange_radial_overhang=6.0),
        profile="petg",
    )
    p_sm_fl = TimingPulley(
        teeth=24,
        bore=5.0,
        spec=BeltProfileSpec(flange_radial_overhang=1.0),
        profile="petg",
    )
    with pytest.raises(ValueError, match="too short"):
        belt_for_pulleys(p_big_fl, p_sm_fl, center_distance_mm=30.0)
    with pytest.raises(ValueError, match="too short"):
        belt_for_pulleys(p_sm_fl, p_big_fl, center_distance_mm=30.0)
    p_big_fl_1p = TimingPulley(
        teeth=16,
        bore=5.0,
        spec=BeltProfileSpec(flange_radial_overhang=6.0),
        one_piece=True,
        profile="petg",
    )
    assert p_big_fl_1p.flange_radius == pytest.approx(p_big_fl_1p.tip_radius + 0.80)
    assert belt_for_pulleys(p_big_fl_1p, p_sm_fl, center_distance_mm=30.0).teeth == 35


def test_generic_drive_from_pulleys_zero_interference() -> None:
    # Default two-piece drive (one_piece=False): 5 pieces, 0.0 seated interference on all 4 halves
    p_a = TimingPulley(teeth=16, bore=5.0, profile="petg")
    p_b = TimingPulley(teeth=24, bore=DBore(diameter=6.0, flat_offset=2.2), profile="petg")
    drive_2p = TimingBeltDrive.from_pulleys(p_a, p_b, center_distance_mm=48.0)

    a_bot, a_top = drive_2p.positioned_pulley_a_halves()
    b_bot, b_top = drive_2p.positioned_pulley_b_halves()
    belt = drive_2p.installed_belt_solid

    for half in (a_bot, a_top, b_bot, b_top):
        assert half.intersect(belt).volume < 1e-4
    # Positive controls: half-tooth shift strongly interferes with belt teeth
    assert a_bot.rotate("Z", 180.0 / 16).intersect(belt).volume > 10.0
    assert b_bot.rotate("Z", 180.0 / 24, origin=(48.0, 0.0, 0.0)).intersect(belt).volume > 10.0
    assert len(drive_2p.assembly_pieces()) == 5
    assert math.isclose(drive_2p.layout.center_distance_mm, 48.0)
    assert len(TimingBeltDrive.create(16, 24, center_distance_mm=48.0, profile="petg").assembly_pieces()) == 5

    # Opt-in one_piece=True monolithic drive: exact 7.60 mm envelope, <= 45 deg
    # flanges, 3 assembly pieces, zero belt interference, and DBore compatibility.
    p_1p_a = TimingPulley(teeth=16, bore=5.0, one_piece=True, profile="petg")
    p_1p_b = TimingPulley(
        teeth=24,
        bore=DBore(diameter=6.0, flat_offset=2.2),
        one_piece=True,
        profile="petg",
    )
    assert p_1p_a.one_piece is True
    assert p_1p_a.mating_pins is False
    assert p_1p_a.solid.solid_count == 1
    assert p_1p_a.solid.bounding_box().zmin == pytest.approx(0.0, abs=1e-4)
    assert p_1p_a.solid.bounding_box().zmax == pytest.approx(7.60, abs=1e-4)
    assert p_1p_a.flange_radius == pytest.approx(p_1p_a.tip_radius + 0.80)
    assert p_1p_a.assembled_solid() is p_1p_a.solid
    with pytest.raises(ValueError, match="only valid for two-piece"):
        p_1p_a.assembled_halves()

    drive_1p = TimingBeltDrive.from_pulleys(p_1p_a, p_1p_b, center_distance_mm=48.0)
    assert len(drive_1p.assembly_pieces()) == 3
    belt_1p = drive_1p.installed_belt_solid
    pa_1p = drive_1p.positioned_pulley_a()
    pb_1p = drive_1p.positioned_pulley_b()
    assert pa_1p.intersect(belt_1p).volume < 1e-4
    assert pb_1p.intersect(belt_1p).volume < 1e-4
    assert pa_1p.rotate("Z", 180.0 / 16).intersect(belt_1p).volume > 20.0
    assert pb_1p.rotate("Z", 180.0 / 24, origin=(48.0, 0.0, 0.0)).intersect(belt_1p).volume > 20.0

    # Flangeless and zero-overhang one-piece pulleys both build cleanly (no degenerate cone)
    for edge_spec in (
        BeltProfileSpec(flange_height=0.0),
        BeltProfileSpec(flange_height=0.8, flange_radial_overhang=0.0),
    ):
        p_1p_edge = TimingPulley(
            teeth=16,
            bore=5.0,
            one_piece=True,
            spec=edge_spec,
            profile="petg",
        )
        assert p_1p_edge.solid.solid_count == 1
        assert p_1p_edge.solid.bounding_box().zmax == pytest.approx(7.60, abs=1e-4)

    # Positional profile argument binds to profile (not one_piece), and mating_pins is not accepted
    p_pos = TimingPulley(16, 4.0, 7.6, 5.0, 1.35, "fdm_standard")
    assert p_pos.one_piece is False
    assert p_pos.mating_pins is True
    assert p_pos._profile.name == "fdm_standard"
    with pytest.raises(TypeError, match="mating_pins"):
        TimingPulley(teeth=16, bore=5.0, mating_pins=False)  # type: ignore[call-arg]
    with pytest.raises(TypeError, match="mating_pins"):
        TimingBeltDrive.create(16, 24, mating_pins=False)  # type: ignore[call-arg]

    # TimingBeltDrive.create(..., one_piece=True) emits 3 pieces
    drive_1p_create = TimingBeltDrive.create(
        16, 24, center_distance_mm=48.0, one_piece=True, profile="petg"
    )
    assert len(drive_1p_create.assembly_pieces()) == 3


def _count_faces_and_cylinders(solid) -> tuple[int, list[tuple[float, float, float]]]:
    """Return ``(total_faces, [(radius, cx, cy), ...])`` for cylindrical faces."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    total = 0
    cyls: list[tuple[float, float, float]] = []
    exp = TopExp_Explorer(solid.to_ocp(), TopAbs_FACE)
    while exp.More():
        total += 1
        face = TopoDS.Face_s(exp.Current())
        surf = BRepAdaptor_Surface(face)
        if surf.GetType() == GeomAbs_Cylinder:
            cyl = surf.Cylinder()
            loc = cyl.Location()
            cyls.append((float(cyl.Radius()), float(loc.X()), float(loc.Y())))
        exp.Next()
    return total, cyls


def _assert_brep_valid(solid) -> None:
    from OCP.BRepCheck import BRepCheck_Analyzer

    assert solid.solid_count == 1
    assert BRepCheck_Analyzer(solid.to_ocp()).IsValid()


def test_belt_analytical_outer_faces_and_compact_topology() -> None:
    """Circular and installed belts must use analytical outer B-Rep curves, not dense facets."""
    # 1. Circular 44T printable belt: 1 exact outer cylinder + 44 inner valley arcs
    belt = TimingBelt.for_drive(16, 24, center_distance_mm=48.0)
    s_circ = belt.solid
    _assert_brep_valid(s_circ)
    n_faces, cyls = _count_faces_and_cylinders(s_circ)
    outer_cyls = [
        c for c in cyls
        if abs(c[0] - belt.outer_radius) < 1e-4 and math.hypot(c[1], c[2]) < 1e-4
    ]
    valley_cyls = [
        c for c in cyls
        if abs(c[0] - belt.root_radius) < 1e-4 and math.hypot(c[1], c[2]) < 1e-4
    ]
    assert len(outer_cyls) == 1
    assert len(valley_cyls) == belt.teeth
    assert n_faces < 650  # baseline polygonal outer+inner had 1,058 faces
    bb = s_circ.bounding_box()
    assert bb.xmin == pytest.approx(-belt.outer_radius, abs=1e-4)
    assert bb.xmax == pytest.approx(belt.outer_radius, abs=1e-4)
    assert bb.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb.zmax == pytest.approx(belt.spec.belt_width, abs=1e-4)

    # 2. Installed belts across asymmetric (A < B), reversed (A > B), 1:1 (A == B),
    #    and odd-belt-tooth layouts: exact 2 outer pulley-wrap cylinders + zero clash
    for teeth_a, teeth_b, cd in (
        (16, 24, 48.0),  # A < B, 44T even
        (24, 16, 48.0),  # A > B (negative beta), 44T even
        (16, 16, 40.0),  # A == B (beta == 0), 36T even
        (16, 24, 46.0),  # odd 43T belt
    ):
        drive = TimingBeltDrive.create(
            teeth_a=teeth_a,
            teeth_b=teeth_b,
            center_distance_mm=cd,
            one_piece=True,
            profile="petg",
        )
        lay = drive.layout
        s_inst = drive.installed_belt_solid
        _assert_brep_valid(s_inst)
        n_f, inst_cyls = _count_faces_and_cylinders(s_inst)
        r_a_out = lay.radius_a + lay.spec.pitch_line_offset
        r_b_out = lay.radius_b + lay.spec.pitch_line_offset
        cyl_a = [
            c for c in inst_cyls
            if abs(c[0] - r_a_out) < 1e-4 and math.hypot(c[1], c[2]) < 1e-4
        ]
        cyl_b = [
            c for c in inst_cyls
            if abs(c[0] - r_b_out) < 1e-4 and math.hypot(c[1] - cd, c[2]) < 1e-4
        ]
        assert len(cyl_a) == 1
        assert len(cyl_b) == 1
        # Inner root valleys on pulley wraps must also use exact analytical cylinders
        r_a_in = lay.radius_a - lay.spec.pitch_line_offset
        r_b_in = lay.radius_b - lay.spec.pitch_line_offset
        inner_cyl_a = [
            c for c in inst_cyls
            if abs(c[0] - r_a_in) < 1e-4 and math.hypot(c[1], c[2]) < 1e-4
        ]
        inner_cyl_b = [
            c for c in inst_cyls
            if abs(c[0] - r_b_in) < 1e-4 and math.hypot(c[1] - cd, c[2]) < 1e-4
        ]
        assert len(inner_cyl_a) >= 2
        assert len(inner_cyl_b) >= 2
        if lay.belt_teeth == 44:
            assert n_f < 650  # baseline polygonal installed belt had 1,172 faces
        ibb = s_inst.bounding_box()
        assert ibb.xmin == pytest.approx(-r_a_out, abs=1e-4)
        assert ibb.xmax == pytest.approx(cd + r_b_out, abs=1e-4)
        assert ibb.zmin == pytest.approx(lay.spec.belt_z_offset, abs=1e-4)
        assert ibb.zmax == pytest.approx(
            lay.spec.belt_z_offset + lay.spec.belt_width, abs=1e-4
        )
        pa = drive.positioned_pulley_a()
        pb = drive.positioned_pulley_b()
        assert pa.intersect(s_inst).volume < 1e-4
        assert pb.intersect(s_inst).volume < 1e-4
        assert pa.rotate("Z", 180.0 / teeth_a).intersect(s_inst).volume > 15.0
        assert pb.rotate("Z", 180.0 / teeth_b, origin=(cd, 0.0, 0.0)).intersect(s_inst).volume > 15.0


def test_pulley_hub_first_brep_validity_probes_and_subclass_hooks() -> None:
    """Verify hub-first shell stitching B-Rep validity, feature probes, and subclass contracts."""
    from vibe_cading._b123d_utils import axle_cross_section_b123d, require_build123d
    from vibe_cading.geometry import Solid

    bd = require_build123d("test_belts_probes")
    align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

    # 1. All edge-case flange/bore variants produce valid B-Rep solids with exact crest arcs
    for p in (
        TimingPulley(teeth=16, bore=5.0, profile="petg"),
        TimingPulley(teeth=16, bore=5.0, one_piece=True, profile="petg"),
        TimingPulley(
            teeth=16,
            bore=5.0,
            spec=BeltProfileSpec(flange_height=0.8, flange_radial_overhang=0.0),
            profile="petg",
        ),
        TimingPulley(
            teeth=16,
            bore=5.0,
            one_piece=True,
            spec=BeltProfileSpec(flange_height=0.8, flange_radial_overhang=0.0),
            profile="petg",
        ),
        TimingPulley(
            teeth=16,
            bore=5.0,
            spec=BeltProfileSpec(flange_height=0.0),
            profile="petg",
        ),
        TimingPulley(teeth=8, bore=None, one_piece=True, profile="petg"),
    ):
        _assert_brep_valid(p.solid)
        n_faces, cyls = _count_faces_and_cylinders(p.solid)
        crest_cyls = [
            c for c in cyls
            if abs(c[0] - p.tip_radius) < 1e-4 and math.hypot(c[1], c[2]) < 1e-4
        ]
        # Zero-overhang flanges add cylindrical flange rim faces at r == tip_radius too
        assert len(crest_cyls) >= p.teeth
        # Compact tooth faces (13/tooth + up to 2/tooth shelves) + bore/pin faces
        # vs baseline 24+ faces/tooth (464–612 faces on 16T).
        assert n_faces < p.teeth * 16 + 70

    # 2. Falsifiable spatial probes on 2-piece mating pins, blind pockets, glue trap, and bore
    p16 = TimingPulley(teeth=16, bore=5.0, profile="petg")
    s16 = p16.solid
    half_h = p16.spec.half_width
    r_circle, r_pin, r_pocket, h_pin, d_pocket, trap_extra = p16._mating_pin_geometry()
    assert trap_extra > 0.08

    # Central bore is open all the way through
    bore_probe = Solid.from_native(
        bd.Cylinder(radius=2.0, height=half_h + 1.0, align=align_min)
    )
    assert s16.intersect(bore_probe).volume < 1e-5

    # Both mating pins occupy solid material above Z = half_width
    for ang in (45.0, -135.0):
        px = r_circle * math.cos(math.radians(ang))
        py = r_circle * math.sin(math.radians(ang))
        pin_probe = Solid.from_native(
            bd.Pos(px, py, half_h + 0.15)
            * bd.Cylinder(radius=0.5 * r_pin, height=0.40, align=align_min)
        )
        assert s16.intersect(pin_probe).volume > 0.10

    # Both pockets are hollow inside [half_h - d_pocket, half_h], blind above Z = 0,
    # and carry the widened rim glue-trap bevel just below Z = half_width
    for ang in (-45.0, 135.0):
        px = r_circle * math.cos(math.radians(ang))
        py = r_circle * math.sin(math.radians(ang))
        void_probe = Solid.from_native(
            bd.Pos(px, py, half_h - d_pocket + 0.20)
            * bd.Cylinder(radius=0.5 * r_pocket, height=0.50, align=align_min)
        )
        floor_probe = Solid.from_native(
            bd.Pos(px, py, 0.10)
            * bd.Cylinder(radius=0.5 * r_pocket, height=0.40, align=align_min)
        )
        assert s16.intersect(void_probe).volume < 1e-5
        assert s16.intersect(floor_probe).volume > 0.10
        # Glue-trap mouth annulus probe: open in the bevel near Z=half_h, solid below it
        r_probe_off = r_pocket + 0.40 * trap_extra
        trap_void = Solid.from_native(
            bd.Pos(px + r_probe_off, py, half_h - 0.05)
            * bd.Cylinder(radius=0.02, height=0.04, align=align_min)
        )
        trap_wall_below = Solid.from_native(
            bd.Pos(px + r_probe_off, py, half_h - 0.60)
            * bd.Cylinder(radius=0.02, height=0.25, align=align_min)
        )
        assert s16.intersect(trap_void).volume < 1e-6
        assert s16.intersect(trap_wall_below).volume > 1e-4

    # 3. Subclass backward-compatibility: tooth_profile_2d() override is honored
    class _SmoothDiskPulley(TimingPulley):
        def tooth_profile_2d(self) -> list[tuple[float, float]]:
            r_custom = self.root_radius + 0.20
            return [
                (r_custom * math.cos(2.0 * math.pi * i / 36), r_custom * math.sin(2.0 * math.pi * i / 36))
                for i in range(36)
            ]

    p_custom = _SmoothDiskPulley(
        teeth=16,
        bore=5.0,
        one_piece=True,
        spec=BeltProfileSpec(flange_height=0.0),
        profile="petg",
    )
    _assert_brep_valid(p_custom.solid)
    assert p_custom.solid.bounding_box().xmax == pytest.approx(
        p_custom.root_radius + 0.20, abs=1e-2
    )

    # 4. Subclass backward-compatibility: overlapping cutters AND outer rim cutters
    class _NotchedOverlapPulley(TimingPulley):
        def _build_extra_cutters(self, height: float) -> list[Solid]:
            base = super()._build_extra_cutters(height)
            # Overlapping internal key-slot intersecting the round bore
            slot = Solid.from_native(
                bd.Pos(2.5, 0.0, -0.5)
                * bd.Box(2.0, 1.4, height + 1.0, align=align_min)
            )
            # Outer flange rim notch reaching beyond root_radius
            rim_notch = Solid.from_native(
                bd.Pos(self.flange_radius, 0.0, -0.5)
                * bd.Box(1.2, 2.0, self.spec.flange_height + 1.0, align=align_min)
            )
            return base + [slot, rim_notch]

    p_notch = _NotchedOverlapPulley(teeth=20, bore=5.0, one_piece=False, profile="petg")
    _assert_brep_valid(p_notch.solid)
    notch_probe = Solid.from_native(
        bd.Pos(p_notch.flange_radius - 0.2, 0.0, 0.2)
        * bd.Box(0.3, 0.8, 0.4, align=align_min)
    )
    slot_probe = Solid.from_native(
        bd.Pos(3.0, 0.0, 0.5) * bd.Box(0.6, 0.6, 1.0, align=align_min)
    )
    assert p_notch.solid.intersect(notch_probe).volume < 1e-5
    assert p_notch.solid.intersect(slot_probe).volume < 1e-5

    # 5. Fast 2D axle_cross_section_b123d exact B-Rep parity vs 3D boolean reference
    ax_fast = Solid.from_native(axle_cross_section_b123d(5.0, 2.0, 8.0))
    _assert_brep_valid(ax_fast)
    cyl_ref = Solid.from_native(bd.Cylinder(radius=2.5, height=8.0, align=align_min))
    arm_h = Solid.from_native(bd.Box(5.0, 2.0, 8.0, align=align_min))
    arm_v = Solid.from_native(bd.Box(2.0, 5.0, 8.0, align=align_min))
    ax_ref = cyl_ref.intersect(arm_h.union(arm_v))
    assert ax_fast.volume == pytest.approx(ax_ref.volume, rel=1e-6)
    assert ax_fast.cut(ax_ref).volume < 1e-5
    assert ax_ref.cut(ax_fast).volume < 1e-5
    # Degenerate fallback when arm_width >= tip_to_tip / sqrt(2)
    ax_deg = Solid.from_native(axle_cross_section_b123d(4.0, 3.2, 5.0))
    _assert_brep_valid(ax_deg)
    # Non-positive dimensions rejected cleanly
    with pytest.raises(ValueError, match="length"):
        axle_cross_section_b123d(5.0, 2.0, -3.0)
    with pytest.raises(ValueError, match="length"):
        axle_cross_section_b123d(5.0, 2.0, 0.0)
    with pytest.raises(ValueError, match="arm_width"):
        axle_cross_section_b123d(5.0, 0.0, 5.0)
    with pytest.raises(ValueError, match="tip_to_tip"):
        axle_cross_section_b123d(0.0, 2.0, 5.0)


def test_zero_fillet_zero_flank_specs_and_buried_cavity_fallbacks() -> None:
    """Valid zero-fillet/zero-flank specs and multi-shell/undersized-flange subclasses stay valid."""
    from vibe_cading._b123d_utils import require_build123d
    from vibe_cading.geometry import Solid

    bd = require_build123d("test_zero_fillet_fallbacks")
    align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

    # 1. Zero-length tooth segments (fillet=0, flank=0, tip_radius=0) must never crash OCP
    edge_specs = (
        BeltProfileSpec(pulley_mouth_fillet_ratio=0.0),
        BeltProfileSpec(
            pulley_mouth_fillet_ratio=0.0,
            pulley_flank_angle_deg=0.0,
            belt_flank_angle_deg=0.0,
        ),
        BeltProfileSpec(belt_root_fillet_ratio=0.0),
        BeltProfileSpec(belt_flank_angle_deg=0.0),
        BeltProfileSpec(
            belt_root_fillet_ratio=0.0,
            belt_flank_angle_deg=0.0,
        ),
        BeltProfileSpec(belt_tip_radius_ratio=0.0),
    )
    for spec in edge_specs:
        for one_piece in (False, True):
            p = TimingPulley(teeth=16, bore=5.0, spec=spec, one_piece=one_piece, profile="petg")
            _assert_brep_valid(p.solid)
        b = TimingBelt(teeth=44, spec=spec)
        _assert_brep_valid(b.solid)
        lay = solve_two_pulley_drive(16, 24, center_distance_mm=48.0, spec=spec)
        ib = TimingBelt.build_installed_solid(lay)
        _assert_brep_valid(ib)

    # 2. Buried internal-void cutter in _build_extra_cutters() falls back cleanly (2-piece & 1-piece)
    class _BuriedCavityPulley(TimingPulley):
        def _build_extra_cutters(self, height: float) -> list[Solid]:
            base = super()._build_extra_cutters(height)
            cavity = Solid.from_native(
                bd.Pos(6.5, 0.0, 0.5 * height - 0.5)
                * bd.Box(1.0, 1.0, 1.0, align=align_min)
            )
            return base + [cavity]

    for one_piece in (False, True):
        p_ref = TimingPulley(teeth=24, bore=5.0, one_piece=one_piece, profile="petg")
        p_cav = _BuriedCavityPulley(teeth=24, bore=5.0, one_piece=one_piece, profile="petg")
        _assert_brep_valid(p_cav.solid)
        assert p_ref.solid.volume - p_cav.solid.volume == pytest.approx(1.0, abs=1e-2)

    # 3. Subclass forcing flange_radius < tip_radius falls back cleanly without open shells
    class _UndersizedFlangePulley(TimingPulley):
        def __init__(self, **kwargs) -> None:
            super().__init__(**kwargs)
            self.flange_radius = self.tip_radius - 0.30

    for one_piece in (False, True):
        p_under = _UndersizedFlangePulley(teeth=16, bore=5.0, one_piece=one_piece, profile="petg")
        _assert_brep_valid(p_under.solid)

    # 4. Subclass overriding TimingBelt._inner_profile_points() is honored
    class _SmoothInnerBelt(TimingBelt):
        def _inner_profile_points(self) -> list[tuple[float, float]]:
            r_in = self.root_radius - 0.25
            return [
                (r_in * math.cos(2.0 * math.pi * i / 48), r_in * math.sin(2.0 * math.pi * i / 48))
                for i in range(48)
            ]

    b_custom = _SmoothInnerBelt(teeth=36)
    _assert_brep_valid(b_custom.solid)
    b_std = TimingBelt(teeth=36)
    assert abs(b_custom.solid.volume - b_std.solid.volume) > 50.0


def test_default_pulleys_use_zero_boolean_stitched_fast_path(monkeypatch) -> None:
    """Default 2-piece and 1-piece pulleys must stay on the stitched fast path (no silent fallback)."""
    import vibe_cading.mechanical.belts.pulley as pulley_mod
    from vibe_cading.lego.belts import TechnicTimingPulley

    def _forbid_fallback(*_args, **_kwargs):
        raise AssertionError("Default pulley unexpectedly fell back from stitched fast path")

    monkeypatch.setattr(pulley_mod, "_build_pulley_outer_blank_ocp", _forbid_fallback)
    monkeypatch.setattr(TimingPulley, "_build_legacy_blank", _forbid_fallback)

    for p in (
        TimingPulley(teeth=16, bore=5.0, one_piece=False, profile="petg"),
        TimingPulley(teeth=16, bore=5.0, one_piece=True, profile="petg"),
        TechnicTimingPulley(teeth=24, bore="axle", one_piece=False, profile="petg"),
        TechnicTimingPulley(teeth=24, bore="axle", one_piece=True, profile="petg"),
    ):
        _assert_brep_valid(p.solid)
