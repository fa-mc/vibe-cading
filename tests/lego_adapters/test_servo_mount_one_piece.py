# SPDX-License-Identifier: Apache-2.0

"""Comprehensive tests for the 1-piece, glue-free SG90/A370 LEGO Technic servo mount.

Covers:
1. Single-solid manifold validity, ``PartProtocol`` conformance, exact print-frame
   (``.solid``) and assembled-frame (``.assembled_solid()``) bounding boxes,
   parameter validation guards (including screw/slope containment), and
   ``profile`` propagation across ``fdm_standard``, ``petg``, and ``resin_precise``.
2. Exact geometry verification: ruled ``<= 45 deg`` rear buttress profile from
   ``(Y = 6.4, Z = 17.4)`` down to the ``R = 9.5 mm`` curved rear tail at
   ``(Y = 16.8, Z = 6.0)``, ``1.00 mm`` spring ceiling (``Z = 20.20 -> 21.20 mm``)
   + ``R = 3.75 mm`` top exit bore, all 4 top Technic pin holes + 4 top axle
   holes (``Z = 13.2 -> 21.2 mm``), 2 side Technic pin holes per X side
   (``Z = 9.2 mm``, 1 stud deep, outer counterbore only), and both front
   (``Y = -14.3, depth = 9.0``) & rear (``Y = +13.5, depth = 6.0``) countersunk
   servo-tab screw holes at ``Z = 0.0``.
3. Automated DfAM-FDM verification (``run_dfam_check`` on print-ready ``.solid``)
   across ``fdm_standard`` and ``petg`` with a positive control on a synthetic
   stepped cantilever block proving C2 catches cantilevered steps:
   ``topology.ok == True``, **``0.000 mm^2``** non-cylinder C1 overhangs (the 4
   horizontal side-wall pin holes are plain round LEGO Technic holes, accepted
   under OH3 as ``<= 6.2 mm`` circular bores), **``0``** failed C2 ceilings
   across all 8 horizontal blind-hole roofs (top blind pin holes retain BOTH
   ``1.0 mm`` counterbores with ``counterbore_chamfer="far"`` on the bed-opening
   face), ``c3b.ok == True``, and zero floating islands in ``c5``.
4. Positive-controlled kinematic interference sweep across ``theta in [0..60] deg``
   confirming zero boolean overlap (``< 1e-4 mm^3``) between
   ``ServoMountOnePiece.assembled_solid()`` and ``Sg90Servo``, ``ShaftCrown``,
   ``ShaftBody``, ``SpringSeatWasher``, and rigid ``Shaft``, plus ``demo()`` and
   ``shaft_with_saver.assemble(..., include_mount=True, mount_style="one_piece")``.
"""

from __future__ import annotations

import pytest

from tests._geom_probe import SolidProbe, box_solid, is_valid_solid
from vibe_cading.geometry import Solid
from vibe_cading.lego.constants import PIN_HOLE_DIAMETER, STUD_PITCH
from vibe_cading.lego_adapters.servos.cam_utils import cam_v_lift_for_angle
from vibe_cading.lego_adapters.servos.sg90.servo_mount import ServoMountOnePiece
from vibe_cading.lego_adapters.servos.shaft import Shaft
from vibe_cading.lego_adapters.servos.shaft_body import ShaftBody
from vibe_cading.lego_adapters.servos.shaft_crown import ShaftCrown
from vibe_cading.lego_adapters.servos.shaft_with_saver import (
    SERVO_COLLAR_TOP_Z,
    assemble,
)
from vibe_cading.lego_adapters.servos.spring_seat_washer import SpringSeatWasher
from vibe_cading.print_settings import resolve_profile
from vibe_cading.protocols import PartProtocol
from vibe_cading.rc.servo.sg90 import Sg90Servo
from vibe_cading.tools.dfam_check import run_dfam_check


# ── 1. Manifold validity, bboxes, parameter guards & profile propagation ─────


