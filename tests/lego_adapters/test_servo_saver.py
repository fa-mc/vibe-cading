# SPDX-License-Identifier: Apache-2.0

"""Comprehensive tests for the FDM-optimized 3-lobe Lego servo saver redesign.

Covers:
1. Manifold / B-Rep validity across ``fdm_standard``, ``petg``, and ``resin_precise``
   profiles and both ``"SG90"`` / ``"SPMSA370"`` servo spline presets, plus
   public ``cut_v_cam`` / ``cam_v_depth_and_slope`` edge-case & tall-blank guards.
2. Automated DfAM-FDM checks (``run_dfam_check(..., strict_grid=True)``) on
   ``ShaftCrown``, ``ShaftBody`` (print-ready `.solid`), and ``SpringSeatWasher``
   (print-ready `.solid`): zero bad overhangs (C1), zero unbridged ceilings (C2),
   zero thin-wall / floor violations (C3 — with the documented M1 bevel-taper
   exception above ``Z_print = 0.80 mm`` on ``SpringSeatWasher`` verified
   exhaustively), zero small holes (C3b), exact 0.20 mm layer grid alignment
   (C4), and zero floating islands (C5).
3. Positive-controlled full kinematic sweep across ``theta in [-60..+60] deg``
   (at ``eps = 0.0``) across both ``fdm_standard`` and ``petg`` profiles,
   verifying zero boolean interference between ``ShaftCrown``, ``ShaftBody``,
   ``SpringSeatWasher``, ``ServoMountBase``, and ``Sg90Servo``, plus pilot
   engagement >= 0.60 mm at max lift and spring gap >= 5.80 mm at rest / >= 4.40 mm
   at max lift.
4. Regression assertions on ``ServoMountBase`` confirming
   exact 21.2 mm mount height, 24 x 24 mm footprint, all LEGO mounting holes
   unchanged, 1.00 mm ceiling (Z = 20.20 -> 21.20 mm), R = 3.75 mm top exit
   bore, and rigid springless lockout-spacer seating (``SpringSeatWasher(height=7.00)``
   at ``Z_world = 13.00 -> 20.00 mm``).
"""

from __future__ import annotations

import math

import pytest

from tests._geom_probe import SolidProbe, is_valid_solid
from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.lego_adapters.servos.cam_utils import (
    CAM_LIFT,
    CAM_LOBES,
    CAM_R_INNER,
    CAM_R_OUTER,
    SPRING_FREE_HEIGHT,
    SPRING_GAP,
    SPRING_ID,
    SPRING_OD,
    SPRING_PRELOAD,
    cam_v_depth_and_slope,
    cam_v_lift_for_angle,
    cut_v_cam,
)
from vibe_cading.lego_adapters.servos.sg90.servo_mount import ServoMountBase
from vibe_cading.lego_adapters.servos.shaft_body import ShaftBody
from vibe_cading.lego_adapters.servos.shaft_crown import ShaftCrown
from vibe_cading.lego_adapters.servos.shaft_with_saver import (
    SERVO_COLLAR_TOP_Z,
    ServoSaverKit,
    assemble,
)
from vibe_cading.lego_adapters.servos.spring_seat_washer import SpringSeatWasher
from vibe_cading.print_settings import resolve_profile
from vibe_cading.rc.servo.sg90 import Sg90Servo
from vibe_cading.tools.dfam_check import check_wall_thickness, run_dfam_check


# ── 1. Shared constants, cam_utils guards & manifold validity across profiles ─


def test_cam_and_spring_constants():
    """Shared constants reflect generic metric spring & 3-lobe 1.40 mm V-cam."""
    assert SPRING_OD == pytest.approx(10.0)
    assert SPRING_ID == pytest.approx(8.0)
    assert SPRING_FREE_HEIGHT == pytest.approx(8.0)
    assert SPRING_GAP == pytest.approx(5.8)
    assert SPRING_FREE_HEIGHT - SPRING_PRELOAD == pytest.approx(SPRING_GAP)
    assert CAM_LOBES == 3
    assert CAM_LIFT == pytest.approx(1.4)
    assert CAM_R_INNER == pytest.approx(3.5)
    assert CAM_R_OUTER == pytest.approx(4.95)
    # 36 deg mean ramp angle check at r_m = (3.50 + 4.95)/2 = 4.225 mm
    r_m = 0.5 * (CAM_R_INNER + CAM_R_OUTER)
    alpha_deg = math.degrees(math.atan(CAM_LIFT / (r_m * math.radians(26.0))))
    assert 35.0 <= alpha_deg <= 37.0


