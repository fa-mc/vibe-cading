# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the reusable Lego 65414 diff coupler/cutter and TechnicDiffTimingPulley."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from vibe_cading.geometry import Solid
from vibe_cading.lego.belts import (
    TechnicBeltDrive,
    TechnicDiffTimingPulley,
    TechnicTimingPulley,
    technic_belt_for_pulleys,
)
from vibe_cading.lego.cutters import (
    Lego65414InterfaceSpec,
    TechnicDiff65414Coupler,
)
from vibe_cading.lego.technic_axle import TechnicAxle
from vibe_cading.mechanical.gears import SpurGear
from vibe_cading.print_settings import FitGrade, ToleranceProfile
from vibe_cading.protocols import CutterProtocol, PartProtocol

from tests.test_diff_pulley_42124 import _mock_65414_and_6589

_REPO_ROOT = Path(__file__).resolve().parent.parent


def test_lazy_instantiation_imports_zero_cad_kernels() -> None:
    """Instantiating TechnicDiff65414Coupler & TechnicDiffTimingPulley imports zero kernels."""
    code = (
        "import sys\n"
        "from vibe_cading.lego.cutters import TechnicDiff65414Coupler\n"
        "from vibe_cading.lego.belts import TechnicDiffTimingPulley\n"
        "c = TechnicDiff65414Coupler(profile='petg')\n"
        "d = TechnicDiffTimingPulley(teeth=24, profile='petg')\n"
        "leaked = [m for m in sys.modules if m == 'cadquery' or m.startswith('cadquery.') "
        "or m == 'build123d' or m.startswith('build123d.') or m == 'OCP' or m.startswith('OCP.')]\n"
        "assert not leaked, f'Leaked CAD kernels on init: {leaked}'\n"
        "assert c.min_outer_radius() > 12.0 and d.teeth == 24\n"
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


def test_coupler_protocol_and_monolithic_cutter() -> None:
    import build123d as bd

    coupler = TechnicDiff65414Coupler(profile="petg")
    assert isinstance(coupler, CutterProtocol)

    cutter = coupler.to_cutter()
    assert isinstance(cutter, Solid)
    assert cutter.solid_count == 1

    # Subtract monolithic cutter from a plain Ø30 x 7.80 mm cylinder blank
    align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
    blank = Solid.from_native(
        bd.Cylinder(radius=15.0, height=coupler.iface.total_width, align=align_min)
    )
    cut_ring = blank.cut(cutter)
    assert cut_ring.solid_count == 1

    housing, bevel_6589 = _mock_65414_and_6589()
    assert cut_ring.intersect(housing).volume < 1e-4
    assert cut_ring.intersect(bevel_6589).volume < 1e-4
    # Positive controls: rotating housing hits drive slots; pushing bevel collar hits hub floor
    assert cut_ring.intersect(housing.rotate("Z", 10.0)).volume > 10.0
    assert cut_ring.intersect(bevel_6589.translate((0.0, 0.0, 0.60))).volume > 10.0

    # Output cross-axle spins freely at all angles
    axle = TechnicAxle(studs=3).solid.translate((0.0, 0.0, -4.0))
    for deg in (0.0, 22.5, 45.0):
        assert cut_ring.intersect(axle.rotate("Z", deg)).volume < 1e-4


def test_coupler_adapts_generic_spur_gear_into_two_piece_diff_gear() -> None:
    """Prove TechnicDiff65414Coupler couples an arbitrary SpurGear (not just timing pulleys)."""
    coupler = TechnicDiff65414Coupler(profile="petg")
    gear = SpurGear(module=1.0, teeth=30, face_width=coupler.iface.total_width, bore=None)
    coupler.validate_outer_radius(gear.root_radius, label="SpurGear(30T)")

    part_a, part_b_print = coupler.couple_solid(gear.solid)
    part_b_asm = coupler.assemble_outer_half(part_b_print)

    assert part_a.solid_count == 1
    assert part_b_print.solid_count == 1
    assert part_a.bounding_box().zmax == pytest.approx(4.00, abs=1e-4)
    assert part_b_print.bounding_box().zmax == pytest.approx(5.00, abs=1e-4)
    assert part_b_asm.bounding_box().zmax == pytest.approx(7.80, abs=1e-4)

    # Zero seated interference + positive phase-key lock
    assert part_a.intersect(part_b_asm).volume < 1e-4
    assert part_a.intersect(part_b_asm.rotate("Z", 15.0)).volume > 5.0

    # Real LDraw 65414 + 6589 clearance + snap retention + torque lock
    housing, bevel_6589 = _mock_65414_and_6589()
    assert part_a.intersect(housing).volume < 1e-4
    assert part_b_asm.intersect(housing).volume < 1e-4
    assert part_a.intersect(bevel_6589).volume < 1e-4
    assert part_b_asm.intersect(bevel_6589).volume < 1e-4
    assert part_a.intersect(housing.translate((0.0, 0.0, -0.60))).volume > 1.0
    assert part_b_asm.intersect(housing.rotate("Z", 10.0)).volume > 10.0
    assert part_b_asm.intersect(bevel_6589.translate((0.0, 0.0, 0.60))).volume > 10.0


def test_diff_timing_pulley_lower_bound_and_general_tooth_counts() -> None:
    # Lower bound at default 4.0 mm pitch is 24T across all shipped profiles
    for pname in ("cnc", "resin_precise", "fdm_standard", "petg"):
        assert TechnicDiffTimingPulley.min_teeth(pitch=4.0, profile=pname) == 24

    # Below lower bound raises cleanly
    with pytest.raises(ValueError, match="teeth >= 24"):
        TechnicDiffTimingPulley(teeth=23, profile="petg")
    with pytest.raises(ValueError, match="teeth >= 24"):
        TechnicDiffTimingPulley(teeth=21, profile="petg")

    # Smaller pitch automatically enforces a higher tooth lower bound
    min_3m = TechnicDiffTimingPulley.min_teeth(pitch=3.0, profile="petg")
    assert min_3m >= 31
    with pytest.raises(ValueError, match=f"teeth >= {min_3m}"):
        TechnicDiffTimingPulley(teeth=min_3m - 1, pitch=3.0, profile="petg")

    # Loose custom profile raises lower bound above 24T
    loose_prof = ToleranceProfile(
        name="too_loose_test",
        free=FitGrade(radial=0.35, axial=0.20, slot=0.0),
        slip=FitGrade(radial=0.25, axial=0.20, slot=0.0),
        press=FitGrade(radial=0.06, axial=0.20, slot=0.0),
    )
    assert TechnicDiffTimingPulley.min_teeth(pitch=4.0, profile=loose_prof) > 24
    with pytest.raises(ValueError, match="teeth >="):
        TechnicDiffTimingPulley(teeth=24, profile=loose_prof)

    # Arbitrary tooth counts (including non-multiples of 3 like 25T, 28T) mate cleanly
    housing, bevel_6589 = _mock_65414_and_6589()
    for z in (24, 25, 28):
        diff = TechnicDiffTimingPulley(teeth=z, profile="petg")
        assert isinstance(diff, PartProtocol)
        pa, pb_asm = diff.assembled_halves()
        assert pa.solid_count == 1
        assert diff.outer_half.solid_count == 1
        assert pa.intersect(pb_asm).volume < 1e-4
        assert pa.intersect(pb_asm.rotate("Z", 15.0)).volume > 5.0
        assert pa.intersect(housing).volume < 1e-4
        assert pb_asm.intersect(housing).volume < 1e-4
        assert pb_asm.intersect(bevel_6589).volume < 1e-4

    # Invalid interface Z-order rejected cleanly
    with pytest.raises(ValueError, match="Interface Z datums"):
        Lego65414InterfaceSpec(split_z=2.0, web_seat_z=2.8)


def test_diff_timing_pulley_works_with_belt_and_drive_helpers() -> None:
    pinion = TechnicTimingPulley(teeth=16, bore="axle", profile="petg")
    diff24 = TechnicDiffTimingPulley(teeth=24, profile="petg")

    belt = technic_belt_for_pulleys(pinion, diff24, stud_distance=4.0)
    assert belt.teeth == 36
    assert belt.spec.belt_width == pytest.approx(5.60)

    drive = TechnicBeltDrive.from_pulleys(pinion, diff24, stud_distance=4.0)
    assert len(drive.assembly_pieces()) == 4
    p_a = drive.positioned_pulley_a()
    d_a, d_b = drive.positioned_pulley_b_halves()
    installed = drive.installed_belt_solid

    for part in (p_a, d_a, d_b):
        assert part.intersect(installed).volume < 1e-4
    # Positive controls
    assert p_a.rotate("Z", 180.0 / 16).intersect(installed).volume > 20.0
    assert d_a.rotate("Z", 180.0 / 24, origin=(32.0, 0.0, 0.0)).intersect(installed).volume > 10.0

    # Verify demo() builds valid single-solid pieces
    for solid, _name, _color in TechnicDiffTimingPulley.demo(profile="petg"):
        assert solid.solid_count == 1