@pytest.mark.parametrize("profile", ["fdm_standard", "petg", "resin_precise"])
def test_servo_mount_one_piece_valid_and_exact_bboxes(profile: str):
    """ServoMountOnePiece builds a valid single-solid manifold with exact bboxes."""
    prof = resolve_profile(profile)
    mount = ServoMountOnePiece(profile=profile)
    assert isinstance(mount, PartProtocol)
    assert mount.profile.name == prof.name

    s_print = mount.solid
    s_asm = mount.assembled_solid()
    for s in (s_print, s_asm):
        assert isinstance(s, Solid)
        assert s.solid_count == 1
        assert s.volume > 0.0
        assert is_valid_solid(s)
    assert s_print.volume == pytest.approx(s_asm.volume, rel=1e-6)

    # Print orientation (.solid): flat top LEGO face on Z=0, servo cavity opening UP.
    bb_p = s_print.bounding_box()
    assert bb_p.xmin == pytest.approx(-12.0, abs=1e-4)
    assert bb_p.xmax == pytest.approx(12.0, abs=1e-4)
    assert bb_p.ymin == pytest.approx(-16.8, abs=1e-4)
    assert bb_p.ymax == pytest.approx(17.6, abs=1e-4)
    assert bb_p.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb_p.zmax == pytest.approx(21.2, abs=1e-4)

    # Assembled orientation (.assembled_solid()): matches ServoMountBase frame.
    bb_a = s_asm.bounding_box()
    assert bb_a.xmin == pytest.approx(-12.0, abs=1e-4)
    assert bb_a.xmax == pytest.approx(12.0, abs=1e-4)
    assert bb_a.ymin == pytest.approx(-17.6, abs=1e-4)
    assert bb_a.ymax == pytest.approx(16.8, abs=1e-4)
    assert bb_a.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb_a.zmax == pytest.approx(21.2, abs=1e-4)

    # Verify side-wall Technic pin hole bore is plain round and tracks profile.slip.radial.
    expected_bore_r = PIN_HOLE_DIAMETER / 2.0 + prof.slip.radial
    probe = SolidProbe(s_asm)
    z_pos_ivs = probe.ray_intervals((9.0, 2.4, 9.2), (0.0, 0.0, 1.0), 0.0, 4.0)
    assert len(z_pos_ivs) >= 1
    assert z_pos_ivs[0][0] == pytest.approx(expected_bore_r, abs=1e-3)
    z_neg_ivs = probe.ray_intervals((9.0, 2.4, 9.2), (0.0, 0.0, -1.0), 0.0, 4.0)
    assert len(z_neg_ivs) >= 1
    assert z_neg_ivs[0][0] == pytest.approx(expected_bore_r, abs=1e-3)


def test_servo_mount_one_piece_profile_volume_ordering_and_guards():
    """Looser profiles widen LEGO bores cleanly; invalid dimensions raise ValueError."""
    v_petg = ServoMountOnePiece(profile="petg").solid.volume
    v_fdm = ServoMountOnePiece(profile="fdm_standard").solid.volume
    v_resin = ServoMountOnePiece(profile="resin_precise").solid.volume
    assert v_petg < v_fdm < v_resin

    with pytest.raises(ValueError, match="SPRING_CEILING_Z"):
        ServoMountOnePiece(total_height=19.0)
    with pytest.raises(ValueError, match="outer_size"):
        ServoMountOnePiece(outer_size=0.0)
    with pytest.raises(ValueError, match="top_plate_z"):
        ServoMountOnePiece(top_plate_z=21.2)
    with pytest.raises(ValueError, match="rear_y_max"):
        ServoMountOnePiece(rear_y_max=6.4)
    with pytest.raises(ValueError, match="rear_block_height"):
        ServoMountOnePiece(rear_block_height=0.0)
    with pytest.raises(ValueError, match="buttress"):
        ServoMountOnePiece(rear_block_height=12.0)  # 12.0 + 10.4 = 22.4 > 21.2
    with pytest.raises(ValueError, match="corner_r"):
        ServoMountOnePiece(corner_r=12.0)
    with pytest.raises(ValueError, match="rear_corner_r"):
        ServoMountOnePiece(rear_corner_r=12.0)
    with pytest.raises(ValueError, match="uniform loft topology"):
        ServoMountOnePiece(corner_r=0.0, rear_corner_r=4.0)
    with pytest.raises(ValueError, match="rear_corner_r"):
        ServoMountOnePiece(corner_r=4.0, rear_corner_r=2.0)
    with pytest.raises(ValueError, match="rear screw countersink"):
        ServoMountOnePiece(rear_y_max=14.8)  # 13.5 + 1.43 = 14.93 >= 14.8
    with pytest.raises(ValueError, match="rear screw bore depth"):
        ServoMountOnePiece(rear_block_height=3.0)  # slope Z <= 6.0 at rear bore edge
    with pytest.raises(ValueError, match="front screw countersink"):
        ServoMountOnePiece(outer_size=18.0)  # front_y_min=-14.6, screw edge=-15.73

    # Verify derived front/rear screw Y and top axle positions track servo_center_y.
    shifted = ServoMountOnePiece(
        servo_center_y=-4.6,
        rear_y_max=17.8,
        pin_hole_ys=(3.4, -12.6),
        top_pin_positions=((8.0, 3.4), (-8.0, 3.4), (8.0, -12.6), (-8.0, -12.6)),
        profile="fdm_standard",
    )
    assert shifted.front_screw_y == pytest.approx(-13.3)
    assert shifted.rear_screw_y == pytest.approx(14.5)
    expected_axles = ((0.0, 3.4), (0.0, -12.6), (-8.0, -4.6), (8.0, -4.6))
    for got, exp in zip(shifted.top_axle_positions, expected_axles):
        assert got == pytest.approx(exp)
    assert shifted.solid.solid_count == 1 and is_valid_solid(shifted.solid)