def test_cam_v_depth_and_slope_parameter_validation():
    """Invalid cam angular parameters fail loudly instead of silently overlapping."""
    with pytest.raises(ValueError, match="lobes"):
        cam_v_depth_and_slope(0.0, 1.4, lobes=0)
    with pytest.raises(ValueError, match="ramp_half_angle_deg"):
        cam_v_depth_and_slope(0.0, 1.4, ramp_half_angle_deg=0.0)
    with pytest.raises(ValueError, match="blend_deg"):
        cam_v_depth_and_slope(0.0, 1.4, blend_deg=-1.0)
    with pytest.raises(ValueError, match="apex_flat_deg"):
        cam_v_depth_and_slope(0.0, 1.4, apex_flat_deg=-1.0)
    with pytest.raises(ValueError, match="overlap"):
        cam_v_depth_and_slope(0.0, 1.4, ramp_half_angle_deg=15.0, blend_deg=20.0)
    with pytest.raises(ValueError, match="half-period"):
        cam_v_depth_and_slope(0.0, 1.4, lobes=5)
    with pytest.raises(ValueError, match="half-period"):
        cam_v_lift_for_angle(10.0, 1.4, lobes=5)


def test_spring_seat_washer_flat_cylindrical_mode_and_boundary_guards():
    """SpringSeatWasher(cone_height=0.0) produces a true cylindrical ring (no stray cone)."""
    flat = SpringSeatWasher(cone_height=0.0, profile="fdm_standard")
    assert flat.solid.solid_count == 1 and is_valid_solid(flat.solid)
    expected_vol = math.pi * (flat.outer_r**2 - flat.inner_bore_r**2) * flat.height
    assert flat.solid.volume == pytest.approx(expected_vol, rel=1e-4)

    probe = SolidProbe(flat.solid)
    for z in (0.05, 0.50, 0.95):
        ivs = probe.ray_intervals((0.0, 0.0, z), (1.0, 0.0, 0.0), 0.0, 6.0)
        assert len(ivs) == 1
        assert ivs[0][0] == pytest.approx(flat.inner_bore_r, abs=1e-3)
        assert ivs[0][1] == pytest.approx(flat.outer_r, abs=1e-3)

    # ShaftCrown.pilot_top_z stays consistent when pilot_nose_chamfer omits the nose.
    crown_no_nose = ShaftCrown(pilot_nose_chamfer=2.0)
    assert crown_no_nose.pilot_top_z == pytest.approx(crown_no_nose.inner_disk_height)
    assert crown_no_nose.solid.bounding_box().zmax == pytest.approx(crown_no_nose.pilot_top_z, abs=1e-4)
    with pytest.raises(ValueError, match="pilot_nose_chamfer"):
        ShaftCrown(pilot_nose_chamfer=-0.1)


def test_cut_v_cam_handles_tall_blanks_without_uncut_caps():
    """cut_v_cam derives waste-side height from blank bbox so tall blanks leave no caps."""
    bd = require_build123d("test_cut_v_cam_tall_blanks")
    align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
    # Annular ring blank (r=3.5..4.95, z=0..10) so cut_v_cam removes the entire top or bottom waste.
    outer = Solid.from_native(bd.Cylinder(radius=4.95, height=10.0, align=align_min))
    inner = Solid.from_native(
        bd.Pos(0.0, 0.0, -0.5) * bd.Cylinder(radius=3.5, height=11.0, align=align_min)
    )
    ring_blank = outer.cut(inner)

    up_cut = cut_v_cam(ring_blank, face_z=5.0, r_inner=3.5, r_outer=4.95, cam_lift=1.4, cut_upward=True)
    assert up_cut.solid_count == 1 and is_valid_solid(up_cut)
    bb_up = up_cut.bounding_box()
    assert bb_up.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb_up.zmax == pytest.approx(5.0, abs=1e-4), f"Uncut upper cap remained: zmax={bb_up.zmax}"

    dn_cut = cut_v_cam(ring_blank, face_z=5.0, r_inner=3.5, r_outer=4.95, cam_lift=1.4, cut_upward=False)
    assert dn_cut.solid_count == 1 and is_valid_solid(dn_cut)
    bb_dn = dn_cut.bounding_box()
    assert bb_dn.zmin == pytest.approx(3.6, abs=1e-4), f"Uncut lower wafer remained: zmin={bb_dn.zmin}"
    assert bb_dn.zmax == pytest.approx(10.0, abs=1e-4)


