# SPDX-License-Identifier: Apache-2.0

"""Comprehensive tests for the LEGO Technic 42099 540/550 motor rear support.

Covers:
1. Monolithic geometry, exact installed & print-oriented bboxes, profile-derived
   bore diameters, and volume monotonicity across profiles.
2. Declared 42099 chassis keep-out envelope conformance checks with positive
   controls for every neighbor (Ø36.0 mm 540 motor can + top-entry drop-in
   sweep, ``p0280``, ``p0311``, ``p0262``, ``p0274/p0308``, ``p0273/p0305``,
   and ``Y = +11.9`` bay limit).
3. Flared ``+Y`` bay envelope (``|X| <= 19.6 mm``, ``Y <= +11.9 mm``) and 3D
   ``3.6 × 1.3 mm`` zip-tie kinematic retention test (0.000 mm³ seated clearance
   plus positive controls along uplift ``+Z``, axial ``±Y``, downward ``-Z``,
   and diagonal ``(±X, -Z)`` captive-post escape paths).
4. All 6 LEGO Technic pin holes (real 2L side pins + LEGO ``32002`` 3/4 floor
   pins with shifted positive controls), ``SolidProbe`` wall-thickness checks
   across ``bambu_p1s__petg``-equivalent, ``petg``, and ``fdm_standard``, and
   ``floor_pin_depth=0.0`` omission.
5. Automated DfAM (``run_dfam_check``) on full ``print_solid()`` (including
   documented C3 bounds and ``bed_chamfer=0.0`` comparison) and isolated flared
   ``+Y`` bay, plus empirical B-Rep anchor-wedge root section-modulus
   (``check_cross_sections`` along ``Z_print``) interlayer bending verification
   and ``SC5`` load-axis checks.
6. ``ManufacturingIntentProtocol`` (``print_oriented=False|True``), bed-ready
   ``.3mf`` round-trip with embedded ``Metadata/source.step`` SHA verification,
   parameter validation guards, and ``demo()``.
"""

from __future__ import annotations

import hashlib
import math
import zipfile
from pathlib import Path

import pytest

from parts.lego_42099 import Motor540RearSupport
from parts.lego_42099.motor_540_rear_support import (
    BAY_HALF_WIDTH,
    BAY_MAX_Y,
    DROP_LEG_BOTTOM_Z,
    HALF_THICKNESS,
    HALF_WIDTH,
    MOTOR_540_DIAMETER,
    SADDLE_FLOOR_Z,
    SADDLE_TOP_Z,
)
from tests._geom_probe import SolidProbe, is_valid_solid
from vibe_cading._b123d_utils import require_build123d
from vibe_cading.design.intent import (
    THREEMF_SOURCE_STEP_PATH,
    extract_intent_from_3mf,
)
from vibe_cading.design.protocol import ManufacturingIntentProtocol
from vibe_cading.geometry import Solid
from vibe_cading.print_settings import FitGrade, ToleranceProfile
from vibe_cading.protocols import PartProtocol
from vibe_cading.tools.dfam_check import check_wall_thickness, run_dfam_check
from vibe_cading.tools.structural_check import (
    check_cross_sections,
    run_structural_check,
)


def _bambu_p1s_petg_profile() -> ToleranceProfile:
    """Deterministic copy of the user's calibrated ``bambu_p1s__petg`` profile for CI."""
    return ToleranceProfile(
        name="bambu_p1s__petg_test",
        process="fdm",
        free=FitGrade(radial=0.15, axial=0.20, slot=0.0),
        slip=FitGrade(radial=0.08, axial=0.20, slot=0.1125),
        press=FitGrade(radial=0.04, axial=0.20, slot=0.0),
    )


def _overlap_vol(a: Solid, b: Solid) -> float:
    inter = a.intersect(b)
    return inter.volume if inter.solid_count > 0 else 0.0


def _box_between(
    bd,
    xmin: float,
    xmax: float,
    ymin: float,
    ymax: float,
    zmin: float,
    zmax: float,
) -> Solid:
    return Solid.from_native(
        bd.Pos(xmin, ymin, zmin)
        * bd.Box(
            xmax - xmin,
            ymax - ymin,
            zmax - zmin,
            align=(bd.Align.MIN, bd.Align.MIN, bd.Align.MIN),
        )
    )


def _mock_2l_pin_x(bd) -> Solid:
    """Standard 16 mm LEGO 2L Technic pin oriented along X (centered at X = 0)."""
    align_c = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.CENTER)
    barrel = Solid.from_native(
        bd.Cylinder(radius=2.4, height=16.0, align=align_c)
    ).rotate("Y", 90.0)
    flange = Solid.from_native(
        bd.Cylinder(radius=3.0, height=1.8, align=align_c)
    ).rotate("Y", 90.0)
    return barrel.union(flange)


