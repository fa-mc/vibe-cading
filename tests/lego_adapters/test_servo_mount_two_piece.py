# SPDX-License-Identifier: Apache-2.0

"""Comprehensive tests for the upgraded 2-piece support-free, glue-free SG90/A370 servo mount.

Covers:
1. Single-solid manifold validity, ``PartProtocol`` conformance, exact bboxes
   (upright ``.solid`` and bed-ready upside-down ``.print_solid()`` on
   ``ServoMountBase``; bed-ready ``.solid`` on ``ServoMountClamp``; 2-solid
   ``.solid`` and zero-overlap ``.print_plate()`` on ``ServoMountAssembly``),
   ``profile`` propagation across ``fdm_standard``, ``petg``, and
   ``resin_precise``, volume monotonicity, and parameter validation guards.
2. Exact feature geometry: ``R = 4.0 mm`` upper corners on all 4 edges of
   ``ServoMountBase`` transitioning via a support-free ``<= 43.5 deg`` bevel
   (``Z = 7.2 -> 5.4 mm``) into a straight ``5.4 mm`` lower rear skirt (fixing
   both the legacy ``Z = 6.0`` cantilevered step and the side-wall gap),
   symmetric 45 deg horizontal Y-dovetail slots + 45 deg frustum snap-detent
   recesses with full-length ``>= 1.35 mm`` outer walls to ``Y = 6.4 mm``,
   matching 45 deg rails with 45 deg lead-in chamfers and tactile snap-detent
   bumps on ``ServoMountClamp``, ``R = 9.5 mm`` curved rear tail enclosing the
   SG90 rear tab corners ``(±6.30, 15.80)``, flat front mating face at
   ``Y = 6.4 + slip.radial``, inner servo cutout, and 45 deg countersunk rear
   servo-tab screw bore.
3. Positive-controlled kinematic interlock & interference verification:
   ``0.000 mm^3`` seated interference across profiles, positive mechanical
   interlock in ``-Z`` (``> 3.0 mm^3``) and ``+Z`` (``> 10.0 mm^3``), positive
   forward stop in ``-Y``, positive tactile detent retention at ``+0.8 mm`` in
   ``+Y`` with full slide-out clearance at ``+6.0 mm``, and full ``0.000 mm^3``
   interference sweep against ``Sg90Servo``, ``ShaftCrown``, ``ShaftBody``,
   ``SpringSeatWasher`` (``theta in [0..60] deg``), and rigid ``Shaft``.
4. Automated DfAM-FDM verification (``run_dfam_check``):
   - ``ServoMountBase.print_solid()``: ``topology.ok``, zero non-cylinder C1
     overhangs (plain round horizontal side pin holes remain circular as an
     accepted OH3 deviation), **``0``** failed C2 ceilings (top blind pin holes
     retain BOTH ``1.0 mm`` counterbores with ``counterbore_chamfer="far"`` on
     the bed-opening face), zero C3 violations in the dovetail slot
     region with ``>= 1.10 mm`` solid dovetail roof across ``fdm_standard`` and
     ``petg``, ``c3b.ok``, and ``c5.ok``.
   - ``ServoMountClamp.solid``: 100% support-free PASS on ``topology``, ``c1``
     (``0.000 mm^2`` non-bridge overhangs), ``c2`` (``0`` failed ceilings), ``c3``
     (standard and fine ``spacing=0.20``), ``c3b``, ``c4`` (0.20 mm layer grid),
     and ``c5`` (zero floating islands).
"""

from __future__ import annotations

import pytest

from tests._geom_probe import SolidProbe, is_valid_solid
from vibe_cading.geometry import Solid
from vibe_cading.lego.constants import PIN_HOLE_DIAMETER
from vibe_cading.lego_adapters.servos.cam_utils import cam_v_lift_for_angle
from vibe_cading.lego_adapters.servos.sg90.servo_mount import (
    ServoMountAssembly,
    ServoMountBase,
    ServoMountClamp,
)
from vibe_cading.lego_adapters.servos.shaft import Shaft
from vibe_cading.lego_adapters.servos.shaft_body import ShaftBody
from vibe_cading.lego_adapters.servos.shaft_crown import ShaftCrown
from vibe_cading.lego_adapters.servos.shaft_with_saver import SERVO_COLLAR_TOP_Z
from vibe_cading.lego_adapters.servos.spring_seat_washer import SpringSeatWasher
from vibe_cading.print_settings import resolve_profile
from vibe_cading.protocols import PartProtocol
from vibe_cading.rc.servo.sg90 import Sg90Servo
from vibe_cading.tools.dfam_check import check_wall_thickness, run_dfam_check