@pytest.mark.parametrize("profile", ["fdm_standard", "petg", "resin_precise"])
@pytest.mark.parametrize("servo_profile", ["SG90", "SPMSA370"])
def test_shaft_crown_valid_across_profiles(profile: str, servo_profile: str):
    """ShaftCrown produces a single valid manifold solid for every profile/servo combo."""
    crown = ShaftCrown(servo_profile=servo_profile, profile=profile)
    s = crown.solid
    assert isinstance(s, Solid)
    assert s.solid_count == 1
    assert s.volume > 0.0
    assert is_valid_solid(s)

    bb = s.bounding_box()
    assert bb.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb.zmax == pytest.approx(crown.pilot_top_z, abs=1e-4)
    assert bb.xlen == pytest.approx(2.0 * crown.disc_r, abs=1e-3)
    expected_bore = ShaftCrown.SERVO_PROFILES[servo_profile]
    assert crown.spline_bore_r == pytest.approx(expected_bore)


@pytest.mark.parametrize("profile", ["fdm_standard", "petg", "resin_precise"])
def test_shaft_body_and_washer_valid_across_profiles(profile: str):
    """ShaftBody and SpringSeatWasher are valid single-solid manifolds across all profiles."""
    prof = resolve_profile(profile)
    body = ShaftBody(profile=profile)
    washer = SpringSeatWasher(profile=profile)

    for solid, expected_h, expected_r in (
        (body.solid, body.total_height, body.cam_r_outer),
        (body.assembled_solid(), body.total_height, body.cam_r_outer),
        (washer.solid, washer.height, washer.outer_r),
        (washer.assembled_solid(), washer.height, washer.outer_r),
    ):
        assert isinstance(solid, Solid)
        assert solid.solid_count == 1
        assert solid.volume > 0.0
        assert is_valid_solid(solid)
        bb = solid.bounding_box()
        assert bb.zmin == pytest.approx(0.0, abs=1e-4)
        assert bb.zmax == pytest.approx(expected_h, abs=1e-4)
        assert bb.xlen == pytest.approx(2.0 * expected_r, abs=1e-3)

    # Profile drives ShaftBody pilot bore clearance directly.
    assert body.pilot_bore_r == pytest.approx(body.crown_pilot_r + prof.free.radial)
    assert body.pilot_bore_r <= CAM_R_INNER + 1e-6


# ── 2. Automated DfAM-FDM verification (C1-C5 + strict 0.20 mm grid) ─────────


@pytest.mark.parametrize("profile", ["fdm_standard", "petg"])
@pytest.mark.parametrize("servo_profile", ["SG90", "SPMSA370"])
def test_dfam_shaft_crown_passes_all_checks(profile: str, servo_profile: str):
    """ShaftCrown passes C1-C5 and strict 0.20 mm layer grid in print orientation."""
    crown = ShaftCrown(servo_profile=servo_profile, profile=profile)
    report = run_dfam_check(crown.solid, strict_grid=True)
    checks = report["checks"]
    assert checks["topology"]["ok"], checks["topology"]
    assert checks["c1"]["ok"], f"C1 overhang failure: {checks['c1']}"
    assert checks["c2"]["ok"], f"C2 bridge/ceiling failure: {checks['c2']}"
    assert checks["c3"]["ok"], f"C3 thickness failure: {checks['c3']}"
    assert checks["c3b"]["ok"], f"C3b small-hole failure: {checks['c3b']}"
    assert checks["c4"]["ok"], f"C4 off-grid Z: {checks['c4']}"
    assert checks["c5"]["ok"], f"C5 floating islands: {checks['c5']}"
    assert report["ok"]