def _mock_32002_pin_z(bd) -> Solid:
    """LEGO 32002 3/4 pin oriented along Z: short 4 mm end in +Z, long 8 mm end in -Z.

    Seating flange sits at ``Z = 0`` (extending ``+0.9 mm`` into the bracket's
    1.0 mm counterbore and ``-0.9 mm`` into ``p0262``).
    """
    align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
    barrel = Solid.from_native(
        bd.Pos(0.0, 0.0, -8.0) * bd.Cylinder(radius=2.4, height=12.0, align=align_min)
    )
    flange = Solid.from_native(
        bd.Pos(0.0, 0.0, -0.9) * bd.Cylinder(radius=3.0, height=1.8, align=align_min)
    )
    return barrel.union(flange)


def _mock_zip_tie_loop(bd, *, y_lo: float = 4.2, y_hi: float = 7.8, thick: float = 1.3) -> Solid:
    """3D solid of a taut ``3.6 × 1.3 mm`` zip tie wrapped around the motor & through the tunnels.

    Path in XZ:
    - Top semicircle hugging the ``Ø36.0 mm`` motor can (``R ∈ [18.0, 18.0 + thick]``, ``Z >= 0``),
    - Vertical side runs hugging ``|X| ∈ [18.0, 18.0 + thick]`` down to ``Z = -10.5``,
    - Diagonal segments threading cleanly through both captive tunnels (``|X| - Z ∈ [30.7, 32.0]``),
    - Straight horizontal under-pass at 6 o'clock (``Z ∈ [-19.6, -18.3]``).
    """
    r_in = MOTOR_540_DIAMETER / 2.0  # 18.0 mm
    r_out = r_in + thick             # 19.3 mm (strictly < 19.6 mm bay limit!)

    # Build closed loop in XZ as outer polygon/arc minus inner polygon/arc.
    z_side_bot = -10.5
    z_under_top = -18.3
    z_under_bot = z_under_top - thick  # -19.6 mm (clears p0262 at -20.0 mm!)

    # Diagonal centerlines passing cleanly through the 2.26 mm wide tunnel (|X|-Z in [29.8, 33.0])
    # Inner path passes through (15.1, -15.1) -> |X|-Z = 30.2 -> wait, keep margin to both walls:
    # Inner wall at |X|-Z = 29.804, outer wall at |X|-Z = 33.000 -> center at 31.402.
    # For thick = 1.3 mm, Δ(|X|-Z) = 1.3 * sqrt(2) = 1.838 -> [30.48, 32.32], ≥ 0.67 mm clearance/side!
    c_in = 30.48
    c_out = 32.32

    x_in_bot = c_in + z_under_top     # 12.18
    x_out_bot = c_out + z_under_bot   # 12.72
    z_in_side = r_in - c_in           # -12.48
    z_out_side = r_out - c_out        # -13.02

    with bd.BuildSketch(bd.Plane.XZ) as outer_sk:
        with bd.BuildLine():
            bd.ThreePointArc((-r_out, 0.0), (0.0, r_out), (r_out, 0.0))
            bd.Line((r_out, 0.0), (r_out, z_out_side))
            bd.Line((r_out, z_out_side), (x_out_bot, z_under_bot))
            bd.Line((x_out_bot, z_under_bot), (-x_out_bot, z_under_bot))
            bd.Line((-x_out_bot, z_under_bot), (-r_out, z_out_side))
            bd.Line((-r_out, z_out_side), (-r_out, 0.0))
        bd.make_face()

    with bd.BuildSketch(bd.Plane.XZ) as inner_sk:
        with bd.BuildLine():
            bd.ThreePointArc((-r_in, 0.0), (0.0, r_in), (r_in, 0.0))
            bd.Line((r_in, 0.0), (r_in, min(z_side_bot, z_in_side)))
            bd.Line((r_in, min(z_side_bot, z_in_side)), (x_in_bot, z_under_top))
            bd.Line((x_in_bot, z_under_top), (-x_in_bot, z_under_top))
            bd.Line((-x_in_bot, z_under_top), (-r_in, min(z_side_bot, z_in_side)))
            bd.Line((-r_in, min(z_side_bot, z_in_side)), (-r_in, 0.0))
        bd.make_face()

    loop_face = outer_sk.sketch.face() - inner_sk.sketch.face()
    return Solid.from_native(
        bd.extrude(
            loop_face.moved(bd.Location((0.0, y_lo, 0.0))),
            dir=(0.0, 1.0, 0.0),
            amount=y_hi - y_lo,
        )
    )