# ── 1. Manifold validity, bboxes, profile propagation & parameter guards ─────


@pytest.mark.parametrize("profile", ["fdm_standard", "petg", "resin_precise"])
def test_two_piece_mount_valid_bboxes_and_profile_propagation(profile: str):
    """ServoMountBase, ServoMountClamp, and ServoMountAssembly are valid manifolds across profiles."""
    prof = resolve_profile(profile)
    asm = ServoMountAssembly(profile=profile)
    base = asm.base
    clamp = asm.clamp

    assert isinstance(base, PartProtocol)
    assert isinstance(clamp, PartProtocol)
    assert isinstance(asm, PartProtocol)
    assert base.profile.name == prof.name
    assert clamp.profile.name == prof.name
    assert asm.profile.name == prof.name

    s_base = base.solid
    s_base_print = base.print_solid()
    s_clamp = clamp.solid

    for s in (s_base, s_base_print, s_clamp):
        assert isinstance(s, Solid)
        assert s.solid_count == 1
        assert s.volume > 0.0
        assert is_valid_solid(s)
    assert s_base_print.volume == pytest.approx(s_base.volume, rel=1e-6)

    # Base upright (.solid) bbox: matches assembled frame.
    bb_b = s_base.bounding_box()
    assert bb_b.xmin == pytest.approx(-12.0, abs=1e-4)
    assert bb_b.xmax == pytest.approx(12.0, abs=1e-4)
    assert bb_b.ymin == pytest.approx(-17.6, abs=1e-4)
    assert bb_b.ymax == pytest.approx(6.4, abs=1e-4)
    assert bb_b.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb_b.zmax == pytest.approx(21.2, abs=1e-4)

    # Base print-ready (.print_solid()) bbox: flat top LEGO face on Z=0.
    bb_bp = s_base_print.bounding_box()
    assert bb_bp.xmin == pytest.approx(-12.0, abs=1e-4)
    assert bb_bp.xmax == pytest.approx(12.0, abs=1e-4)
    assert bb_bp.ymin == pytest.approx(-6.4, abs=1e-4)
    assert bb_bp.ymax == pytest.approx(17.6, abs=1e-4)
    assert bb_bp.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb_bp.zmax == pytest.approx(21.2, abs=1e-4)

    # Clamp (.solid) bbox: sits flat on Z=0 ready to print.
    bb_c = s_clamp.bounding_box()
    assert bb_c.xmin == pytest.approx(-12.0, abs=1e-4)
    assert bb_c.xmax == pytest.approx(12.0, abs=1e-4)
    assert bb_c.ymin == pytest.approx(ServoMountBase.DOVETAIL_RAIL_Y_END, abs=1e-4)
    assert bb_c.ymax == pytest.approx(16.8, abs=1e-4)
    assert bb_c.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb_c.zmax == pytest.approx(5.4, abs=1e-4)

    # Assembly (.solid) and bed-ready print plate (.print_plate()).
    assert asm.solid.solid_count == 2
    plate = asm.print_plate(gap=6.0)
    assert plate.solid_count == 2
    p_sols = plate.solids()
    assert len(p_sols) == 2
    assert p_sols[0].intersect(p_sols[1]).volume == pytest.approx(0.0, abs=1e-6)
    for ps in p_sols:
        assert ps.bounding_box().zmin == pytest.approx(0.0, abs=1e-4)
    assert p_sols[1].bounding_box().ymin - p_sols[0].bounding_box().ymax == pytest.approx(6.0, abs=1e-3)

    # Side-wall Technic pin hole bore is plain round and tracks profile.slip.radial.
    expected_bore_r = PIN_HOLE_DIAMETER / 2.0 + prof.slip.radial
    probe = SolidProbe(s_base)
    z_pos_ivs = probe.ray_intervals((9.0, 2.4, 9.2), (0.0, 0.0, 1.0), 0.0, 4.0)
    assert len(z_pos_ivs) >= 1
    assert z_pos_ivs[0][0] == pytest.approx(expected_bore_r, abs=1e-3)
    z_neg_ivs = probe.ray_intervals((9.0, 2.4, 9.2), (0.0, 0.0, -1.0), 0.0, 4.0)
    assert len(z_neg_ivs) >= 1
    assert z_neg_ivs[0][0] == pytest.approx(expected_bore_r, abs=1e-3)

    # Dovetail slot top Z tracks profile.slip.axial (snapped to 0.2 mm grid for FDM).
    expected_slot_z = {"fdm_standard": 4.8, "petg": 5.0, "resin_precise": 4.65}[profile]
    assert base.dovetail_slot_top_z == pytest.approx(expected_slot_z, abs=1e-4)