@pytest.mark.parametrize("profile", ["fdm_standard", "petg"])
def test_dfam_shaft_body_print_orientation_passes_all_checks(profile: str):
    """ShaftBody (.solid, flipped 180 deg) passes C1-C5 & strict 0.20 mm layer grid."""
    body = ShaftBody(profile=profile)
    # Positive control: verify .solid really IS print-oriented (cam UP at top, barrel at Z=0).
    probe = SolidProbe(body.solid)
    assert not probe.contains((4.5, 0.0, 0.5)), "Expected R=3.60 barrel on bed (Z=0)"
    assert probe.contains((4.5, 0.0, 8.8)), "Expected R=4.95 cam rim near top (+Z)"

    report = run_dfam_check(body.solid, strict_grid=True)
    checks = report["checks"]
    assert checks["topology"]["ok"], checks["topology"]
    assert checks["c1"]["ok"], f"C1 overhang failure: {checks['c1']}"
    assert checks["c2"]["ok"], f"C2 bridge/ceiling failure: {checks['c2']}"
    assert checks["c3"]["ok"], f"C3 thickness failure: {checks['c3']}"
    assert checks["c3b"]["ok"], f"C3b small-hole failure: {checks['c3b']}"
    assert checks["c4"]["ok"], f"C4 off-grid Z: {checks['c4']}"
    assert checks["c5"]["ok"], f"C5 floating islands: {checks['c5']}"
    assert report["ok"]


@pytest.mark.parametrize("profile", ["fdm_standard", "petg"])
def test_dfam_spring_seat_washer_passes_all_checks(profile: str):
    """SpringSeatWasher passes C1/C2/C3b/C4/C5 and keeps >= 0.45 mm rim & >= 0.80 mm floor in C3."""
    washer = SpringSeatWasher(profile=profile)
    report = run_dfam_check(washer.solid, strict_grid=True)
    checks = report["checks"]
    assert checks["topology"]["ok"], checks["topology"]
    assert checks["c1"]["ok"], f"C1 overhang failure: {checks['c1']}"
    assert checks["c2"]["ok"], f"C2 bridge failure: {checks['c2']}"
    assert checks["c3b"]["ok"], f"C3b small-hole failure: {checks['c3b']}"
    assert checks["c4"]["ok"], f"C4 off-grid Z: {checks['c4']}"
    assert checks["c5"]["ok"], f"C5 floating islands: {checks['c5']}"

    # C3: load-bearing cylindrical base ring (Z_print in [0.0, 0.80]) has 1.05 mm wall (>= 2e)
    # and >= 0.80 mm floor (4 layers) supporting the spring coils; the upper 44 deg mating
    # bevel (Z_print in (0.80, 1.40]) facing ShaftBody's flare tapers cleanly to a 0.47 mm
    # (> 1e) outer rim flat.
    fine_c3 = check_wall_thickness(washer.solid, spacing=0.10, max_reported=5000)
    assert fine_c3["fail_count"] <= len(fine_c3["violations"]), (
        f"C3 violations truncated ({len(fine_c3['violations'])} of {fine_c3['fail_count']})"
    )
    assert fine_c3["min_by_kind"]["floor"] is None or fine_c3["min_by_kind"]["floor"] >= 0.80, fine_c3
    assert fine_c3["min_by_kind"]["wall"] >= 0.45, (
        f"Rim bevel thinner than 1 extrusion width (0.45 mm): {fine_c3['min_by_kind']}"
    )
    for viol in fine_c3["violations"]:
        assert viol["kind"] == "wall", f"Unexpected non-wall C3 violation: {viol}"
        assert viol["point"]["z"] > 0.80 - 1e-3, (
            f"Unexpected thin wall inside 0.80 mm base ring: {viol}"
        )

    # Direct radial SolidProbe verification of the deepened 44 deg inner cone geometry.
    probe = SolidProbe(washer.solid)
    base_ivs = probe.ray_intervals((0.0, 0.0, 0.40), (1.0, 0.0, 0.0), 0.0, 6.0)
    assert len(base_ivs) == 1
    assert base_ivs[0][0] == pytest.approx(3.90, abs=1e-3)
    assert base_ivs[0][1] == pytest.approx(4.95, abs=1e-3)
    rim_ivs = probe.ray_intervals((0.0, 0.0, 1.399), (1.0, 0.0, 0.0), 0.0, 6.0)
    assert len(rim_ivs) == 1
    assert rim_ivs[0][0] == pytest.approx(4.479, abs=0.005)
    assert rim_ivs[0][1] == pytest.approx(4.95, abs=1e-3)
    assert rim_ivs[0][1] - rim_ivs[0][0] >= 0.45, f"Rim flat < 1e (0.45 mm): {rim_ivs[0]}"