# ── 1. Geometry, bboxes, profile-derived bore & volume monotonicity ──────────


@pytest.mark.parametrize(
    ("profile", "expected_bore_dia"),
    [
        (_bambu_p1s_petg_profile(), 36.30),
        ("fdm_standard", 36.30),
        ("petg", 36.40),
    ],
)
def test_geometry_bboxes_and_walls_across_profiles(
    profile: ToleranceProfile | str,
    expected_bore_dia: float,
) -> None:
    """Single valid solid with exact installed & print bboxes and required walls."""
    sup = Motor540RearSupport(profile=profile)
    assert isinstance(sup, PartProtocol)
    assert isinstance(sup, ManufacturingIntentProtocol)

    s = sup.solid
    p = sup.print_solid()
    assert s.solid_count == 1 and is_valid_solid(s)
    assert p.solid_count == 1 and is_valid_solid(p)
    assert p.volume == pytest.approx(s.volume, rel=1e-6)
    assert sup.bore_diameter == pytest.approx(expected_bore_dia, abs=1e-6)

    # Installed frame bbox
    bb_s = s.bounding_box()
    assert bb_s.xmin == pytest.approx(-HALF_WIDTH, abs=1e-3)
    assert bb_s.xmax == pytest.approx(HALF_WIDTH, abs=1e-3)
    assert bb_s.ymin == pytest.approx(-HALF_THICKNESS, abs=1e-3)
    assert bb_s.ymax == pytest.approx(sup.y_bay_end, abs=1e-3)
    assert bb_s.ymax <= BAY_MAX_Y + 1e-6
    assert bb_s.zmin == pytest.approx(DROP_LEG_BOTTOM_Z, abs=1e-3)
    assert bb_s.zmax == pytest.approx(SADDLE_TOP_Z, abs=1e-3)

    # Print frame bbox: Y = -3.9 sits on Z_print = 0.0, +Y points along +Z_print
    bb_p = p.bounding_box()
    assert bb_p.xmin == pytest.approx(-HALF_WIDTH, abs=1e-3)
    assert bb_p.xmax == pytest.approx(HALF_WIDTH, abs=1e-3)
    assert bb_p.ymin == pytest.approx(-SADDLE_TOP_Z, abs=1e-3)
    assert bb_p.ymax == pytest.approx(-DROP_LEG_BOTTOM_Z, abs=1e-3)
    assert bb_p.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb_p.zmax == pytest.approx(sup.total_axial_length, abs=1e-3)

    # Minimum solid wall guarantees across all three profiles
    assert sup.floor_wall_thickness >= 1.80 - 1e-6
    assert sup.side_top_wall_thickness >= 1.70 - 1e-6
    assert sup.floor_pin_wall_thickness is not None
    assert sup.floor_pin_wall_thickness >= 2.20 - 1e-6
    assert sup.min_wedge_wall_thickness >= 1.70 - 1e-6

    # Direct B-Rep SolidProbe measurements verifying walls empirically
    sp = SolidProbe(s)
    # 6-o'clock saddle floor along -Z at (X=0, Y=0)
    floor_ivs = sp.ray_intervals((0.0, 0.0, 0.0), (0.0, 0.0, -1.0), 0.0, 25.0)
    assert floor_ivs[0][0] == pytest.approx(sup.bore_radius, abs=2e-3)
    assert floor_ivs[0][1] == pytest.approx(abs(SADDLE_FLOOR_Z), abs=2e-3)
    assert (floor_ivs[0][1] - floor_ivs[0][0]) >= 1.80 - 2e-3

    # Upper vertical U-cradle wall to side_right_top blind hole floor at literal (Y=0, Z=+8.0)
    side_ivs = sp.ray_intervals((0.0, 0.0, 8.0), (1.0, 0.0, 0.0), 0.0, 30.0)
    assert side_ivs[0][0] == pytest.approx(sup.bore_radius, abs=2e-3)
    assert side_ivs[0][1] == pytest.approx(20.0, abs=2e-3)
    assert (side_ivs[0][1] - side_ivs[0][0]) >= 1.70 - 2e-3

    # Blind floor pin stop at literal X=+16.0, Z=-15.5 and solid wall diagonally to bore
    assert not sp.contains((16.0, 0.0, -16.0)), "floor_right bore must be open at Z=-16.0"
    assert sp.contains((16.0, 0.0, -15.0)), "floor_right must stop blind at Z=-15.5"
    # Ray from origin through blind hole inner top corner (16 - r_pin, 0, -15.5)
    r_pin = 2.4 + sup.profile.slip.radial
    dx, dz = 16.0 - r_pin, -20.0 + sup.floor_pin_depth
    d_norm = math.hypot(dx, dz)
    diag_ivs = sp.ray_intervals((0.0, 0.0, 0.0), (dx / d_norm, 0.0, dz / d_norm), 0.0, 28.0)
    assert diag_ivs[0][0] == pytest.approx(sup.bore_radius, abs=2e-3)
    assert diag_ivs[0][1] == pytest.approx(d_norm, abs=2e-2)
    assert (diag_ivs[0][1] - diag_ivs[0][0]) >= 2.20 - 2e-2