def test_two_piece_profile_volume_ordering_and_guards():
    """Looser profiles widen bores/slots cleanly; invalid parameters raise ValueError."""
    v_base_petg = ServoMountBase(profile="petg").solid.volume
    v_base_fdm = ServoMountBase(profile="fdm_standard").solid.volume
    v_base_resin = ServoMountBase(profile="resin_precise").solid.volume
    assert v_base_petg < v_base_fdm < v_base_resin

    v_clamp_petg = ServoMountClamp(profile="petg").solid.volume
    v_clamp_fdm = ServoMountClamp(profile="fdm_standard").solid.volume
    v_clamp_resin = ServoMountClamp(profile="resin_precise").solid.volume
    assert v_clamp_petg < v_clamp_fdm < v_clamp_resin

    # Custom rear_corner_r variants (sharp, standard R=4.0, curved R=9.5) build cleanly.
    for r in (0.0, 4.0, 9.5):
        c = ServoMountClamp(rear_corner_r=r, profile="fdm_standard")
        assert c.solid.solid_count == 1 and is_valid_solid(c.solid)

    with pytest.raises(ValueError, match="outer_size"):
        ServoMountBase(outer_size=0.0)
    with pytest.raises(ValueError, match="outer_size"):
        ServoMountBase(outer_size=20.0)
    with pytest.raises(ValueError, match="corner_r"):
        ServoMountBase(corner_r=12.0)
    with pytest.raises(ValueError, match="SPRING_CEILING_Z"):
        ServoMountBase(total_height=19.0)
    with pytest.raises(ValueError, match="top_plate_z"):
        ServoMountBase(top_plate_z=21.2)
    with pytest.raises(ValueError, match="side pin counterbore"):
        ServoMountBase(pin_hole_z=7.5)
    with pytest.raises(ValueError, match="side pin counterbore"):
        ServoMountBase(pin_hole_z=8.0, profile="petg")

    with pytest.raises(ValueError, match="outer_x"):
        ServoMountClamp(outer_x=6.0)
    with pytest.raises(ValueError, match="arm_inner_x"):
        ServoMountClamp(arm_inner_x=8.0)
    with pytest.raises(ValueError, match="outer_x"):
        ServoMountClamp(outer_x=10.6)
    with pytest.raises(ValueError, match="rear_corner_r"):
        ServoMountClamp(rear_corner_r=-1.0)
    with pytest.raises(ValueError, match="rear_corner_r"):
        ServoMountClamp(rear_corner_r=11.5)

    with pytest.raises(ValueError, match="gap"):
        ServoMountAssembly().print_plate(gap=0.0)


# ── 2. Exact feature geometry: corners, 45 deg dovetails, detent & rear tail ─