# ── 3. Full kinematic sweep (0..60 deg + symmetry) with positive controls ────


@pytest.mark.parametrize("profile", ["fdm_standard", "petg"])
def test_kinematic_sweep_and_positive_controls(profile: str):
    """Zero-epsilon interference sweep across theta in [0..60 deg] + symmetry & positive controls."""
    crown = ShaftCrown(servo_profile="SG90", profile=profile)
    body = ShaftBody(profile=profile)
    washer = SpringSeatWasher(profile=profile)
    mount = ServoMountBase()
    servo_ref = Sg90Servo()

    cy = mount.servo_center_y
    z_servo_shift = -(servo_ref.tab_z_bottom + servo_ref.tab_thickness)
    servo_world = servo_ref.solid.translate((0.0, cy, z_servo_shift))
    crown_world = crown.assembled_solid().translate((0.0, cy, SERVO_COLLAR_TOP_Z))

    z_body_rest = SERVO_COLLAR_TOP_Z + crown.disc_height  # 10.30 mm
    z_washer_bot_rest = SpringSeatWasher.SEATED_Z_BOTTOM  # 13.00 mm
    body_asm = body.assembled_solid()
    washer_asm = washer.assembled_solid()

    # Positive controls:
    # 1. Cam engagement: rotating ShaftBody 5 deg without lifting MUST crash into Crown's cam ramps.
    body_rot_no_lift = body_asm.rotate("Z", 5.0).translate((0.0, cy, z_body_rest))
    assert crown_world.intersect(body_rot_no_lift).volume > 1.0, (
        "Positive control failed: rotating ShaftBody at lift=0 must engage Crown ramps"
    )
    # 2. Tight axial contact: dropping ShaftBody or Washer by 0.02 mm MUST interfere.
    body_drop_tight = body_asm.translate((0.0, cy, z_body_rest - 0.02))
    assert crown_world.intersect(body_drop_tight).volume > 0.01, (
        "Positive control failed: -0.02 mm drop must contact Crown cam"
    )
    body_rest = body_asm.translate((0.0, cy, z_body_rest))
    washer_drop_tight = washer_asm.translate((0.0, cy, z_washer_bot_rest - 0.02))
    assert body_rest.intersect(washer_drop_tight).volume > 0.01, (
        "Positive control failed: -0.02 mm drop must contact ShaftBody 44 deg flare"
    )
    # 3. Lateral mount bore containment: shifting ShaftBody 0.50 mm off-axis MUST hit Mount exit bore.
    body_off_axis = body_asm.translate((0.50, cy, z_body_rest))
    assert mount.solid.intersect(body_off_axis).volume > 0.5, (
        "Positive control failed: shifting ShaftBody 0.50 mm off-axis must hit Mount exit bore"
    )

    # Static checks: Crown clears Mount and mates cleanly with Sg90Servo stub.
    assert crown_world.intersect(mount.solid).volume == pytest.approx(0.0, abs=1e-4)
    assert crown_world.intersect(servo_world).volume == pytest.approx(0.0, abs=1e-4)

    # Full kinematic sweep across theta = 0, 5, ..., 60 deg at exact lift (eps = 0.0).
    prev_lift = -1.0
    for theta_deg in range(0, 65, 5):
        lift = cam_v_lift_for_angle(theta_deg, cam_lift=crown.cam_lift, lobes=crown.cam_lobes)
        assert lift >= prev_lift - 1e-6, f"Cam lift must be monotone non-decreasing on [0, 60]: {theta_deg}"
        prev_lift = lift

        b_w = body_asm.rotate("Z", float(theta_deg)).translate((0.0, cy, z_body_rest + lift))
        w_w = washer_asm.translate((0.0, cy, z_washer_bot_rest + lift))

        assert crown_world.intersect(b_w).volume < 1e-4, f"Crown-Body clash at theta={theta_deg}"
        assert b_w.intersect(w_w).volume < 1e-4, f"Body-Washer clash at theta={theta_deg}"
        assert crown_world.intersect(w_w).volume < 1e-4, f"Crown-Washer clash at theta={theta_deg}"
        assert b_w.intersect(mount.solid).volume < 1e-4, f"Body-Mount clash at theta={theta_deg}"
        assert w_w.intersect(mount.solid).volume < 1e-4, f"Washer-Mount clash at theta={theta_deg}"
        assert b_w.intersect(servo_world).volume < 1e-4, f"Body-Servo clash at theta={theta_deg}"

        # Cylindrical centering pilot engagement never drops below +0.60 mm.
        pilot_overlap = (SERVO_COLLAR_TOP_Z + crown.inner_disk_height) - (z_body_rest + lift)
        assert pilot_overlap >= 0.60 - 1e-6, f"Pilot overlap {pilot_overlap:.3f} < 0.60 at theta={theta_deg}"

        # Spring gap stays >= 5.80 mm at rest and >= 4.40 mm at full lift.
        seat_z = z_washer_bot_rest + washer.height + lift
        spring_gap = mount.SPRING_CEILING_Z - seat_z
        if theta_deg == 0:
            assert spring_gap >= 5.80 - 1e-6, f"Rest spring gap {spring_gap:.3f} < 5.80 mm"
        assert spring_gap >= 4.40 - 1e-6, f"Compressed spring gap {spring_gap:.3f} < 4.40 mm at theta={theta_deg}"

    # Verify bidirectional symmetry (-20 deg matches +20 deg lift and zero interference).
    lift_neg = cam_v_lift_for_angle(-20.0, cam_lift=crown.cam_lift, lobes=crown.cam_lobes)
    lift_pos = cam_v_lift_for_angle(20.0, cam_lift=crown.cam_lift, lobes=crown.cam_lobes)
    assert lift_neg == pytest.approx(lift_pos, abs=1e-4)
    b_neg = body_asm.rotate("Z", -20.0).translate((0.0, cy, z_body_rest + lift_neg))
    assert crown_world.intersect(b_neg).volume < 1e-4

    # Verify full 1.40 mm lift is reached by 60 deg, and zero deadband at 5 deg.
    assert cam_v_lift_for_angle(0.0) == pytest.approx(0.0, abs=1e-9)
    assert cam_v_lift_for_angle(5.0) > 0.10
    assert cam_v_lift_for_angle(60.0) == pytest.approx(CAM_LIFT, abs=1e-4)