# ── 2. Exact feature geometry: 45 deg buttress, holes, ceiling & screw bores ─


def test_servo_mount_one_piece_buttress_holes_and_screws():
    """Verify 45 deg rear buttress, spring ceiling, LEGO holes, and both tab screw holes."""
    mount = ServoMountOnePiece(profile="fdm_standard")
    s_asm = mount.assembled_solid()
    s_print = mount.solid
    probe_asm = SolidProbe(s_asm)
    probe_print = SolidProbe(s_print)
    cy = mount.SERVO_CENTER_Y  # -5.6

    # Positive control on orientation: .solid really is flipped 180 deg about X.
    # In assembled frame, servo body cavity is open at Z=1.0, (0, 0) -> air; top plate at Z=19.0, (11, 0) -> solid.
    # In print frame, Z=20.2, (0, 0) is open servo cavity (air); Z=2.2, (11, 0) is solid top wall.
    assert not probe_asm.contains((0.0, 0.0, 1.0))
    assert probe_asm.contains((11.0, 0.0, 19.0))
    assert not probe_print.contains((0.0, 0.0, 20.2))
    assert probe_print.contains((11.0, 0.0, 2.2))

    # 1. Ruled <= 45 deg rear buttress slope across Y in [6.4, 16.8] from buttress_top_z (17.4)
    #    down to rear_block_height (6.0), leaving a crisp 3.8 mm vertical rear LEGO rim.
    z_front_of_wall = probe_asm.ray_intervals((0.0, 6.2, 0.0), (0.0, 0.0, 1.0), 0.0, 22.0)
    assert z_front_of_wall[-1][1] == pytest.approx(21.2, abs=1e-3)
    slope = (mount.buttress_top_z - mount.rear_block_height) / (mount.rear_y_max - mount.base_rear_y)
    for y in (6.5, 8.0, 10.0, 12.0, 15.0, 16.7):
        ivs = probe_asm.ray_intervals((0.0, y, 0.0), (0.0, 0.0, 1.0), 0.0, 22.0)
        assert len(ivs) >= 1
        expected_z = mount.buttress_top_z - slope * (y - mount.base_rear_y)
        assert ivs[-1][1] == pytest.approx(expected_z, abs=1e-3), (
            f"Expected buttress slope Z={expected_z:.3f} at Y={y}, got {ivs[-1][1]:.3f}"
        )
    # Above the buttress slope at Y=10.0, Z=14.2 must be open air.
    assert not probe_asm.contains((0.0, 10.0, 14.2))

    # 1b. All 4 top-face corners (including rear-top corners at (±12.0, +6.4)) are rounded
    #     with R = 4.0 mm concentric with the 4 corner LEGO pin holes (±8.0, +2.4 / -13.6),
    #     while the extended rear tab block (Z=0..6.0) has a sweeping R = 9.5 mm curved tail.
    for sx in (-1.0, 1.0):
        # Upper rear corner R = 4.0 around (±8.0, +2.4):
        assert not probe_asm.contains((sx * 11.5, 5.9, 20.0))
        assert probe_asm.contains((sx * 10.6, 5.0, 20.0))
        # Front-top corner R = 4.0 around (±8.0, -13.6):
        assert not probe_asm.contains((sx * 11.5, -17.1, 20.0))
        assert probe_asm.contains((sx * 10.6, -16.2, 20.0))
        # Lower rear curved tail R = 9.5 around (±2.5, +7.3) at Z = 3.0:
        # Outside R = 9.5 (X=±10.0, Y=14.8 -> d = sqrt(7.5^2 + 7.5^2) = 10.61 > 9.5 -> air;
        # would have been solid under old R = 4.0 corners!).
        assert not probe_asm.contains((sx * 10.0, 14.8, 3.0))
        # Inside R = 9.5 (X=±8.5, Y=13.3 -> d = sqrt(6.0^2 + 6.0^2) = 8.49 < 9.5 -> solid).
        assert probe_asm.contains((sx * 8.5, 13.3, 3.0))
        # Mid-buttress swept corner arc at Z = 11.7 (midpoint t=0.5: r=6.75 around (±5.25, +4.85)):
        assert not probe_asm.contains((sx * 10.5, 10.5, 11.7))
        assert probe_asm.contains((sx * 9.0, 9.0, 11.7))

    # Corner-less loft (corner_r=0.0) also builds a valid single solid.
    sharp = ServoMountOnePiece(corner_r=0.0, profile="fdm_standard")
    assert sharp.solid.solid_count == 1 and is_valid_solid(sharp.solid)
    assert SolidProbe(sharp.assembled_solid()).contains((11.5, 5.9, 20.0))

    # 2. Spring pocket ceiling at Z = 20.20 mm (1.00 mm = 5-layer roof up to Z = 21.20 mm).
    z_ceil = probe_asm.ray_intervals((4.45, cy, 0.0), (0.0, 0.0, 1.0), 15.0, 21.5)
    assert len(z_ceil) == 1
    assert z_ceil[0][0] == pytest.approx(20.20, abs=1e-3)
    assert z_ceil[0][1] == pytest.approx(21.20, abs=1e-3)

    # 3. Top shaft exit bore at R = 3.75 mm and spring pocket at R = 5.15 mm.
    x_exit = probe_asm.ray_intervals((0.0, cy, 20.70), (1.0, 0.0, 0.0), 0.0, 8.0)
    assert len(x_exit) >= 1
    assert x_exit[0][0] == pytest.approx(3.75, abs=1e-3)
    assert (x_exit[0][1] - x_exit[0][0]) >= 1.70

    x_pocket = probe_asm.ray_intervals((0.0, cy, 16.0), (1.0, 0.0, 0.0), 0.0, 8.0)
    assert len(x_pocket) >= 1
    assert x_pocket[0][0] == pytest.approx(5.15, abs=1e-3)

    # 4. All 4 top LEGO pin holes + 4 top axle holes open Z = 13.2 -> 21.2 mm.
    #    Top pin holes retain BOTH 1.0 mm counterbores (Z_print=0.5 & Z_print=7.5 -> R=3.10)
    #    AND have the 45 deg cone transition at Z_print=1.0..1.65 (R(1.3) = 2.80).
    for x, y in mount.TOP_PIN_POSITIONS:
        assert not probe_asm.contains((x, y, 13.5)), f"Top pin hole ({x}, {y}) blocked at bottom"
        assert not probe_asm.contains((x, y, 17.0)), f"Top pin hole ({x}, {y}) blocked mid-depth"
        assert not probe_asm.contains((x, y, 21.0)), f"Top pin hole ({x}, {y}) mouth blocked"
        y_p = -y
        assert probe_print.ray_intervals((x, y_p, 0.5), (1.0, 0.0, 0.0), 0.0, 4.0)[0][0] == pytest.approx(3.10, abs=1e-3)
        assert probe_print.ray_intervals((x, y_p, 1.3), (1.0, 0.0, 0.0), 0.0, 4.0)[0][0] == pytest.approx(2.80, abs=1e-3)
        assert probe_print.ray_intervals((x, y_p, 7.5), (1.0, 0.0, 0.0), 0.0, 4.0)[0][0] == pytest.approx(3.10, abs=1e-3)
    for x, y in mount.top_axle_positions:
        assert not probe_asm.contains((x, y, 13.5)), f"Top axle hole ({x}, {y}) blocked at bottom"
        assert not probe_asm.contains((x, y, 17.0)), f"Top axle hole ({x}, {y}) blocked mid-depth"
        assert not probe_asm.contains((x, y, 21.0)), f"Top axle hole ({x}, {y}) mouth blocked"

    # 5. Side-wall LEGO pin holes (2 per side at Y = 2.4, -13.6; Z = 9.2; 1 stud = 8 mm deep;
    #    plain round bore + outer counterbore R = 3.1 mm only).
    for y in mount.PIN_HOLE_YS:
        y_p = -y
        for sign in (-1.0, 1.0):
            # Inside bore along X (|X| in [4.1, 11.9]) -> open air.
            assert not probe_asm.contains((sign * 11.5, y, 9.2))
            assert not probe_asm.contains((sign * 4.5, y, 9.2))
            # Outer counterbore annulus (R = 2.8 mm from bore center) open at |X| = 11.5, solid at |X| = 10.5.
            assert not probe_asm.contains((sign * 11.5, y, 9.2 + 2.8))
            assert probe_asm.contains((sign * 10.5, y, 9.2 + 2.8))
            # Plain round bore (R=2.45) and outer counterbore (R=3.10) along +Z_print.
            assert probe_print.ray_intervals((sign * 9.0, y_p, 12.0), (0.0, 0.0, 1.0), 0.0, 5.0)[0][0] == pytest.approx(2.45, abs=1e-3)
            assert probe_print.ray_intervals((sign * 11.4, y_p, 12.0), (0.0, 0.0, 1.0), 0.0, 5.0)[0][0] == pytest.approx(3.10, abs=1e-3)
            # Full nominal round LEGO pin (R=2.40) + flange (R=3.05) clear cleanly in all 4 directions.
            for dy, dz in ((1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0)):
                assert not probe_asm.contains((sign * 9.0, y + 2.40 * dy, 9.2 + 2.40 * dz))
                assert not probe_asm.contains((sign * 11.4, y + 3.05 * dy, 9.2 + 3.05 * dz))
            # No inner counterbore at |X| = 4.5 (R = 2.8 mm stays solid).
            assert probe_asm.contains((sign * 4.5, y, 9.2 + 2.8))
            # Blind termination at 1 stud (8.0 mm inward -> |X| = 4.0): solid wall at |X| = 3.5 for Y=-13.6.
            if y < 0.0:
                assert probe_asm.contains((sign * (12.0 - STUD_PITCH - 0.5), y, 9.2))

    # 5b. Hollow rear gearbox relief corridor (X in [-4.2, +4.2], Y in [-5.6, +5.2], Z in [4.5, 8.7]):
    for sign in (-1.0, 1.0):
        assert not probe_asm.contains((sign * 3.8, 4.5, 6.5))
        assert not probe_asm.contains((sign * 3.8, 0.5, 8.3))
        iv_x = probe_asm.ray_intervals((0.0, 4.5, 6.5), (sign, 0.0, 0.0), 0.0, 12.5)
        assert len(iv_x) == 1 and iv_x[0][0] == pytest.approx(4.2, abs=0.05), iv_x
        assert iv_x[0][1] >= 11.0, iv_x
    assert not probe_asm.contains((0.0, 4.8, 8.3))
    iv_y = probe_asm.ray_intervals((0.0, 0.0, 6.5), (0.0, 1.0, 0.0), 0.0, 20.0)
    assert len(iv_y) == 1 and iv_y[0][0] == pytest.approx(5.2, abs=0.05), iv_y
    assert iv_y[0][1] >= 14.0, iv_y   # runs into the solid rear buttress
    assert probe_asm.contains((0.0, 3.0, 9.2))     # solid ceiling above Z = 8.70 mm

    # 6. Front & rear countersunk servo tab screw holes at Z = 0.0.
    # Front screw: (0, -14.3, 0), bore_r=0.80, bore_depth=9.0, cs_r=1.43, cs_depth=0.50.
    assert not probe_asm.contains((0.0, -14.3, 0.25))
    assert not probe_asm.contains((0.95, -14.3, 0.15))   # inside countersink cone
    assert probe_asm.contains((0.95, -14.3, 1.0))        # outside bore R=0.80 below CS
    assert not probe_asm.contains((0.0, -14.3, 8.8))     # open to bore_depth=9.0
    assert probe_asm.contains((0.0, -14.3, 9.2))         # blind floor intact above 9.0

    # Rear screw: (0, +13.5, 0), bore_r=0.80, bore_depth=6.0, cs_r=1.43, cs_depth=0.50.
    assert not probe_asm.contains((0.0, 13.5, 0.25))
    assert not probe_asm.contains((0.95, 13.5, 0.15))    # inside countersink cone
    assert probe_asm.contains((0.95, 13.5, 1.0))         # outside bore R=0.80 below CS
    assert not probe_asm.contains((0.0, 13.5, 5.8))      # open to bore_depth=6.0
    assert probe_asm.contains((0.0, 13.5, 6.2))          # solid cap above blind floor
    rear_z_at_13_5 = mount.buttress_top_z - slope * (13.5 - mount.base_rear_y)
    assert not probe_asm.contains((0.0, 13.5, rear_z_at_13_5 + 0.4))  # air above buttress slope