def test_two_piece_geometry_corners_dovetails_detent_and_screw():
    """Verify R=4.0 corners, <=43.5 deg lower rear skirt, 45 deg Y-dovetails, detent, curved tail, and screw."""
    base = ServoMountBase(profile="fdm_standard")
    clamp = ServoMountClamp(profile="fdm_standard")
    p_base = SolidProbe(base.solid)
    p_clamp = SolidProbe(clamp.solid)

    # 1. R = 4.0 mm corners on front edges at all Z and upper rear edges (Z >= 7.2 mm);
    #    lower 5.4 mm rear skirt runs straight to (±12.0, +6.4) for a flush wall to Clamp.
    for z in (3.0, 18.0):
        for sx in (-1.0, 1.0):
            # Front corner around (±8.0, -13.6): rounded R=4.0 at all Z -> (sx*11.5, -17.1) is air.
            assert not p_base.contains((sx * 11.5, -17.1, z)), f"Front corner not rounded at Z={z}"
            if z > 10.0:
                # Upper rear corner rounded R=4.0 -> (sx*11.5, 5.9) is air, (sx*10.6, 5.0) is solid.
                assert not p_base.contains((sx * 11.5, 5.9, z)), f"Upper rear corner not rounded at Z={z}"
                assert p_base.contains((sx * 10.6, 5.0, z))
            else:
                # Lower 5.4 mm rear skirt is straight X=±12.0 to Y=+6.4 -> (sx*11.5, 5.9, 3.0) is solid.
                assert p_base.contains((sx * 11.5, 5.9, z)), f"Lower rear skirt missing at Z={z}"
                assert p_base.contains((sx * 11.3, 3.0, z))
        # Verify the <=43.5 deg rear-corner bevel tapers across Z = 5.4 -> 7.2 mm along corner diagonal:
        # At (sx*11.4, 5.8) (r_from_axis = 4.81 mm), Z=5.9 is inside cone (r=5.23), Z=7.0 is outside (r=4.19).
        assert p_base.contains((sx * 11.4, 5.8, 5.9))
        assert not p_base.contains((sx * 11.4, 5.8, 7.0))

    # 2b. Hollow rear gearbox relief corridor (X in [-4.2, +4.2], Y in [-5.6, +5.2], Z in [4.5, 8.7]):
    # Wide open well beyond legacy SG90 Ø 5.4 mm secondary boss pocket, while keeping the
    # 1.2 mm solid rear wall (Y in [5.2, 6.4]), ceiling (Z >= 8.7), and 7.8 mm side pin sleeves intact.
    for sx in (-1.0, 1.0):
        assert not p_base.contains((sx * 3.8, 4.5, 6.5))
        assert not p_base.contains((sx * 3.8, 0.5, 8.3))
        # Exact X-boundary inside the relief Z-band (Z = 6.5): air to |X|=4.2, solid sleeve past 4.2.
        iv_x = p_base.ray_intervals((0.0, 4.5, 6.5), (sx, 0.0, 0.0), 0.0, 12.5)
        assert len(iv_x) == 1 and iv_x[0][0] == pytest.approx(4.2, abs=0.05), iv_x
        assert iv_x[0][1] >= 11.0, iv_x
    assert not p_base.contains((0.0, 4.8, 8.3))
    iv_y = p_base.ray_intervals((0.0, 0.0, 6.5), (0.0, 1.0, 0.0), 0.0, 8.0)
    assert len(iv_y) == 1 and iv_y[0] == pytest.approx((5.2, 6.4), abs=0.05), iv_y
    assert p_base.contains((0.0, 3.0, 9.2))                 # solid ceiling above Z = 8.70 mm

    # 3. Horizontal 45 deg Y-dovetail slot in Base (blind stop at Y=1.3, full-length outer wall to Y=6.4).
    for sx in (-1.0, 1.0):
        # Solid ahead of blind stop Y=1.3:
        assert p_base.contains((sx * 9.0, 1.0, 2.5))
        # Open slot inside [X_in=7.85, X_wide=10.55], Z in [2.0, 4.8]:
        assert not p_base.contains((sx * 9.0, 2.5, 3.0))
        # Inner wall intact between X=6.8 servo cavity and X_in=7.85:
        assert p_base.contains((sx * 7.3, 3.0, 2.5))
        # Vertical 4-layer neck land at Z=0.4 (slot outer wall at X_neck=9.35):
        assert not p_base.contains((sx * 9.1, 3.0, 0.4))
        assert p_base.contains((sx * 9.6, 3.0, 0.4))
        # 45 deg bevel at Z=1.4 (slot outer wall at 9.35 + (1.4 - 0.8) = 9.95):
        assert not p_base.contains((sx * 9.7, 3.0, 1.4))
        assert p_base.contains((sx * 10.2, 3.0, 1.4))
        # Full-length straight outer slot wall (>= 1.35 mm) runs continuously to Y=6.4 (zero side-wall gap):
        assert p_base.contains((sx * 11.1, 4.0, 3.0))
        assert p_base.contains((sx * 11.1, 5.5, 3.0))
        assert p_base.contains((sx * 11.5, 6.3, 3.0))
        # Solid roof intact above slot_top_z=4.80 and below side pin counterbore Z=5.70:
        assert p_base.contains((sx * 9.2, 3.0, 5.5))
        # Detent recess open at plateau (X=10.70, Y=2.25, Z=3.2), solid outside at Y=3.5:
        assert not p_base.contains((sx * 10.70, 2.25, 3.2))
        assert p_base.contains((sx * 10.70, 3.5, 3.2))

    # 3. Clamp 45 deg dovetail rails, B1 bed relief, detent bumps, curved R=9.5 rear tail & 45 deg screw.
    for sx in (-1.0, 1.0):
        # Rail neck [7.9, 9.3] at Z=0.4 (with B1 0.20 mm bed chamfer at Z=0.05 -> [8.05, 9.15]):
        assert p_clamp.contains((sx * 8.6, 3.5, 0.4))
        assert not p_clamp.contains((sx * 7.95, 3.5, 0.05))
        assert not p_clamp.contains((sx * 9.25, 3.5, 0.05))
        assert not p_clamp.contains((sx * 10.0, 3.5, 0.4))
        assert p_clamp.contains((sx * 10.0, 3.5, 3.0))
        # 45 deg lead-in tip chamfer at Y=1.55 (outer corner (10.4, 1.55, 3.0) chamfered away):
        assert not p_clamp.contains((sx * 10.4, 1.55, 3.0))
        assert p_clamp.contains((sx * 8.6, 1.55, 3.0))
        # Tactile snap-detent bump proud at (sx*10.65, 2.25, 3.2), flush outside at Y=3.5:
        assert p_clamp.contains((sx * 10.65, 2.25, 3.2))
        assert not p_clamp.contains((sx * 10.65, 3.5, 3.2))
        # Curved R=9.5 rear tail encloses SG90 rear tab corner (±6.30, 15.80), cuts outer corner (±10.0, 14.8):
        assert p_clamp.contains((sx * 6.30, 15.80, 3.0))
        assert not p_clamp.contains((sx * 10.0, 14.8, 3.0))
        # Flat front mating face at Y = BASE_REAR_Y + slip.radial (6.45 mm FDM) meets Base's straight skirt flush:
        assert p_clamp.contains((sx * 11.5, 6.48, 3.0))
        assert not p_clamp.contains((sx * 11.5, 6.42, 3.0))

    # Verify Clamp flat front mating face tracks petg slip.radial (6.55 mm):
    p_clamp_petg = SolidProbe(ServoMountClamp(profile="petg").solid)
    assert p_clamp_petg.contains((11.5, 6.58, 3.0))
    assert not p_clamp_petg.contains((11.5, 6.52, 3.0))

    # Inner servo body cutout open for X in [-6.8, +6.8], Y < 11.1; solid rear wall behind Y = 11.1:
    assert not p_clamp.contains((0.0, 10.9, 3.0))
    assert not p_clamp.contains((6.5, 10.9, 3.0))
    assert p_clamp.contains((0.0, 11.5, 3.0))

    # 45 deg countersunk rear servo-tab screw through-bore at (0.0, 13.5, 0.0 -> 5.4):
    assert not p_clamp.contains((0.0, 13.5, 0.2))
    assert not p_clamp.contains((0.0, 13.5, 5.3))
    assert not p_clamp.contains((1.15, 13.5, 0.15))   # inside 45 deg CS cone (r=1.25 at Z=0.15)
    assert p_clamp.contains((1.15, 13.5, 0.70))        # solid outside R=0.80 bore above CS