# ── 4. ServoMountBase & lockout spacer regression guards ────────────────────


def test_servo_mount_pocket_updates_and_lego_hole_preservation():
    """ServoMountBase keeps 21.2 mm height + all LEGO holes, with Z=20.20 ceiling & R=3.75 bore."""
    with pytest.raises(ValueError, match="SPRING_CEILING_Z"):
        ServoMountBase(total_height=19.0)

    mount = ServoMountBase()
    s = mount.solid
    assert s.solid_count == 1
    assert is_valid_solid(s)

    bb = s.bounding_box()
    assert bb.xmin == pytest.approx(-12.0, abs=1e-4)
    assert bb.xmax == pytest.approx(12.0, abs=1e-4)
    assert bb.ymin == pytest.approx(-17.6, abs=1e-4)
    assert bb.ymax == pytest.approx(6.4, abs=1e-4)
    assert bb.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb.zmax == pytest.approx(21.2, abs=1e-4)

    probe = SolidProbe(s)
    cy = mount.SERVO_CENTER_Y  # -5.6

    # 1. Spring pocket ceiling at Z = 20.20 mm (1.00 mm roof up to Z = 21.20 mm).
    z_ivs = probe.ray_intervals((4.45, cy, 0.0), (0.0, 0.0, 1.0), 15.0, 21.5)
    assert len(z_ivs) == 1, f"Expected single solid ceiling at R=4.45, got {z_ivs}"
    assert z_ivs[0][0] == pytest.approx(20.20, abs=1e-3)
    assert z_ivs[0][1] == pytest.approx(21.20, abs=1e-3)

    # 2. Top shaft exit bore at R = 3.75 mm (probe radially along +X at Z = 20.70 mm, mid-ceiling).
    x_ivs = probe.ray_intervals((0.0, cy, 20.70), (1.0, 0.0, 0.0), 0.0, 8.0)
    assert len(x_ivs) >= 1
    assert x_ivs[0][0] == pytest.approx(3.75, abs=1e-3), f"Expected exit bore R=3.75, got {x_ivs[0][0]}"
    wall_to_axle = x_ivs[0][1] - x_ivs[0][0]
    assert wall_to_axle >= 1.70, f"Wall between exit bore and top axle hole too thin: {wall_to_axle:.3f} mm"

    # 3. All 4 top LEGO Technic pin holes and 4 top axle holes remain open down to Z = 13.2 mm.
    for x, y in mount.TOP_PIN_POSITIONS:
        assert not probe.contains((x, y, 17.0)), f"Top pin hole ({x}, {y}) blocked"
        assert not probe.contains((x, y, 21.0)), f"Top pin hole ({x}, {y}) mouth blocked"
    for x, y in ((0.0, 2.4), (0.0, -13.6), (-8.0, -5.6), (8.0, -5.6)):
        assert not probe.contains((x, y, 17.0)), f"Top axle hole ({x}, {y}) blocked"
        assert not probe.contains((x, y, 21.0)), f"Top axle hole ({x}, {y}) mouth blocked"

    # 4. Side-wall LEGO pin holes at Z = 9.2 mm remain open.
    for y in mount.PIN_HOLE_YS:
        assert not probe.contains((10.5, y, 9.2)), f"+X side pin hole at Y={y} blocked"
        assert not probe.contains((-10.5, y, 9.2)), f"-X side pin hole at Y={y} blocked"