# ── 3. Automated DfAM-FDM verification with positive control on legacy base ──


@pytest.mark.parametrize("profile", ["fdm_standard", "petg"])
def test_dfam_servo_mount_one_piece_exact_deviations_and_zero_cantilevers(profile: str):
    """Exact DfAM audit: zero non-cylinder C1 overhangs (8 OH3 side bores/CBs), zero C2 failures."""
    mount = ServoMountOnePiece(profile=profile)
    report = run_dfam_check(mount.solid, checks=["topology", "c1", "c2", "c3b", "c5"])
    checks = report["checks"]

    assert checks["topology"]["ok"], checks["topology"]
    assert checks["topology"]["solids"] == 1

    # C1: Zero non-cylinder overhangs; only the 8 accepted OH3 circular side pin bores + CBs.
    bad_c1 = [
        r for r in checks["c1"]["regions"]
        if r["type"] not in ("horizontal_ceiling", "CYLINDER")
    ]
    assert bad_c1 == [], f"Unexpected non-cylinder C1 overhang: {bad_c1}"
    cyl_c1 = [r for r in checks["c1"]["regions"] if r["type"] == "CYLINDER"]
    assert len(cyl_c1) == 8, f"Expected 8 side-pin CYLINDER C1 regions, got {len(cyl_c1)}: {cyl_c1}"

    # C2: Zero failed ceilings across all 8 horizontal blind-hole roofs (4 top OH5 ledges eliminated).
    assert checks["c2"]["ok"], f"C2 ceiling failure: {checks['c2']}"
    assert checks["c2"]["failed_count"] == 0
    assert len(checks["c2"]["ceilings"]) == 8

    # C3b & C5: Zero small-hole flags and zero floating islands.
    assert checks["c3b"]["ok"], checks["c3b"]
    assert checks["c5"]["ok"], checks["c5"]
    assert checks["c5"]["islands_z"] == []


