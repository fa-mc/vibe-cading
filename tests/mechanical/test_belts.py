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
    # Default TimingPulley is one_piece=True (monolithic Z in [0, 7.60], mating_pins=False)
    for bore in bores:
        p = TimingPulley(teeth=20, bore=bore, profile="petg")
        assert p.one_piece is True
        assert p.mating_pins is False
        assert p.solid.solid_count == 1
        bb = p.solid.bounding_box()
        assert bb.zmin == pytest.approx(0.0, abs=1e-4)
        assert bb.zmax == pytest.approx(7.60, abs=1e-4)

    # Asymmetric DBore & KeyedBore orient flat/keyway on +X so a matching shaft
    # passes cleanly through BOTH default one-piece pulleys and flipped 2-piece halves.
    for asym_bore, shaft_bore in (
        (DBore(diameter=6.0, flat_offset=2.2), DBore(diameter=5.90, flat_offset=2.15)),
        (
            KeyedBore(diameter=6.0, key_width=2.0, key_depth=1.0),
            KeyedBore(diameter=5.90, key_width=1.90, key_depth=0.95),
        ),
    ):
        shaft = Gear.bore_cutter(shaft_bore, face_width=10.0, overcut=1.0).rotate("Z", -90.0)
        p_1p = TimingPulley(teeth=20, bore=asym_bore, profile="petg")
        assert p_1p.solid.intersect(shaft).volume < 1e-4
        assert p_1p.solid.intersect(shaft.rotate("Z", 180.0)).volume > 2.0

        p_asym = TimingPulley(teeth=20, bore=asym_bore, one_piece=False, profile="petg")
        a_bot, a_top = p_asym.assembled_halves()
        assert a_bot.intersect(shaft).volume < 1e-4
        assert a_top.intersect(shaft).volume < 1e-4
        # Positive control: rotating the shaft 180 deg must interfere with BOTH halves
        assert a_bot.intersect(shaft.rotate("Z", 180.0)).volume > 1.0
        assert a_top.intersect(shaft.rotate("Z", 180.0)).volume > 1.0

    # Two-piece option (one_piece=False): seated mating pins have zero interference
    # and lock rotation positively.
    p_pins = TimingPulley(teeth=16, bore=5.0, mating_pins=True, one_piece=False, profile="petg")
    assert p_pins.solid.bounding_box().zmax == pytest.approx(5.00, abs=1e-4)
    bot, top = p_pins.assembled_halves()
    assert bot.intersect(top).volume < 1e-4
    assert bot.intersect(top.rotate("Z", 15.0)).volume > 1.0
    # assembled_solid preserves exact total_width envelope
    asm = p_pins.assembled_solid()
    assert asm.solid_count == 1
    assert asm.bounding_box().zmax == pytest.approx(7.60, abs=1e-4)

    # mating_pins=False on two-piece produces clean flat mid-plane at Z = half_width
    p_flat = TimingPulley(teeth=16, bore=5.0, mating_pins=False, one_piece=False, profile="petg")
    assert p_flat.solid.bounding_box().zmax == pytest.approx(3.80, abs=1e-4)

    # Flangeless two-piece pulley (flange_height=0.0) builds cleanly without OCCT errors
    p_flangeless = TimingPulley(
        teeth=16,
        bore=5.0,
        spec=BeltProfileSpec(flange_height=0.0),
        one_piece=False,
        profile="petg",
    )
    assert p_flangeless.solid.solid_count == 1
    assert p_flangeless.flange_radius == pytest.approx(p_flangeless.tip_radius)
    f_bot, f_top = p_flangeless.assembled_halves()
    assert f_bot.intersect(f_top).volume < 1e-4

    # Thin valid two-piece pulley rejects mating_pins when h_pin cannot seat with glue well,
    # and succeeds cleanly with mating_pins=False (or default one_piece=True).
    thin_spec = BeltProfileSpec(total_width=2.2, flange_height=0.5)
    with pytest.raises(ValueError, match="too thin for mating_pins"):
        TimingPulley(
            teeth=16, bore=5.0, mating_pins=True, spec=thin_spec, one_piece=False, profile="petg"
        )
    p_thin = TimingPulley(
        teeth=16, bore=5.0, mating_pins=False, spec=thin_spec, one_piece=False, profile="petg"
    )
    assert p_thin.solid.solid_count == 1
    t_bot, t_top = p_thin.assembled_halves()
    assert t_bot.intersect(t_top).volume < 1e-4
    assert TimingPulley(teeth=16, bore=5.0, spec=thin_spec, profile="petg").solid.solid_count == 1

    # Tiny 8T hub rejects mating_pins in two-piece mode, succeeds with mating_pins=False or 1-piece
    with pytest.raises(ValueError, match="hub wall for mating_pins"):
        TimingPulley(teeth=8, bore=None, mating_pins=True, one_piece=False, profile="petg")
    assert (
        TimingPulley(teeth=8, bore=None, mating_pins=False, one_piece=False, profile="petg")
        .solid.solid_count
        == 1
    )
    assert TimingPulley(teeth=8, bore=None, profile="petg").solid.solid_count == 1

    # Oversized bore fails wall validation cleanly
    with pytest.raises(ValueError, match="hub wall"):
        TimingPulley(teeth=12, bore=11.0, mating_pins=False, profile="petg")

    # demo() builds cleanly with default one-piece + explicit two-piece pair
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

    # Mismatched radial flange overhangs (two-piece uncapped): collision check is commutative;
    # one-piece caps flange_radial_overhang to flange_height so the same tight CD fits cleanly.
    p_big_fl = TimingPulley(
        teeth=16,
        bore=5.0,
        spec=BeltProfileSpec(flange_radial_overhang=6.0),
        one_piece=False,
        profile="petg",
    )
    p_sm_fl = TimingPulley(
        teeth=24,
        bore=5.0,
        spec=BeltProfileSpec(flange_radial_overhang=1.0),
        one_piece=False,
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
        profile="petg",
    )
    assert p_big_fl_1p.flange_radius == pytest.approx(p_big_fl_1p.tip_radius + 0.80)
    assert belt_for_pulleys(p_big_fl_1p, p_sm_fl, center_distance_mm=30.0).teeth == 35