@pytest.mark.parametrize("profile", ["fdm_standard", "petg"])
def test_servo_mount_base_fdm_pin_hole_geometry_and_dovetail_roof(profile: str):
    """Verify top dual-CB + 45 deg chamfer, plain round side pin holes & >= 1.10 mm roof."""
    prof = resolve_profile(profile)
    base = ServoMountBase(profile=profile)
    p_print = SolidProbe(base.print_solid())
    p_asm = SolidProbe(base.solid)

    expected_bore_r = PIN_HOLE_DIAMETER / 2.0 + prof.slip.radial
    cb_r = 3.10

    # 1. Top 4 blind pin holes retain BOTH 1.0 mm counterbores (Z_print=0.5 & Z_print=7.5)
    #    AND have the 45 deg cone transition at Z_print=1.0..1.0+(cb_r-bore_r).
    for x_a, y_a in base.TOP_PIN_POSITIONS:
        y_p = -y_a
        r_bed_cb = p_print.ray_intervals((x_a, y_p, 0.5), (1.0, 0.0, 0.0), 0.0, 4.0)[0][0]
        r_cone = p_print.ray_intervals((x_a, y_p, 1.3), (1.0, 0.0, 0.0), 0.0, 4.0)[0][0]
        r_mid = p_print.ray_intervals((x_a, y_p, 4.0), (1.0, 0.0, 0.0), 0.0, 4.0)[0][0]
        r_far_cb = p_print.ray_intervals((x_a, y_p, 7.5), (1.0, 0.0, 0.0), 0.0, 4.0)[0][0]
        assert r_bed_cb == pytest.approx(cb_r, abs=1e-3)
        assert r_cone == pytest.approx(cb_r - 0.30, abs=1e-3)
        assert r_mid == pytest.approx(expected_bore_r, abs=1e-3)
        assert r_far_cb == pytest.approx(cb_r, abs=1e-3)

    # 2. Horizontal 4 side pin holes are plain round (bore R=2.40+slip, outer CB R=3.10)
    #    and clear a full nominal round LEGO pin (R=2.40) + flange (R=3.05).
    for sx in (-1.0, 1.0):
        for y_a in base.PIN_HOLE_YS:
            y_p = -y_a
            r_up = p_print.ray_intervals((sx * 9.0, y_p, 12.0), (0.0, 0.0, 1.0), 0.0, 5.0)[0][0]
            r_dn = p_print.ray_intervals((sx * 9.0, y_p, 12.0), (0.0, 0.0, -1.0), 0.0, 5.0)[0][0]
            assert r_up == pytest.approx(expected_bore_r, abs=1e-3)
            assert r_dn == pytest.approx(expected_bore_r, abs=1e-3)
            cb_up = p_print.ray_intervals((sx * 11.4, y_p, 12.0), (0.0, 0.0, 1.0), 0.0, 5.0)[0][0]
            cb_dn = p_print.ray_intervals((sx * 11.4, y_p, 12.0), (0.0, 0.0, -1.0), 0.0, 5.0)[0][0]
            assert cb_up == pytest.approx(cb_r, abs=1e-3)
            assert cb_dn == pytest.approx(cb_r, abs=1e-3)
            for dy, dz in ((1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0)):
                assert not p_asm.contains((sx * 9.0, y_a + 2.40 * dy, base.PIN_HOLE_Z + 2.40 * dz))
                assert not p_asm.contains((sx * 11.4, y_a + 3.05 * dy, base.PIN_HOLE_Z + 3.05 * dz))

    # 3. Solid dovetail roof stays >= 1.10 mm below the circular side-pin counterbore bottom
    #    (Z_asm = 9.2 - 3.10 = 6.10 mm) in both fdm_standard and petg.
    cb_bot_z_asm = base.pin_hole_z - cb_r  # 6.10 mm
    assert cb_bot_z_asm - base.dovetail_slot_top_z >= 1.10 - 1e-6
    cb_roof_ivs = p_asm.ray_intervals((11.4, 2.4, base.dovetail_slot_top_z), (0.0, 0.0, 1.0), 0.0, 5.0)
    assert len(cb_roof_ivs) >= 1
    assert cb_roof_ivs[0][1] == pytest.approx(cb_bot_z_asm - base.dovetail_slot_top_z, abs=1e-3)
    assert cb_roof_ivs[0][1] >= 1.10 - 1e-6
    roof_ivs = p_asm.ray_intervals((9.2, 2.4, base.dovetail_slot_top_z - 0.5), (0.0, 0.0, 1.0), 0.0, 5.0)
    assert len(roof_ivs) >= 1
    assert (roof_ivs[0][1] - roof_ivs[0][0]) >= 1.10 - 1e-6