def test_dfam_positive_control_stepped_block_has_cantilevers():
    """Positive control: a synthetic inverted-L stepped block (replicating the
    legacy Z = 6.0 step geometry) triggers unsupported_cantilever in C2, proving
    C2 catches cantilevered horizontal overhangs."""
    stem = box_solid(10.0, 10.0, 10.0, centered=(True, True, False))
    overhang_top = box_solid(18.0, 10.0, 4.0, centered=(True, True, False)).translate(
        (0.0, 0.0, 10.0)
    )
    stepped_block = stem.union(overhang_top)
    c2_report = run_dfam_check(stepped_block, checks=["c2"])["checks"]["c2"]
    cantilevers = [
        c for c in c2_report["ceilings"] if c["reason"] == "unsupported_cantilever"
    ]
    assert len(cantilevers) >= 2, (
        f"Positive control failed: expected >=2 unsupported cantilevers on synthetic stepped block, got {c2_report}"
    )


# ── 4. Full kinematic sweep, rigid Shaft & assemble() integration ────────────


@pytest.mark.parametrize("profile", ["fdm_standard", "petg"])
def test_servo_mount_one_piece_kinematic_sweep_and_positive_controls(profile: str):
    """Zero interference against Sg90Servo, 3-piece saver (theta=0..60 deg), and rigid Shaft."""
    mount = ServoMountOnePiece(profile=profile)
    m_asm = mount.assembled_solid()
    servo_ref = Sg90Servo()
    crown = ShaftCrown(servo_profile="SG90", profile=profile)
    body = ShaftBody(profile=profile)
    washer = SpringSeatWasher(profile=profile)
    rigid_shaft = Shaft()

    cy = mount.servo_center_y
    z_servo_shift = -(servo_ref.tab_z_bottom + servo_ref.tab_thickness)
    servo_world = servo_ref.solid.translate((0.0, cy, z_servo_shift))
    crown_world = crown.assembled_solid().translate((0.0, cy, SERVO_COLLAR_TOP_Z))
    shaft_world = rigid_shaft.solid.translate((0.0, cy, SERVO_COLLAR_TOP_Z))

    z_body_rest = SERVO_COLLAR_TOP_Z + crown.disc_height  # 10.30 mm
    z_washer_bot_rest = SpringSeatWasher.SEATED_Z_BOTTOM  # 13.00 mm
    body_asm = body.assembled_solid()
    washer_asm = washer.assembled_solid()

    # Positive controls (must produce substantial positive boolean overlap):
    assert m_asm.intersect(servo_world.translate((1.0, 0.0, 0.0))).volume > 50.0
    assert m_asm.intersect(servo_world.translate((0.0, 0.0, 1.0))).volume > 100.0
    assert m_asm.intersect(body_asm.translate((0.50, cy, z_body_rest))).volume > 0.5
    assert m_asm.intersect(washer_asm.translate((0.0, cy, mount.SPRING_CEILING_Z - 0.2))).volume > 5.0
    assert m_asm.intersect(rigid_shaft.solid.translate((0.50, cy, SERVO_COLLAR_TOP_Z))).volume > 0.5

    # Seated zero-interference checks:
    assert m_asm.intersect(servo_world).volume == pytest.approx(0.0, abs=1e-4)
    assert m_asm.intersect(crown_world).volume == pytest.approx(0.0, abs=1e-4)
    assert m_asm.intersect(shaft_world).volume == pytest.approx(0.0, abs=1e-4)

    # Deflection sweep theta in [0, 10, ..., 60] deg:
    for theta_deg in range(0, 70, 10):
        lift = cam_v_lift_for_angle(theta_deg, cam_lift=crown.cam_lift, lobes=crown.cam_lobes)
        b_w = body_asm.rotate("Z", float(theta_deg)).translate((0.0, cy, z_body_rest + lift))
        w_w = washer_asm.translate((0.0, cy, z_washer_bot_rest + lift))
        assert m_asm.intersect(b_w).volume < 1e-4, f"Body-Mount clash at theta={theta_deg}"
        assert m_asm.intersect(w_w).volume < 1e-4, f"Washer-Mount clash at theta={theta_deg}"