def test_profile_volume_monotonicity() -> None:
    """Looser profiles widen motor & pin bores monotonically (smaller solid volume)."""
    v_petg = Motor540RearSupport(profile="petg").solid.volume
    v_bambu = Motor540RearSupport(profile=_bambu_p1s_petg_profile()).solid.volume
    v_std = Motor540RearSupport(profile="fdm_standard").solid.volume
    v_resin = Motor540RearSupport(profile="resin_precise").solid.volume
    assert v_petg < v_bambu < v_std < v_resin


# ── 2. Declared 42099 chassis keep-out envelope conformance + controls ───────


def test_42099_chassis_keepouts_and_top_entry_drop_in() -> None:
    """Zero interference with Ø36.0 motor & declared 42099 envelope boxes; shifted controls collide."""
    bd = require_build123d("test_42099_keepouts")
    sup = Motor540RearSupport(profile=_bambu_p1s_petg_profile())
    solid = sup.solid

    # 1. Nominal Ø36.0 mm 540 motor can (seated & full top-entry drop-in sweep along +Z)
    motor_nom = Solid.from_native(
        bd.Pos(0.0, -35.0, 0.0)
        * bd.Rot(-90.0, 0.0, 0.0)
        * bd.Cylinder(
            radius=MOTOR_540_DIAMETER / 2.0,
            height=60.0,
            align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
        )
    )
    for dz in (0.0, 4.0, 10.0, 18.0, 30.0):
        assert _overlap_vol(solid, motor_nom.translate((0.0, 0.0, dz))) < 1e-4, (
            f"Nominal 540 motor collided during top-entry drop-in at dz={dz}"
        )
    # Positive control: shifted +0.5 mm laterally or -0.5 mm down collides with U-cradle
    assert _overlap_vol(solid, motor_nom.translate((0.5, 0.0, 0.0))) > 5.0
    assert _overlap_vol(solid, motor_nom.translate((0.0, 0.0, -0.5))) > 5.0

    # 2. p0280 (left chassis frame, X <= -28.0) + positive control
    p0280 = _box_between(bd, -36.0, -28.0, -20.0, 20.0, -28.0, 12.0)
    assert _overlap_vol(solid, p0280) < 1e-4
    assert _overlap_vol(solid, p0280.translate((0.5, 0.0, 0.0))) > 10.0

    # 3. p0311 (right chassis frame, X >= +28.0) + positive control
    p0311 = _box_between(bd, 28.0, 36.0, -20.0, 20.0, -28.0, 12.0)
    assert _overlap_vol(solid, p0311) < 1e-4
    assert _overlap_vol(solid, p0311.translate((-0.5, 0.0, 0.0))) > 10.0

    # 4. p0262 (floor frame, X ∈ [-20.0, +20.0], Z <= -20.0) + 2-axis positive controls
    p0262 = _box_between(bd, -20.0, 20.0, -20.0, 20.0, -28.0, -20.0)
    assert _overlap_vol(solid, p0262) < 1e-4
    assert _overlap_vol(solid, p0262.translate((0.0, 0.0, 0.5))) > 10.0
    assert _overlap_vol(solid, p0262.translate((0.5, 0.0, 0.0))) > 5.0

    # 5. p0274 / p0308 (front chassis structure, Y <= -4.39) + positive control
    p0274_0308 = _box_between(bd, -28.0, 28.0, -20.0, -4.39, -28.0, 12.0)
    assert _overlap_vol(solid, p0274_0308) < 1e-4
    assert _overlap_vol(solid, p0274_0308.translate((0.0, 0.8, 0.0))) > 10.0

    # 6. p0273 / p0305 (rear outer walls, |X| >= 20.0, Y >= +4.41) + 2-axis positive controls
    p0273 = _box_between(bd, -28.0, -20.0, 4.41, 20.0, -28.0, 12.0)
    p0305 = _box_between(bd, 20.0, 28.0, 4.41, 20.0, -28.0, 12.0)
    for beam, inward_dx in ((p0273, 0.8), (p0305, -0.8)):
        assert _overlap_vol(solid, beam) < 1e-4
        assert _overlap_vol(solid, beam.translate((0.0, -0.8, 0.0))) > 10.0
        assert _overlap_vol(solid, beam.translate((inward_dx, 0.0, 0.0))) > 5.0

    # 7. Rear bay axial stop (Y >= +11.9) + positive control
    rear_stop = _box_between(bd, -28.0, 28.0, BAY_MAX_Y, 22.0, -28.0, 12.0)
    assert _overlap_vol(solid, rear_stop) < 1e-4
    assert _overlap_vol(solid, rear_stop.translate((0.0, -1.5, 0.0))) > 5.0