@pytest.mark.parametrize("profile", ["fdm_standard", "petg"])
def test_lockout_spacer_seats_cleanly_inside_servo_mount_base(profile: str):
    """SpringSeatWasher(height=7.00) seats at Z_world=13.00->20.00 mm with 0.000 mm^3 overlap."""
    mount = ServoMountBase(profile=profile)
    crown = ShaftCrown(servo_profile="SG90", profile=profile)
    body = ShaftBody(profile=profile)
    spacer = SpringSeatWasher(height=7.00, profile=profile)

    assert spacer.solid.solid_count == 1 and is_valid_solid(spacer.solid)
    assert spacer.assembled_solid().solid_count == 1 and is_valid_solid(spacer.assembled_solid())

    cy = mount.SERVO_CENTER_Y
    crown_world = crown.assembled_solid().translate((0.0, cy, SERVO_COLLAR_TOP_Z))
    body_world = body.assembled_solid().translate((0.0, cy, SERVO_COLLAR_TOP_Z + crown.disc_height))
    spacer_world = spacer.assembled_solid().translate((0.0, cy, SpringSeatWasher.SEATED_Z_BOTTOM))

    bb = spacer_world.bounding_box()
    assert bb.zmin == pytest.approx(13.00, abs=1e-4)
    assert bb.zmax == pytest.approx(20.00, abs=1e-4)
    assert mount.SPRING_CEILING_Z - bb.zmax == pytest.approx(0.20, abs=1e-4)

    # Positive controls: lifting past the 0.20 mm axial clearance hits the 20.20 mm mount ceiling,
    # and dropping -0.02 mm hits ShaftBody's 44 deg flare.
    assert mount.solid.intersect(spacer_world.translate((0.0, 0.0, 0.30))).volume > 1.0
    assert body_world.intersect(spacer_world.translate((0.0, 0.0, -0.02))).volume > 0.01

    # Seated fit: strictly zero boolean overlap against mount, body, and crown.
    assert spacer_world.intersect(mount.solid).volume == pytest.approx(0.0, abs=1e-4)
    assert spacer_world.intersect(body_world).volume == pytest.approx(0.0, abs=1e-4)
    assert spacer_world.intersect(crown_world).volume == pytest.approx(0.0, abs=1e-4)

    # Kinematic slip-lockout check: within the 0.20 mm running clearance (theta=2 deg -> 0.108 mm lift)
    # the spacer clears the ceiling; past ~3.7 deg (theta=10 deg, 60 deg) the ceiling hard-blocks cam lift.
    lift_2 = cam_v_lift_for_angle(2.0, cam_lift=crown.cam_lift, lobes=crown.cam_lobes)
    assert spacer_world.translate((0.0, 0.0, lift_2)).intersect(mount.solid).volume == pytest.approx(
        0.0, abs=1e-4
    )
    for blocked_deg in (10.0, 60.0):
        lift_blocked = cam_v_lift_for_angle(
            blocked_deg, cam_lift=crown.cam_lift, lobes=crown.cam_lobes
        )
        inter_vol = spacer_world.translate((0.0, 0.0, lift_blocked)).intersect(mount.solid).volume
        assert inter_vol > 5.0, (
            f"Expected hard ceiling lockout at theta={blocked_deg} deg, got {inter_vol:.3f} mm^3"
        )

    # Also verify the 0.10 mm-layer lockout height (7.10 mm -> Z_world = 13.00 -> 20.10 mm).
    spacer_fine = SpringSeatWasher(height=7.10, profile=profile)
    spacer_fine_world = spacer_fine.assembled_solid().translate(
        (0.0, cy, SpringSeatWasher.SEATED_Z_BOTTOM)
    )
    bb_fine = spacer_fine_world.bounding_box()
    assert bb_fine.zmin == pytest.approx(13.00, abs=1e-4)
    assert bb_fine.zmax == pytest.approx(20.10, abs=1e-4)
    assert spacer_fine_world.intersect(mount.solid).volume == pytest.approx(0.0, abs=1e-4)
    assert spacer_fine_world.intersect(body_world).volume == pytest.approx(0.0, abs=1e-4)
    assert spacer_fine_world.intersect(crown_world).volume == pytest.approx(0.0, abs=1e-4)