def test_servo_mount_one_piece_demo_and_assemble_integration():
    """demo() and shaft_with_saver.assemble(..., mount_style='one_piece') work cleanly."""
    demo_pieces = ServoMountOnePiece.demo()
    assert len(demo_pieces) == 1
    sol, label, _color = demo_pieces[0]
    assert label == "ServoMountOnePiece"
    assert sol.solid_count == 1 and is_valid_solid(sol)
    assert sol.bounding_box().ymin == pytest.approx(-16.8, abs=1e-4)

    # Default include_mount=True preserves backward-compatible ServoMountBase.
    pieces_base = assemble(include_mount=True)
    assert [name for _, name, _ in pieces_base] == [
        "ShaftCrown",
        "ShaftBody",
        "SpringSeatWasher",
        "ServoMountBase",
    ]

    # mount_style="one_piece" places ServoMountOnePiece in assembled world coordinates.
    pieces_1p = assemble(
        servo_profile="SPMSA370",
        profile="petg",
        deflection_deg=30.0,
        include_mount=True,
        mount_style="one_piece",
        include_servo=True,
    )
    assert [name for _, name, _ in pieces_1p] == [
        "ShaftCrown",
        "ShaftBody",
        "SpringSeatWasher",
        "ServoMountOnePiece",
        "Sg90Servo",
    ]
    mount_sol = pieces_1p[3][0]
    bb = mount_sol.bounding_box()
    assert bb.ymin == pytest.approx(-17.6, abs=1e-4)
    assert bb.ymax == pytest.approx(16.8, abs=1e-4)
    for idx in (0, 1, 2, 4):
        other_sol = pieces_1p[idx][0]
        assert other_sol.solid_count == 1 and is_valid_solid(other_sol)
        assert mount_sol.intersect(other_sol).volume < 1e-4, (
            f"Mount clashed with {pieces_1p[idx][1]} in assemble(mount_style='one_piece')"
        )

    # Invalid mount_style fails loudly even when include_mount=False.
    with pytest.raises(ValueError, match="mount_style"):
        assemble(mount_style="unknown")