def test_generic_drive_from_pulleys_zero_interference() -> None:
    # Default one_piece=True monolithic drive: exact 7.60 mm envelope, <= 45 deg
    # flanges, 3 assembly pieces, zero belt interference, and DBore compatibility.
    p_1p_a = TimingPulley(teeth=16, bore=5.0, profile="petg")
    p_1p_b = TimingPulley(
        teeth=24,
        bore=DBore(diameter=6.0, flat_offset=2.2),
        profile="petg",
    )
    assert p_1p_a.one_piece is True
    assert p_1p_a.solid.solid_count == 1
    assert p_1p_a.solid.bounding_box().zmin == pytest.approx(0.0, abs=1e-4)
    assert p_1p_a.solid.bounding_box().zmax == pytest.approx(7.60, abs=1e-4)
    assert p_1p_a.flange_radius == pytest.approx(p_1p_a.tip_radius + 0.80)
    assert p_1p_a.assembled_solid() is p_1p_a.solid
    with pytest.raises(ValueError, match="only valid for two-piece"):
        p_1p_a.assembled_halves()

    drive_1p = TimingBeltDrive.from_pulleys(p_1p_a, p_1p_b, center_distance_mm=48.0)
    assert len(drive_1p.assembly_pieces()) == 3
    assert math.isclose(drive_1p.layout.center_distance_mm, 48.0)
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
            spec=edge_spec,
            profile="petg",
        )
        assert p_1p_edge.solid.solid_count == 1
        assert p_1p_edge.solid.bounding_box().zmax == pytest.approx(7.60, abs=1e-4)

    # Positional profile argument still binds to profile (not one_piece)
    p_pos = TimingPulley(16, 4.0, 7.6, 5.0, 1.35, True, "fdm_standard")
    assert p_pos.one_piece is True
    assert p_pos._profile.name == "fdm_standard"

    # TimingBeltDrive.create() defaults to one_piece=True (3 pieces) and supports one_piece=False (5)
    drive_default_create = TimingBeltDrive.create(
        16, 24, center_distance_mm=48.0, profile="petg"
    )
    assert len(drive_default_create.assembly_pieces()) == 3

    # Optional two-piece drive (one_piece=False): 5 pieces, 0.0 seated interference on all 4 halves
    p_a = TimingPulley(teeth=16, bore=5.0, one_piece=False, profile="petg")
    p_b = TimingPulley(
        teeth=24, bore=DBore(diameter=6.0, flat_offset=2.2), one_piece=False, profile="petg"
    )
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
    assert len(
        TimingBeltDrive.create(
            16, 24, center_distance_mm=48.0, one_piece=False, profile="petg"
        ).assembly_pieces()
    ) == 5