# ── 3. Flared +Y bay clearance & zip-tie kinematic retention ─────────────────


def test_flared_bay_envelope_and_zip_tie_kinematics() -> None:
    """Flared bay stays strictly |X| <= 19.6, Y <= 11.9; 3.6 mm zip tie seats and locks."""
    bd = require_build123d("test_zip_tie_kinematics")
    sup = Motor540RearSupport(profile=_bambu_p1s_petg_profile())
    solid = sup.solid

    # Isolate all geometry strictly behind Y = +3.9 mm
    rear_clip = _box_between(bd, -40.0, 40.0, HALF_THICKNESS + 0.01, 25.0, -40.0, 25.0)
    rear_only = solid.intersect(rear_clip)
    assert rear_only.volume > 100.0
    bb_r = rear_only.bounding_box()
    assert bb_r.xmin >= -BAY_HALF_WIDTH - 1e-4
    assert bb_r.xmax <= BAY_HALF_WIDTH + 1e-4
    assert bb_r.zmin >= SADDLE_FLOOR_Z - 1e-4
    assert bb_r.ymax <= BAY_MAX_Y + 1e-4

    # 3D mock 3.6 x 1.3 mm zip tie seated cleanly with zero clash against bracket, motor & chassis
    zip_tie = _mock_zip_tie_loop(bd)
    bb_z = zip_tie.bounding_box()
    assert bb_z.xmin >= -BAY_HALF_WIDTH and bb_z.xmax <= BAY_HALF_WIDTH

    motor_nom = Solid.from_native(
        bd.Pos(0.0, -35.0, 0.0)
        * bd.Rot(-90.0, 0.0, 0.0)
        * bd.Cylinder(
            radius=MOTOR_540_DIAMETER / 2.0,
            height=60.0,
            align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
        )
    )
    p0262 = _box_between(bd, -20.0, 20.0, -20.0, 20.0, -28.0, -20.0)
    p0273 = _box_between(bd, -28.0, -20.0, 4.41, 20.0, -28.0, 12.0)
    p0305 = _box_between(bd, 20.0, 28.0, 4.41, 20.0, -28.0, 12.0)

    assert _overlap_vol(solid, zip_tie) < 1e-4, "Seated 3.6x1.3 mm zip tie collided with bracket"
    assert _overlap_vol(motor_nom, zip_tie) < 1e-4
    assert _overlap_vol(p0262, zip_tie) < 1e-4
    assert _overlap_vol(p0273, zip_tie) < 1e-4
    assert _overlap_vol(p0305, zip_tie) < 1e-4

    # Kinematic retention positive controls:
    # - Upward jump lift (+Z) hits inner lower-corner cradle wedges
    assert _overlap_vol(solid, zip_tie.translate((0.0, 0.0, 3.0))) > 5.0
    # - Rearward slip (+Y) hits 45-deg rear retention lip & closed tunnel roofs
    assert _overlap_vol(solid, zip_tie.translate((0.0, 3.0, 0.0))) > 5.0
    # - Forward slip (-Y) hits main bracket back face at Y = +3.9
    assert _overlap_vol(solid, zip_tie.translate((0.0, -3.0, 0.0))) > 5.0
    # - Downward escape (-Z) hits captive outer corner posts
    assert _overlap_vol(solid, zip_tie.translate((0.0, 0.0, -2.5))) > 3.0
    # - Diagonal outward-downward escape (±X, -Z) hits captive outer corner posts
    assert _overlap_vol(solid, zip_tie.translate((1.5, 0.0, -1.5))) > 5.0
    assert _overlap_vol(solid, zip_tie.translate((-1.5, 0.0, -1.5))) > 5.0


# ── 4. All 6 LEGO Technic pin holes & floor_pin_depth=0.0 variant ────────────