# ── 3. Kinematic interlock & full assembly interference sweep ────────────────


@pytest.mark.parametrize("profile", ["fdm_standard", "petg", "resin_precise"])
def test_two_piece_kinematic_interlock_and_detent_retention(profile: str):
    """Zero seated interference + strong ±Z mechanical interlock + tactile +Y detent snap."""
    asm = ServoMountAssembly(profile=profile)
    base = asm.base.solid
    clamp = asm.clamp.solid

    # Seated fit: strictly zero interference.
    assert base.intersect(clamp).volume == pytest.approx(0.0, abs=1e-4)

    # Positive mechanical interlock against vertical spring thrust (-Z) and upward lift (+Z):
    inter_neg_z = base.intersect(clamp.translate((0.0, 0.0, -1.0))).volume
    inter_pos_z = base.intersect(clamp.translate((0.0, 0.0, +1.0))).volume
    assert inter_neg_z > 3.0, f"-Z interlock too weak ({inter_neg_z:.3f} mm^3) for {profile}"
    assert inter_pos_z > 10.0, f"+Z interlock too weak ({inter_pos_z:.3f} mm^3) for {profile}"

    # Positive forward hard stop (-Y):
    assert base.intersect(clamp.translate((0.0, -0.5, 0.0))).volume > 5.0

    # Positive tactile snap-detent retention (+0.8 mm in +Y engages recess lip) + full slide-out (+6.0 mm):
    inter_detent = base.intersect(clamp.translate((0.0, +0.8, 0.0))).volume
    assert inter_detent > 0.05, f"Detent retention failed ({inter_detent:.5f} mm^3) for {profile}"
    assert base.intersect(clamp.translate((0.0, +6.0, 0.0))).volume == pytest.approx(0.0, abs=1e-4)