# ── 5. Assembly & demo smoke checks ──────────────────────────────────────────


def test_shaft_with_saver_assemble_and_demos():
    """shaft_with_saver.assemble() and class demo() methods return valid named pieces."""
    pieces_3 = assemble(servo_profile="SPMSA370", profile="petg")
    assert [name for _, name, _ in pieces_3] == ["ShaftCrown", "ShaftBody", "SpringSeatWasher"]
    for sol, _name, _color in pieces_3:
        assert sol.solid_count == 1 and is_valid_solid(sol)

    pieces_5 = assemble(
        servo_profile="SG90",
        profile="fdm_standard",
        include_mount=True,
    )
    assert [name for _, name, _ in pieces_5] == [
        "ShaftCrown",
        "ShaftBody",
        "SpringSeatWasher",
        "ServoMountBase",
        "ServoMountClamp",
    ]

    pieces_6 = assemble(
        servo_profile="SG90",
        profile="fdm_standard",
        deflection_deg=20.0,
        include_mount=True,
        include_servo=True,
    )
    assert [name for _, name, _ in pieces_6] == [
        "ShaftCrown",
        "ShaftBody",
        "SpringSeatWasher",
        "ServoMountBase",
        "ServoMountClamp",
        "Sg90Servo",
    ]
    for sol, _name, _color in pieces_6:
        assert sol.solid_count == 1 and sol.volume > 0.0

    # Clamp clears Base, all saver pieces, and Sg90Servo (with positive controls).
    crown_s, body_s, washer_s, base_s, clamp_s, servo_s = [s for s, _, _ in pieces_6]
    assert clamp_s.intersect(base_s).volume == pytest.approx(0.0, abs=1e-4)
    assert clamp_s.intersect(crown_s).volume == pytest.approx(0.0, abs=1e-4)
    assert clamp_s.intersect(body_s).volume == pytest.approx(0.0, abs=1e-4)
    assert clamp_s.intersect(washer_s).volume == pytest.approx(0.0, abs=1e-4)
    assert clamp_s.intersect(servo_s).volume == pytest.approx(0.0, abs=1e-4)
    # Positive controls: shifting Clamp +1.0 mm in Z engages Base dovetail interlock,
    # and shifting Clamp -0.5 mm in Y hits Base's rear wall.
    assert clamp_s.translate((0.0, 0.0, 1.0)).intersect(base_s).volume > 10.0
    assert clamp_s.translate((0.0, -0.5, 0.0)).intersect(base_s).volume > 10.0

    for cls in (ShaftCrown, ShaftBody, SpringSeatWasher):
        demo_pieces = cls.demo()
        assert len(demo_pieces) == 1
        assert demo_pieces[0][0].solid_count == 1

    kit_demo = ServoSaverKit.demo()
    assert [name for _, name, _ in kit_demo] == [
        "ServoMountBase",
        "ServoMountClamp",
        "ShaftCrown",
        "ShaftBody",
        "SpringSeatWasher",
    ]
    for sol, _name, _color in kit_demo:
        assert sol.solid_count == 1 and is_valid_solid(sol)