def test_all_six_technic_pin_holes_and_optional_floor_omission() -> None:
    """All 4 side 2L pins and 2 floor 32002 3/4 pins seat cleanly; shifted controls collide."""
    bd = require_build123d("test_technic_pins")
    prof = _bambu_p1s_petg_profile()
    solid = Motor540RearSupport(profile=prof).solid

    # 4 side pins at literal 42099 grid coordinates X = ±28.0, Z = +8.0 / -24.0
    # (independent literals so a drifted module constant fails this test)
    pin_2l = _mock_2l_pin_x(bd)
    for sign in (-1.0, 1.0):
        for z_pos in (8.0, -24.0):
            seated = pin_2l.translate((sign * 28.0, 0.0, z_pos))
            shifted = pin_2l.translate((sign * 28.0, 0.0, z_pos + 0.6))
            assert _overlap_vol(solid, seated) < 1e-4, f"Side pin clash at ({sign * 28}, {z_pos})"
            assert _overlap_vol(solid, shifted) > 1.0, f"Positive control failed at ({sign * 28}, {z_pos})"

    # 2 floor 32002 3/4 pins at literal (±16.0, 0.0, -20.0)
    pin_32002 = _mock_32002_pin_z(bd)
    for sign in (-1.0, 1.0):
        seated = pin_32002.translate((sign * 16.0, 0.0, -20.0))
        shifted = pin_32002.translate((sign * 16.0 + 0.6, 0.0, -20.0))
        assert _overlap_vol(solid, seated) < 1e-4, f"Floor 32002 pin clash at X={sign * 16.0}"
        assert _overlap_vol(solid, shifted) > 1.0, f"Floor pin positive control failed at X={sign * 16.0}"

    # floor_pin_depth=0.0 cleanly omits both floor holes while preserving all 4 side holes
    sup_no_floor = Motor540RearSupport(floor_pin_depth=0.0, profile=prof)
    assert sup_no_floor.floor_pin_wall_thickness is None
    s0 = sup_no_floor.solid
    assert s0.solid_count == 1 and is_valid_solid(s0)
    assert s0.volume > solid.volume + 100.0
    sp0 = SolidProbe(s0)
    for sign in (-1.0, 1.0):
        assert sp0.contains((sign * 16.0, 0.0, -18.0)), "Floor hole should be solid when depth=0.0"
        for z_pos in (8.0, -24.0):
            seated = pin_2l.translate((sign * 28.0, 0.0, z_pos))
            assert _overlap_vol(s0, seated) < 1e-4


# ── 5. Automated DfAM & structural verification ──────────────────────────────