@pytest.mark.parametrize("profile", ["fdm_standard", "petg"])
def test_two_piece_full_assembly_kinematic_sweep(profile: str):
    """Zero interference for Base & Clamp against Sg90Servo, 3-piece saver (0..60 deg), and rigid Shaft."""
    asm = ServoMountAssembly(profile=profile)
    base = asm.base.solid
    clamp = asm.clamp.solid
    servo_ref = Sg90Servo()
    crown = ShaftCrown(servo_profile="SG90", profile=profile)
    body = ShaftBody(profile=profile)
    washer = SpringSeatWasher(profile=profile)
    rigid_shaft = Shaft()

    cy = asm.base.servo_center_y
    z_servo_shift = -(servo_ref.tab_z_bottom + servo_ref.tab_thickness)
    servo_world = servo_ref.solid.translate((0.0, cy, z_servo_shift))
    crown_world = crown.assembled_solid().translate((0.0, cy, SERVO_COLLAR_TOP_Z))
    shaft_world = rigid_shaft.solid.translate((0.0, cy, SERVO_COLLAR_TOP_Z))

    z_body_rest = SERVO_COLLAR_TOP_Z + crown.disc_height
    z_washer_bot_rest = SpringSeatWasher.SEATED_Z_BOTTOM
    body_asm = body.assembled_solid()
    washer_asm = washer.assembled_solid()

    # Positive controls confirming intersection checks are falsifiable:
    assert base.intersect(servo_world.translate((1.0, 0.0, 0.0))).volume > 50.0
    assert clamp.intersect(servo_world.translate((0.0, 1.0, 0.0))).volume > 5.0
    assert base.intersect(body_asm.translate((0.50, cy, z_body_rest))).volume > 0.5
    assert base.intersect(washer_asm.translate((0.0, cy, asm.base.SPRING_CEILING_Z - 0.2))).volume > 5.0
    assert base.intersect(rigid_shaft.solid.translate((0.50, cy, SERVO_COLLAR_TOP_Z))).volume > 0.5

    # Seated static checks:
    assert base.intersect(servo_world).volume == pytest.approx(0.0, abs=1e-4)
    assert clamp.intersect(servo_world).volume == pytest.approx(0.0, abs=1e-4)
    assert base.intersect(crown_world).volume == pytest.approx(0.0, abs=1e-4)
    assert clamp.intersect(crown_world).volume == pytest.approx(0.0, abs=1e-4)
    assert base.intersect(shaft_world).volume == pytest.approx(0.0, abs=1e-4)
    assert clamp.intersect(shaft_world).volume == pytest.approx(0.0, abs=1e-4)

    # Full deflection sweep theta in [0, 10, ..., 60] deg:
    for theta_deg in range(0, 70, 10):
        lift = cam_v_lift_for_angle(theta_deg, cam_lift=crown.cam_lift, lobes=crown.cam_lobes)
        b_w = body_asm.rotate("Z", float(theta_deg)).translate((0.0, cy, z_body_rest + lift))
        w_w = washer_asm.translate((0.0, cy, z_washer_bot_rest + lift))
        assert base.intersect(b_w).volume < 1e-4, f"Base-Body clash at theta={theta_deg}"
        assert clamp.intersect(b_w).volume < 1e-4, f"Clamp-Body clash at theta={theta_deg}"
        assert base.intersect(w_w).volume < 1e-4, f"Base-Washer clash at theta={theta_deg}"
        assert clamp.intersect(w_w).volume < 1e-4, f"Clamp-Washer clash at theta={theta_deg}"


# ── 4. Automated DfAM-FDM verification on both Base and Clamp ────────────────


@pytest.mark.parametrize("profile", ["fdm_standard", "petg"])
def test_dfam_servo_mount_base_print_orientation_zero_cantilevers(profile: str):
    """ServoMountBase.print_solid() has zero non-cylinder C1 overhangs and zero C2 failures."""
    base = ServoMountBase(profile=profile)
    report = run_dfam_check(base.print_solid(), checks=["topology", "c1", "c2", "c3b", "c5"])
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

    # C3 (dovetail slot region): zero wall/pin/floor violations anywhere in the rear
    # dovetail slot & lip zone (Y_print <= 0, Z_print >= 15.5 <-> Y_asm >= 0, Z_asm <= 5.7),
    # and zero pin-kind slivers anywhere in Z_print >= 15.5 (pre-existing side-pin
    # counterbore grazing lives around Z_print in [9, 15], never in the dovetail band).
    c3_base = check_wall_thickness(base.print_solid(), max_reported=5000)
    rear_slot_viols = [
        v
        for v in c3_base["violations"]
        if v["point"]["z"] >= 15.5 and v["point"]["y"] <= 0.0
    ]
    assert rear_slot_viols == [], f"Unexpected C3 violation in Base dovetail slot region: {rear_slot_viols[:5]}"
    slot_pin_viols = [
        v
        for v in c3_base["violations"]
        if v["kind"] == "pin" and v["point"]["z"] >= 15.5
    ]
    assert slot_pin_viols == [], f"Unexpected pin-kind sliver in Base slot Z band: {slot_pin_viols[:5]}"
    assert c3_base["min_by_kind"]["floor"] is None or c3_base["min_by_kind"]["floor"] >= 0.80

    # C3b & C5: Zero small-hole flags and zero floating islands.
    assert checks["c3b"]["ok"], checks["c3b"]
    assert checks["c5"]["ok"], checks["c5"]
    assert checks["c5"]["islands_z"] == []


@pytest.mark.parametrize("profile", ["fdm_standard", "petg"])
def test_dfam_servo_mount_clamp_100_percent_support_free(profile: str):
    """ServoMountClamp.solid passes ALL DfAM checks (C1=0, C2=0, C3, C3b, C4 strict grid, C5)."""
    clamp = ServoMountClamp(profile=profile)
    report = run_dfam_check(clamp.solid, strict_grid=True)
    checks = report["checks"]

    assert checks["topology"]["ok"], checks["topology"]
    assert checks["topology"]["solids"] == 1
    assert checks["c1"]["ok"], f"C1 overhang failure: {checks['c1']}"
    assert checks["c1"]["non_bridge_area_mm2"] == pytest.approx(0.0, abs=1e-6)
    assert checks["c2"]["ok"], f"C2 ceiling failure: {checks['c2']}"
    assert checks["c2"]["failed_count"] == 0
    assert checks["c3"]["ok"], f"C3 wall thickness failure: {checks['c3']}"
    assert checks["c3b"]["ok"], f"C3b small-hole failure: {checks['c3b']}"
    assert checks["c4"]["ok"], f"C4 off-grid Z heights: {checks['c4']}"
    assert checks["c5"]["ok"], f"C5 floating islands: {checks['c5']}"
    assert checks["c5"]["islands_z"] == []
    assert report["ok"]

    # Fine-spacing C3 guard ensuring dovetail rails and flat front shoulders have zero thin slivers.
    fine_c3 = run_dfam_check(clamp.solid, checks=["c3"], spacing=0.20)["checks"]["c3"]
    assert fine_c3["ok"], f"Fine-spacing C3 failure on clamp: {fine_c3}"


# ── 5. Demo smoke check ──────────────────────────────────────────────────────


def test_servo_mount_base_demo():
    """ServoMountBase.demo() returns matched valid Base + Clamp pieces."""
    pieces = ServoMountBase.demo(profile="petg")
    assert [name for _, name, _ in pieces] == ["ServoMountBase", "ServoMountClamp"]
    base_sol, clamp_sol = pieces[0][0], pieces[1][0]
    assert base_sol.solid_count == 1 and is_valid_solid(base_sol)
    assert clamp_sol.solid_count == 1 and is_valid_solid(clamp_sol)
    assert base_sol.intersect(clamp_sol).volume == pytest.approx(0.0, abs=1e-4)