@pytest.mark.parametrize(
    "profile",
    [_bambu_p1s_petg_profile(), "petg", "fdm_standard"],
)
def test_dfam_and_structural_margins_across_profiles(profile: ToleranceProfile | str) -> None:
    """Verify full-part & flared-bay DfAM, accepted C3 bounds, and wedge Z-bending modulus."""
    bd = require_build123d("test_dfam_42099")
    sup = Motor540RearSupport(profile=profile)
    p = sup.print_solid()

    # Full-part DfAM: topology, zero non-cylinder C1, zero C2 bridges, C3b, C4 grid, C5 islands.
    # C3 is checked explicitly below against the documented accepted LEGO counterbore / B1
    # chamfer minimums so any unexpected wall/floor regression fails loudly.
    rep = run_dfam_check(p, checks=["topology", "c1", "c2", "c3", "c3b", "c4", "c5"])["checks"]
    assert rep["topology"]["ok"] and rep["topology"]["solids"] == 1
    assert [r for r in rep["c1"]["regions"] if r["type"] != "CYLINDER"] == []
    assert rep["c1"]["horizontal_ceiling_area_mm2"] == pytest.approx(0.0, abs=1e-6)
    assert rep["c2"]["ok"] and rep["c2"]["failed_count"] == 0
    assert rep["c3b"]["ok"]
    assert rep["c4"]["ok"] and rep["c4"]["off_grid_heights_mm"] == []
    assert rep["c5"]["ok"] and rep["c5"]["islands_z"] == []

    # Documented accepted full-part C3 minimums (front B1 chamfer on Ø6.2 counterbore rims
    # gives >= 0.52 mm floor; R=0.6 outer corner fillet grazing gives >= 0.64 mm wall).
    c3_min = rep["c3"]["min_by_kind"]
    assert c3_min["floor"] >= 0.50
    assert c3_min["wall"] >= 0.60
    assert c3_min["pin"] >= 0.95

    # Isolated flared +Y bay (Z_print >= 7.8 mm) passes ALL DfAM checks including C3
    bay_clip = _box_between(bd, -30.0, 30.0, -30.0, 30.0, 2.0 * HALF_THICKNESS, 30.0)
    bay_only = p.intersect(bay_clip).translate((0.0, 0.0, -2.0 * HALF_THICKNESS))
    bay_rep = run_dfam_check(bay_only, checks=["c1", "c2", "c3", "c3b", "c4", "c5"])
    assert bay_rep["ok"], f"Flared +Y bay failed DfAM under {profile}: {bay_rep}"
    assert bay_rep["checks"]["c1"]["total_area_mm2"] == pytest.approx(0.0, abs=1e-6)
    assert bay_rep["checks"]["c3"]["fail_count"] == 0

    # Empirical B-Rep section-modulus check on one cantilevered lower-corner anchor wedge
    # at its Z_print = 7.8 root (resisting secondary interlayer Z-bending from zip-tie uplift).
    # Clip strictly to the inner wedge (X >= 0, X + Y_print <= 31.4 tunnel midline, Z ∈ [7.8, 12.0]).
    tri = bd.Face(
        bd.Wire.make_polygon(
            [(0.0, 0.0, 2.0 * HALF_THICKNESS), (31.4, 0.0, 2.0 * HALF_THICKNESS), (0.0, 31.4, 2.0 * HALF_THICKNESS)],
            close=True,
        )
    )
    wedge = p.intersect(Solid.from_native(bd.extrude(tri, amount=sup.zip_tie_width)))
    assert wedge.solid_count == 1
    sc_z = check_cross_sections(wedge, axis="Z", step=1.0)
    root_st = min(sc_z["stations"], key=lambda st: abs(st["s_mm"] - (2.0 * HALF_THICKNESS + 0.04)))
    assert root_st["area_mm2"] >= 33.0
    assert root_st["z_min_mm3"] >= 13.5  # governing 45-deg radial principal axis
    # Standalone conservative margin (ignoring rear-lip portal tie):
    # At each 90-deg corner wrap, leg tension T exerts radial resultant R = sqrt(2) * T
    # along the weak principal axis Z_min at arm L = 2.1 mm; total uplift F = 2 * T = sqrt(2) * R.
    # With sigma_z = 15 MPa, SF = 3.0, K_t = 2.5:
    arm_mm = sup.zip_tie_width / 2.0
    r_notched_n = (15.0 / (3.0 * 2.5)) * root_st["z_min_mm3"] / arm_mm
    t_notched_n = r_notched_n / math.sqrt(2.0)
    f_uplift_notched_n = 2.0 * t_notched_n
    assert t_notched_n >= 9.0
    assert f_uplift_notched_n >= 18.0

    # SC5 consistency check on declared intent load axes (note: SC5 verifies the primary
    # bending load axis lies in XY; clamp_preload is Z-exempt in SC5 and its interlayer
    # bending capacity is verified directly by the wedge-root section-modulus check above).
    sc = run_structural_check(
        p,
        checks=["sc5"],
        manufacturing_intent=sup.manufacturing_intent(print_oriented=True),
    )
    assert sc["checks"]["sc5"]["ok"]


def test_bed_chamfer_zero_restores_full_counterbore_floor_rim() -> None:
    """Setting bed_chamfer=0.0 restores the full 0.80 mm LEGO counterbore floor rim in C3."""
    sup_no_ch = Motor540RearSupport(bed_chamfer=0.0, profile="fdm_standard")
    c3 = check_wall_thickness(sup_no_ch.print_solid())
    assert c3["min_by_kind"]["floor"] >= 0.78


# ── 6. ManufacturingIntent, 3MF round-trip, validation & demo() ──────────────


def test_manufacturing_intent_and_print_3mf_roundtrip(tmp_path: Path) -> None:
    """Both installed and print-oriented intents validate; exported 3MF embeds intent & STEP."""
    prof = _bambu_p1s_petg_profile()
    sup = Motor540RearSupport(profile=prof)

    intent_inst = sup.manufacturing_intent(print_oriented=False)
    intent_print = sup.manufacturing_intent(print_oriented=True)

    for intent, expected_up in (
        (intent_inst, (0.0, 1.0, 0.0)),
        (intent_print, (0.0, 0.0, 1.0)),
    ):
        assert intent.orientation is not None
        assert intent.orientation.allow_auto_reorient is False
        assert intent.orientation.adhesion_hint == "none"
        assert intent.orientation.candidates[0].up_axis == expected_up
        assert intent.tolerances is not None
        assert intent.tolerances.baked_in is True
        assert intent.tolerances.elephant_foot_relief_modeled is True
        assert intent.structural is not None
        assert intent.structural.min_wall_loops == 4
        assert intent.structural.min_infill_pct == pytest.approx(30.0)
        assert "gyroid" in intent.structural.preferred_infill_patterns
        assert intent.slicing_hints is not None
        assert intent.slicing_hints.wall_order == "inner_outer"
        assert intent.slicing_hints.scarf_seam == "forbid"
        assert intent.slicing_hints.seam_policy == "aligned"
        assert len(intent.features) == 9  # 1 U-cradle + 6 pins + 2 zip-tie channels

    # Print bbox matches print_solid()
    bb_p = sup.print_solid().bounding_box()
    assert intent_print.geometry_ref is not None
    assert intent_print.geometry_ref.bbox_min_mm[2] == pytest.approx(bb_p.zmin, abs=1e-4)
    assert intent_print.geometry_ref.bbox_max_mm[2] == pytest.approx(bb_p.zmax, abs=1e-4)

    # Disabling floor pins & bed chamfer updates metadata truthfully
    sup_plain = Motor540RearSupport(floor_pin_depth=0.0, bed_chamfer=0.0, profile=prof)
    intent_plain = sup_plain.manufacturing_intent(print_oriented=True)
    assert intent_plain.tolerances is not None
    assert intent_plain.tolerances.elephant_foot_relief_modeled is False
    assert len(intent_plain.features) == 7

    # Bed-ready 3MF export round-trip with embedded STEP + SHA-256 verification
    out_3mf = tmp_path / "motor_540_rear_support_print.3mf"
    sup.export_print_3mf(out_3mf, embed_step=True)
    assert out_3mf.exists()

    embedded = extract_intent_from_3mf(out_3mf)
    assert embedded is not None
    assert embedded.orientation is not None
    assert embedded.orientation.allow_auto_reorient is False
    assert embedded.orientation.adhesion_hint == "none"
    assert embedded.orientation.candidates[0].up_axis == (0.0, 0.0, 1.0)
    assert embedded.structural is not None
    assert embedded.structural.min_wall_loops == 4
    assert embedded.structural.min_infill_pct == pytest.approx(30.0)
    assert embedded.slicing_hints is not None
    assert embedded.slicing_hints.wall_order == "inner_outer"
    assert embedded.slicing_hints.scarf_seam == "forbid"
    assert embedded.geometry_ref is not None
    assert embedded.geometry_ref.source_sha256 is not None

    with zipfile.ZipFile(out_3mf, "r") as zf:
        step_bytes = zf.read(THREEMF_SOURCE_STEP_PATH)
    assert hashlib.sha256(step_bytes).hexdigest() == embedded.geometry_ref.source_sha256


def test_parameter_validation_and_demo() -> None:
    """Invalid parameters raise ValueError; demo() returns valid single-solid pieces."""
    with pytest.raises(ValueError, match="finite"):
        Motor540RearSupport(motor_diameter=float("nan"), profile="fdm_standard")
    with pytest.raises(ValueError, match="finite"):
        Motor540RearSupport(floor_pin_depth=True, profile="fdm_standard")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="motor_diameter"):
        Motor540RearSupport(motor_diameter=18.0, profile="fdm_standard")
    with pytest.raises(ValueError, match="floor wall"):
        Motor540RearSupport(motor_diameter=37.5, profile="fdm_standard")
    with pytest.raises(ValueError, match="floor_pin_depth"):
        Motor540RearSupport(floor_pin_depth=-1.0, profile="fdm_standard")
    with pytest.raises(ValueError, match="floor_pin_depth"):
        Motor540RearSupport(floor_pin_depth=0.8, profile="fdm_standard")
    with pytest.raises(ValueError, match="floor_pin_depth"):
        Motor540RearSupport(floor_pin_depth=8.0, profile="fdm_standard")
    with pytest.raises(ValueError, match="zip_tie_width"):
        Motor540RearSupport(zip_tie_width=1.0, profile="fdm_standard")
    with pytest.raises(ValueError, match="bay limit"):
        Motor540RearSupport(zip_tie_width=6.0, profile="fdm_standard")
    with pytest.raises(ValueError, match="zip_tie_depth"):
        Motor540RearSupport(zip_tie_depth=0.5, profile="fdm_standard")
    with pytest.raises(ValueError, match="bed_chamfer"):
        Motor540RearSupport(bed_chamfer=0.8, profile="fdm_standard")
    with pytest.raises(ValueError, match="pin_fit"):
        Motor540RearSupport(pin_fit="loose", profile="fdm_standard")

    pieces = Motor540RearSupport.demo(profile="fdm_standard")
    assert len(pieces) == 2
    assert all(isinstance(s, Solid) and s.solid_count == 1 for s, _, _ in pieces)
