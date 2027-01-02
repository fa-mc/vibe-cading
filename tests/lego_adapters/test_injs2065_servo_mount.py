# SPDX-License-Identifier: Apache-2.0

"""Comprehensive tests for the INJORA INJS2065 servo, 2-piece mount & 3-lobe servo saver.

Covers:
1. ``Injs2065Servo`` reference solid (both 7 kg default and 9 kg PRO variants),
   open-ended M2 U-slot tabs at exact 27.0 mm pitch, ``PartProtocol`` &
   ``CutterProtocol`` conformance, ``to_cutter()`` dimensions, and guards.
2. ``Injs2065ServoMountBase``, ``Injs2065ServoMountClamp``, and
   ``Injs2065ServoMountAssembly`` manifold validity, ``AssemblyProtocol``,
   exact bboxes (upright, bed-ready ``.print_solid()``, zero-overlap
   ``.print_plate()``), profile propagation (``fdm_standard``, ``petg``,
   ``resin_precise``), volume monotonicity, and parameter validation guards.
3. Exact feature geometry: 12-hole LEGO Technic 8 mm grid (4 top corner dual-CB
   + 45 deg bed-chamfer pin holes, 4 top mid-edge axle holes at ``Z=15.2..23.2``,
   4 horizontal side pin holes at ``Z=11.2`` preserving the exact 12.0 mm =
   1.5-stud grid), ``Z=22.2`` spring ceiling + ``R=3.75`` exit bore, ``6.60 mm``
   open-bottom servo cavity (``X in [-6.85, +6.85]``, ``Y_front=-11.65``),
   straight ``6.6 mm`` lower rear skirt + ``<= 43.5 deg`` corner bevel,
   45 deg horizontal Y-dovetails with ``>= 1.90 mm`` roof below side pin CB,
   tactile snap-detents, ``R=9.5`` curved rear tail enclosing 7 kg & PRO rear
   tabs, and profile-compensated M2 self-tapping pilot bores via
   ``ClearanceHole`` shifted ``0.20 mm`` outward along the open U-slots
   (``27.4 mm`` pitch, ``>= 0.95 mm`` front wall, ``>= 1.00 mm`` rear wall).
4. Positive-controlled kinematic interlock & interference sweeps across Base +
   Clamp, 7 kg & PRO servos, and the matched ``INJS2065`` 3-lobe servo saver
   (``ShaftCrown(servo_profile="INJS2065")`` + unmodified ``ShaftBody`` +
   unmodified ``SpringSeatWasher`` + ``shaft_with_saver.assemble()`` + rigid
   lockout spacer).
5. Automated DfAM-FDM verification (``run_dfam_check``) on
   ``Injs2065ServoMountBase.print_solid()``, ``Injs2065ServoMountClamp.solid``,
   and ``ShaftCrown(servo_profile="INJS2065").solid`` across ``fdm_standard``
   and ``petg``.
"""

from __future__ import annotations

import math

import pytest

from tests._geom_probe import SolidProbe, is_valid_solid
from vibe_cading.geometry import Solid
from vibe_cading.lego.constants import PIN_HOLE_DIAMETER
from vibe_cading.lego_adapters.servos.cam_utils import cam_v_lift_for_angle
from vibe_cading.lego_adapters.servos.injs2065 import (
    Injs2065ServoMountAssembly,
    Injs2065ServoMountBase,
    Injs2065ServoMountClamp,
)
from vibe_cading.lego_adapters.servos.shaft_body import ShaftBody
from vibe_cading.lego_adapters.servos.shaft_crown import ShaftCrown
from vibe_cading.lego_adapters.servos.shaft_with_saver import (
    INJS2065_CROWN_BASE_Z,
    ServoSaverKit,
    assemble,
)
from vibe_cading.lego_adapters.servos.spring_seat_washer import SpringSeatWasher
from vibe_cading.print_settings import resolve_profile
from vibe_cading.protocols import AssemblyProtocol, CutterProtocol, PartProtocol
from vibe_cading.rc.servo import Injs2065Servo
from vibe_cading.tools.dfam_check import check_wall_thickness, run_dfam_check


def _make_pro_servo() -> Injs2065Servo:
    """Build the INJORA INJS2065 PRO 9 kg reference solid."""
    return Injs2065Servo(
        body_height=25.9,
        tab_thickness=2.55,
        tab_protrusion=3.5,
        shaft_height=3.9,
    )


# ── 1. Injs2065Servo reference solid & cutter ────────────────────────────────


def test_injs2065_servo_7kg_and_pro_geometry_and_cutter():
    """Injs2065Servo matches official 7 kg & PRO dimensions, U-slot tabs, and CutterProtocol."""
    srv_7kg = Injs2065Servo()
    srv_pro = _make_pro_servo()

    assert isinstance(srv_7kg, PartProtocol)
    assert isinstance(srv_7kg, CutterProtocol)
    assert srv_7kg.solid.solid_count == 1 and is_valid_solid(srv_7kg.solid)
    assert srv_pro.solid.solid_count == 1 and is_valid_solid(srv_pro.solid)

    # 7 kg bbox & datums
    bb7 = srv_7kg.solid.bounding_box()
    assert bb7.xmin == pytest.approx(-6.5, abs=1e-4)
    assert bb7.xmax == pytest.approx(6.5, abs=1e-4)
    assert bb7.ymin == pytest.approx(-9.2, abs=1e-4)   # -5.8 - 3.4
    assert bb7.ymax == pytest.approx(20.6, abs=1e-4)   # +17.2 + 3.4 (29.8 mm span)
    assert bb7.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb7.zmax == pytest.approx(30.0, abs=1e-4)
    assert srv_7kg.tab_top_z == pytest.approx(19.5, abs=1e-6)
    assert srv_7kg.total_height == pytest.approx(30.0, abs=1e-6)

    # PRO bbox & datums
    bbp = srv_pro.solid.bounding_box()
    assert bbp.ymin == pytest.approx(-9.3, abs=1e-4)   # -5.8 - 3.5
    assert bbp.ymax == pytest.approx(20.7, abs=1e-4)   # +17.2 + 3.5 (30.0 mm span)
    assert bbp.zmax == pytest.approx(29.8, abs=1e-4)
    assert srv_pro.tab_top_z == pytest.approx(19.55, abs=1e-6)

    # Open-ended M2 U-slots at exact 27.0 mm pitch (Y = -7.8 and +19.2 in servo-local coords)
    probe = SolidProbe(srv_7kg.solid)
    for y_slot in (-7.8, -9.0, 19.2, 20.4):
        assert not probe.contains((0.0, y_slot, 18.25)), f"U-slot blocked at Y={y_slot}"
    # Solid ear walls flanking the Ø 2.2 mm U-slot (|X| in [1.1, 6.5])
    for sx in (-1.0, 1.0):
        assert probe.contains((sx * 4.0, -7.8, 18.25))
        assert probe.contains((sx * 4.0, 19.2, 18.25))
    # Ø 5.9 mm (R=2.95) 25T spline stub with M3 center bore (R=1.25)
    spline_ivs = probe.ray_intervals((0.0, 0.0, 28.0), (1.0, 0.0, 0.0), 0.0, 5.0)
    assert len(spline_ivs) == 1
    assert spline_ivs[0][0] == pytest.approx(1.25, abs=1e-3)
    assert spline_ivs[0][1] == pytest.approx(2.95, abs=1e-3)

    # Cutter dimensions cover both 7 kg and PRO upper cases cleanly.
    cutter = srv_7kg.to_cutter()
    assert cutter.solid_count == 1 and is_valid_solid(cutter)
    bbc = cutter.bounding_box()
    assert bbc.xmin == pytest.approx(-6.85, abs=1e-4)
    assert bbc.xmax == pytest.approx(6.85, abs=1e-4)
    assert bbc.ymin == pytest.approx(-6.05, abs=1e-4)  # -5.8 - 0.25 -> -11.65 world
    assert bbc.ymax == pytest.approx(17.45, abs=1e-4)  # +17.2 + 0.25 -> +11.85 world
    # Body top of cutter at Z = 25.8 + 0.30 = 26.10 -> 6.60 mm above tab top (19.50)
    c_probe = SolidProbe(cutter)
    z_ivs = c_probe.ray_intervals((5.5, 5.0, 0.0), (0.0, 0.0, 1.0), 0.0, 30.0)
    assert len(z_ivs) == 1
    assert z_ivs[0][1] == pytest.approx(26.10, abs=1e-3)

    with pytest.raises(ValueError, match="body_width"):
        Injs2065Servo(body_width=0.0)
    with pytest.raises(ValueError, match="collar_height"):
        Injs2065Servo(collar_height=26.0)
    with pytest.raises(ValueError, match="tab_hole_r"):
        Injs2065Servo(tab_hole_r=7.0)
    with pytest.raises(ValueError, match="cutter_clearance"):
        Injs2065Servo(cutter_clearance=-0.1)


# ── 2. Mount manifold validity, bboxes, profile propagation & guards ─────────


@pytest.mark.parametrize("profile", ["fdm_standard", "petg", "resin_precise"])
def test_injs2065_mount_valid_bboxes_and_profile_propagation(profile: str):
    """Base, Clamp, and Assembly are valid manifolds with exact bboxes across profiles."""
    prof = resolve_profile(profile)
    asm = Injs2065ServoMountAssembly(profile=profile)
    base = asm.base
    clamp = asm.clamp

    assert isinstance(base, PartProtocol)
    assert isinstance(clamp, PartProtocol)
    assert isinstance(asm, PartProtocol)
    assert isinstance(asm, AssemblyProtocol)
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

    # Base upright (.solid) bbox: 24 x 24 x 23.2 mm (+2.0 mm over SG90).
    bb_b = s_base.bounding_box()
    assert bb_b.xmin == pytest.approx(-12.0, abs=1e-4)
    assert bb_b.xmax == pytest.approx(12.0, abs=1e-4)
    assert bb_b.ymin == pytest.approx(-17.6, abs=1e-4)
    assert bb_b.ymax == pytest.approx(6.4, abs=1e-4)
    assert bb_b.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb_b.zmax == pytest.approx(23.2, abs=1e-4)

    # Base print-ready (.print_solid()) bbox: flat top LEGO face on Z=0.
    bb_bp = s_base_print.bounding_box()
    assert bb_bp.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb_bp.zmax == pytest.approx(23.2, abs=1e-4)
    assert bb_bp.ymin == pytest.approx(-6.4, abs=1e-4)
    assert bb_bp.ymax == pytest.approx(17.6, abs=1e-4)

    # Clamp (.solid) bbox: sits flat on Z=0 ready to print.
    bb_c = s_clamp.bounding_box()
    assert bb_c.xmin == pytest.approx(-12.0, abs=1e-4)
    assert bb_c.xmax == pytest.approx(12.0, abs=1e-4)
    assert bb_c.ymin == pytest.approx(Injs2065ServoMountBase.DOVETAIL_RAIL_Y_END, abs=1e-4)
    assert bb_c.ymax == pytest.approx(17.4, abs=1e-4)
    assert bb_c.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb_c.zmax == pytest.approx(6.6, abs=1e-4)

    # Assembly (.solid, .assembly_pieces()) and zero-overlap .print_plate().
    assert asm.solid.solid_count == 2
    pieces = asm.assembly_pieces()
    assert [name for _, name, _ in pieces] == [
        "Injs2065ServoMountBase",
        "Injs2065ServoMountClamp",
    ]
    plate = asm.print_plate(gap=6.0)
    assert plate.solid_count == 2
    p_sols = plate.solids()
    assert p_sols[0].intersect(p_sols[1]).volume == pytest.approx(0.0, abs=1e-6)
    for ps in p_sols:
        assert ps.bounding_box().zmin == pytest.approx(0.0, abs=1e-4)
    assert p_sols[1].bounding_box().ymin - p_sols[0].bounding_box().ymax == pytest.approx(
        6.0, abs=1e-3
    )

    # Side-wall Technic pin hole bore tracks profile.slip.radial at Z=11.2.
    expected_bore_r = PIN_HOLE_DIAMETER / 2.0 + prof.slip.radial
    probe = SolidProbe(s_base)
    z_pos_ivs = probe.ray_intervals((9.0, 2.4, 11.2), (0.0, 0.0, 1.0), 0.0, 4.0)
    assert len(z_pos_ivs) >= 1
    assert z_pos_ivs[0][0] == pytest.approx(expected_bore_r, abs=1e-3)

    # Dovetail slot top Z tracks profile.slip.axial (0.20 mm grid for FDM).
    expected_slot_z = {"fdm_standard": 6.0, "petg": 6.2, "resin_precise": 5.85}[profile]
    assert base.dovetail_slot_top_z == pytest.approx(expected_slot_z, abs=1e-4)


def test_injs2065_mount_volume_ordering_custom_cavity_and_guards():
    """Looser profiles widen bores/slots; custom cavity and validation guards work."""
    v_base_petg = Injs2065ServoMountBase(profile="petg").solid.volume
    v_base_fdm = Injs2065ServoMountBase(profile="fdm_standard").solid.volume
    v_base_resin = Injs2065ServoMountBase(profile="resin_precise").solid.volume
    assert v_base_petg < v_base_fdm < v_base_resin

    v_clamp_petg = Injs2065ServoMountClamp(profile="petg").solid.volume
    v_clamp_fdm = Injs2065ServoMountClamp(profile="fdm_standard").solid.volume
    v_clamp_resin = Injs2065ServoMountClamp(profile="resin_precise").solid.volume
    assert v_clamp_petg < v_clamp_fdm < v_clamp_resin

    # Custom cavity depth, non-default outer_size / servo_center_y & rear_corner_r build cleanly.
    b_custom = Injs2065ServoMountBase(cavity_depth=6.8, profile="fdm_standard")
    assert b_custom.solid.solid_count == 1 and is_valid_solid(b_custom.solid)
    for r in (0.0, 4.0, 9.5):
        c = Injs2065ServoMountClamp(rear_corner_r=r, profile="fdm_standard")
        assert c.solid.solid_count == 1 and is_valid_solid(c.solid)

    # Non-default outer_size and servo_center_y stay aligned between Base, cavity_front_y, and Clamp.
    for kw in ({"outer_size": 26.0}, {"servo_center_y": -5.0}, {"servo_center_y": -6.0}):
        pieces = Injs2065ServoMountBase.demo(profile="fdm_standard", **kw)
        assert pieces[0][0].intersect(pieces[1][0]).volume == pytest.approx(0.0, abs=1e-4)
    b_shift = Injs2065ServoMountBase(servo_center_y=-6.0, profile="fdm_standard")
    assert b_shift.cavity_front_y == pytest.approx(-12.05, abs=1e-4)
    p_shift = SolidProbe(b_shift.solid)
    y_f_ivs = p_shift.ray_intervals((0.0, -6.0, 3.0), (0.0, -1.0, 0.0), 0.0, 12.0)
    assert (-6.0 - y_f_ivs[0][0]) == pytest.approx(b_shift.cavity_front_y, abs=1e-3)

    # Unrecognized servo_profile warns clearly instead of silently mis-sizing the crown.
    with pytest.warns(UserWarning, match="Unknown servo_profile"):
        fallback_crown = ShaftCrown(servo_profile="injs2065", profile="fdm_standard")
    assert fallback_crown.disc_height == pytest.approx(ShaftCrown.DISC_HEIGHT)

    with pytest.raises(ValueError, match="outer_size"):
        Injs2065ServoMountBase(outer_size=0.0, profile="fdm_standard")
    with pytest.raises(ValueError, match="outer_size"):
        Injs2065ServoMountBase(outer_size=20.0, profile="fdm_standard")
    with pytest.raises(ValueError, match="corner_r"):
        Injs2065ServoMountBase(corner_r=12.0, profile="fdm_standard")
    with pytest.raises(ValueError, match="SPRING_CEILING_Z"):
        Injs2065ServoMountBase(total_height=21.0, profile="fdm_standard")
    with pytest.raises(ValueError, match="top_plate_z"):
        Injs2065ServoMountBase(top_plate_z=23.2, profile="fdm_standard")
    with pytest.raises(ValueError, match="cavity_depth"):
        Injs2065ServoMountBase(cavity_depth=0.0, profile="fdm_standard")
    with pytest.raises(ValueError, match="side pin counterbore"):
        Injs2065ServoMountBase(pin_hole_z=9.0, profile="fdm_standard")

    with pytest.raises(ValueError, match="outer_x"):
        Injs2065ServoMountClamp(outer_x=6.0, profile="fdm_standard")
    with pytest.raises(ValueError, match="arm_inner_x"):
        Injs2065ServoMountClamp(arm_inner_x=8.2, profile="fdm_standard")
    with pytest.raises(ValueError, match="outer_x"):
        Injs2065ServoMountClamp(outer_x=10.8, profile="fdm_standard")
    with pytest.raises(ValueError, match="rear_corner_r"):
        Injs2065ServoMountClamp(rear_corner_r=-1.0, profile="fdm_standard")
    with pytest.raises(ValueError, match="base_rear_y"):
        Injs2065ServoMountClamp(base_rear_y=3.0, profile="fdm_standard")
    with pytest.raises(ValueError, match="base_rear_y"):
        Injs2065ServoMountClamp(base_rear_y=11.5, profile="fdm_standard")
    with pytest.raises(ValueError, match="gap"):
        Injs2065ServoMountAssembly(profile="fdm_standard").print_plate(gap=0.0)


# ── 3. Exact LEGO grid, cavity, dovetail, detent, rear tail & M2 screw bores ─


@pytest.mark.parametrize("profile", ["fdm_standard", "petg"])
def test_injs2065_mount_exact_lego_grid_cavity_dovetails_and_screws(profile: str):
    """Verify exact 12-hole LEGO grid, 6.60 mm cavity, dovetails, detent & 27 mm M2 screws."""
    prof = resolve_profile(profile)
    base = Injs2065ServoMountBase(profile=profile)
    clamp = Injs2065ServoMountClamp(profile=profile)
    p_base = SolidProbe(base.solid)
    p_print = SolidProbe(base.print_solid())
    p_clamp = SolidProbe(clamp.solid)

    cy = base.SERVO_CENTER_Y
    expected_bore_r = PIN_HOLE_DIAMETER / 2.0 + prof.slip.radial
    cb_r = 3.10

    # 1. Exact 12.0 mm = 1.5-stud side-to-top LEGO grid; 1.00 mm spring ceiling (Z=22.2..23.2).
    assert base.TOTAL_HEIGHT - base.PIN_HOLE_Z == pytest.approx(12.0)
    z_ceil = p_base.ray_intervals((4.45, cy, 0.0), (0.0, 0.0, 1.0), 17.0, 23.5)
    assert len(z_ceil) == 1
    assert z_ceil[0][0] == pytest.approx(22.20, abs=1e-3)
    assert z_ceil[0][1] == pytest.approx(23.20, abs=1e-3)
    x_exit = p_base.ray_intervals((0.0, cy, 22.70), (1.0, 0.0, 0.0), 0.0, 8.0)
    assert len(x_exit) >= 1 and x_exit[0][0] == pytest.approx(3.75, abs=1e-3)

    # 2. All 12 LEGO Technic holes open at exact positions (4 top pin, 4 top axle, 4 side pin).
    for x_a, y_a in base.TOP_PIN_POSITIONS:
        y_p = -y_a
        assert not p_base.contains((x_a, y_a, 19.0))
        r_bed_cb = p_print.ray_intervals((x_a, y_p, 0.5), (1.0, 0.0, 0.0), 0.0, 4.0)[0][0]
        r_mid = p_print.ray_intervals((x_a, y_p, 4.0), (1.0, 0.0, 0.0), 0.0, 4.0)[0][0]
        r_far_cb = p_print.ray_intervals((x_a, y_p, 7.5), (1.0, 0.0, 0.0), 0.0, 4.0)[0][0]
        assert r_bed_cb == pytest.approx(cb_r, abs=1e-3)
        assert r_mid == pytest.approx(expected_bore_r, abs=1e-3)
        assert r_far_cb == pytest.approx(cb_r, abs=1e-3)
    for x_a, y_a in ((0.0, 2.4), (0.0, -13.6), (-8.0, -5.6), (8.0, -5.6)):
        assert not p_base.contains((x_a, y_a, 19.0))
        assert not p_base.contains((x_a, y_a, 23.0))
    for sx in (-1.0, 1.0):
        for y_a in base.PIN_HOLE_YS:
            assert not p_base.contains((sx * 10.5, y_a, base.PIN_HOLE_Z))

    # 3. Open-bottom servo cavity: X in [-6.85, +6.85], Y_front = -11.65, Z = 0 -> 6.60.
    x_cav = p_base.ray_intervals((0.0, 0.0, 3.0), (1.0, 0.0, 0.0), 0.0, 12.0)
    assert x_cav[0][0] == pytest.approx(6.85, abs=1e-3)
    y_cav_f = p_base.ray_intervals((0.0, -5.6, 3.0), (0.0, -1.0, 0.0), 0.0, 12.0)
    assert (-5.6 - y_cav_f[0][0]) == pytest.approx(-11.65, abs=1e-3)
    z_cav = p_base.ray_intervals((5.5, 2.0, 0.0), (0.0, 0.0, 1.0), 0.0, 10.0)
    assert z_cav[0][0] == pytest.approx(6.60, abs=1e-3)

    # 4. Straight 6.6 mm lower rear skirt + <= 43.5 deg corner bevel (Z = 6.6 -> 8.4)
    #    and solid dovetail roof >= 1.90 mm below side-pin CB (Z = 8.10).
    for sx in (-1.0, 1.0):
        assert p_base.contains((sx * 11.5, 5.9, 3.0))
        assert not p_base.contains((sx * 11.5, 5.9, 18.0))
        assert p_base.contains((sx * 11.4, 5.8, 7.1))
        assert not p_base.contains((sx * 11.4, 5.8, 8.2))

    cb_bot_z = base.pin_hole_z - cb_r  # 8.10 mm
    assert cb_bot_z - base.dovetail_slot_top_z >= 1.90 - 1e-6
    roof_ivs = p_base.ray_intervals(
        (9.3, 2.4, base.dovetail_slot_top_z - 0.5), (0.0, 0.0, 1.0), 0.0, 5.0
    )
    assert (roof_ivs[0][1] - roof_ivs[0][0]) >= 1.90 - 1e-6

    # 5. Profile-compensated M2 self-tapping pilot bores shifted 0.20 mm outward
    #    along the open-ended U-slots (27.4 mm pitch: Y = -13.6 & +13.8).
    expected_m2_r = 0.80 + prof.free.radial
    assert base.bottom_screw_r == pytest.approx(expected_m2_r)
    assert clamp.rear_screw_r == pytest.approx(expected_m2_r)
    assert clamp.REAR_SCREW_Y - base.BOTTOM_SCREW_Y == pytest.approx(27.4)
    # Front blind M2 bore (Z = 0 -> 9.0) with >= 0.95 mm wall to cavity front (-11.65)
    assert not p_base.contains((0.0, -13.6, 4.0))
    assert not p_base.contains((0.0, -13.6, 8.8))
    assert p_base.contains((0.0, -13.6, 9.2))
    front_bore_x = p_base.ray_intervals((0.0, -13.6, 4.0), (1.0, 0.0, 0.0), 0.0, 5.0)
    assert front_bore_x[0][0] == pytest.approx(expected_m2_r, abs=1e-3)
    front_wall_ivs = p_base.ray_intervals((0.0, -13.6, 4.0), (0.0, 1.0, 0.0), 0.0, 5.0)
    expected_front_wall = (-11.65 - (-13.6)) - expected_m2_r
    assert (front_wall_ivs[0][1] - front_wall_ivs[0][0]) == pytest.approx(
        expected_front_wall, abs=1e-3
    )
    assert expected_front_wall >= 0.95 - 1e-6

    # Rear M2 through-bore (Z = 0 -> 6.6) with >= 1.00 mm wall to INNER_CUTOUT_Y (11.80)
    assert not p_clamp.contains((0.0, 13.8, 0.2))
    assert not p_clamp.contains((0.0, 13.8, 6.4))
    rear_bore_x = p_clamp.ray_intervals((0.0, 13.8, 3.0), (1.0, 0.0, 0.0), 0.0, 5.0)
    assert rear_bore_x[0][0] == pytest.approx(expected_m2_r, abs=1e-3)
    rear_wall_ivs = p_clamp.ray_intervals((0.0, 13.8, 3.0), (0.0, -1.0, 0.0), 0.0, 5.0)
    expected_rear_wall = (13.8 - 11.80) - expected_m2_r
    assert (rear_wall_ivs[0][1] - rear_wall_ivs[0][0]) == pytest.approx(
        expected_rear_wall, abs=1e-3
    )
    assert expected_rear_wall >= 1.00 - 1e-6

    # Direct geometric check: Ø 2.0 mm M2 screw shanks at (0, -13.6) and (0, +13.8)
    # pass cleanly through BOTH 7 kg and PRO open-ended U-slots (zero clash), with
    # a falsifiable positive control shifted +0.5 mm in X into the tab ear.
    from vibe_cading._b123d_utils import require_build123d

    _bd = require_build123d("test_injs2065_m2_uslot_clearance")
    for srv_ref in (Injs2065Servo(), _make_pro_servo()):
        sw = srv_ref.solid.translate((0.0, cy, -srv_ref.tab_top_z))
        for sy in (base.BOTTOM_SCREW_Y, clamp.REAR_SCREW_Y):
            m2_shank = Solid.from_native(
                _bd.Pos(0.0, sy, -4.0)
                * _bd.Cylinder(
                    radius=1.0,
                    height=10.0,
                    align=(_bd.Align.CENTER, _bd.Align.CENTER, _bd.Align.MIN),
                )
            )
            assert sw.intersect(m2_shank).volume == pytest.approx(0.0, abs=1e-4)
            assert sw.intersect(m2_shank.translate((0.5, 0.0, 0.0))).volume > 0.2

    # Curved R = 9.5 rear tail encloses BOTH 7 kg (±6.50, 15.00) and PRO (±6.50, 15.10) tabs.
    for sx in (-1.0, 1.0):
        assert p_clamp.contains((sx * 6.50, 15.00, 3.0))
        assert p_clamp.contains((sx * 6.50, 15.10, 3.0))
        assert not p_clamp.contains((sx * 10.2, 15.5, 3.0))
        # Flat front mating face at Y = 6.4 + slip.radial
        assert p_clamp.contains((sx * 11.5, 6.4 + prof.slip.radial + 0.03, 3.0))
        assert not p_clamp.contains((sx * 11.5, 6.4 + prof.slip.radial - 0.03, 3.0))


# ── 4. Kinematic interlock, 7 kg / PRO servo fit & 3-lobe saver sweep ────────


@pytest.mark.parametrize("profile", ["fdm_standard", "petg", "resin_precise"])
def test_injs2065_mount_kinematic_interlock_and_detent(profile: str):
    """Zero seated interference + strong ±Z mechanical interlock + tactile +Y detent snap."""
    asm = Injs2065ServoMountAssembly(profile=profile)
    base = asm.base.solid
    clamp = asm.clamp.solid

    assert base.intersect(clamp).volume == pytest.approx(0.0, abs=1e-4)
    assert base.intersect(clamp.translate((0.0, 0.0, -1.0))).volume > 8.0
    assert base.intersect(clamp.translate((0.0, 0.0, +1.0))).volume > 14.0
    assert base.intersect(clamp.translate((0.0, -0.5, 0.0))).volume > 15.0
    assert base.intersect(clamp.translate((0.0, +0.8, 0.0))).volume > 0.05
    assert base.intersect(clamp.translate((0.0, +6.0, 0.0))).volume == pytest.approx(
        0.0, abs=1e-4
    )


@pytest.mark.parametrize("profile", ["fdm_standard", "petg"])
def test_injs2065_full_assembly_kinematic_sweep_and_lockout(profile: str):
    """Zero interference for Base & Clamp vs 7 kg/PRO servos and INJS2065 saver (0..60 deg)."""
    asm = Injs2065ServoMountAssembly(profile=profile)
    base = asm.base.solid
    clamp = asm.clamp.solid
    srv_7kg = Injs2065Servo()
    srv_pro = _make_pro_servo()
    crown = ShaftCrown(servo_profile="INJS2065", profile=profile)
    body = ShaftBody(profile=profile)
    washer = SpringSeatWasher(profile=profile)

    # Verify INJS2065 crown preset geometry (leaving SG90 defaults untouched).
    prof = asm.profile
    expected_spline_r = 3.00 + prof.slip.radial
    expected_m3_r = 1.50 + prof.free.radial
    assert crown.spline_teeth == 25
    assert crown.spline_tooth_depth == pytest.approx(0.24)
    assert crown.spline_bore_r == pytest.approx(expected_spline_r)
    assert crown.disc_height == pytest.approx(5.40)
    assert crown.inner_disk_height == pytest.approx(7.20)
    assert crown.pilot_nose_chamfer == pytest.approx(0.20)
    assert crown.pilot_top_z == pytest.approx(7.40)
    assert crown.spline_socket_depth == pytest.approx(3.20)
    assert crown.shaft_bore_r == pytest.approx(expected_m3_r)
    assert crown.screw_countersink_r == pytest.approx(2.65)
    expected_cone_top = 3.20 + math.ceil((expected_spline_r - expected_m3_r) / 0.2 - 1e-9) * 0.2
    assert crown.internal_cone_top_z == pytest.approx(expected_cone_top)
    # Smooth-bore override uses nominal 2.95 + profile.press.radial.
    smooth_crown = ShaftCrown(servo_profile="INJS2065", spline_teeth=0, profile=profile)
    assert smooth_crown.spline_teeth == 0
    assert smooth_crown.spline_bore_r == pytest.approx(2.95 + prof.press.radial)
    assert smooth_crown.solid.solid_count == 1
    sg90_crown = ShaftCrown(servo_profile="SG90", profile=profile)
    assert sg90_crown.disc_height == pytest.approx(1.80)
    assert sg90_crown.spline_bore_r == pytest.approx(2.30)
    assert sg90_crown.spline_teeth == 0
    assert sg90_crown.screw_countersink_r == pytest.approx(0.0)
    assert sg90_crown.pilot_top_z == pytest.approx(4.20)

    cy = asm.base.servo_center_y
    s7_world = srv_7kg.solid.translate((0.0, cy, -srv_7kg.tab_top_z))
    spro_world = srv_pro.solid.translate((0.0, cy, -srv_pro.tab_top_z))
    crown_world = crown.assembled_solid().translate((0.0, cy, INJS2065_CROWN_BASE_Z))

    z_body_rest = INJS2065_CROWN_BASE_Z + crown.disc_height  # 12.30 mm
    z_washer_bot_rest = z_body_rest + 2.70                   # 15.00 mm
    body_asm = body.assembled_solid()
    washer_asm = washer.assembled_solid()

    # Positive controls confirming intersection checks are falsifiable:
    assert base.intersect(s7_world.translate((1.0, 0.0, 0.0))).volume > 50.0
    assert clamp.intersect(spro_world.translate((0.0, 1.0, 0.0))).volume > 5.0
    assert base.intersect(body_asm.translate((0.50, cy, z_body_rest))).volume > 0.5
    assert (
        base.intersect(washer_asm.translate((0.0, cy, asm.base.SPRING_CEILING_Z - 0.2))).volume
        > 5.0
    )
    # Profile-cleared 25T spline socket: outer valleys (R = 2.95 + slip.radial) clear
    # nominal Ø 5.90 mm (R = 2.95) steel tips while 25 inner tooth crests
    # (R_tip = R_valley - 0.24 < 2.95) mesh positively into the spline grooves.
    assert crown_world.bounding_box().zmin == pytest.approx(6.90, abs=1e-4)
    c_probe = SolidProbe(crown.solid)
    valley_ivs = c_probe.ray_intervals((0.0, 0.0, 2.0), (1.0, 0.0, 0.0), 0.0, 6.0)
    assert valley_ivs[0][0] == pytest.approx(expected_spline_r, abs=1e-3)
    tip_ang = math.pi / 25.0
    tip_ivs = c_probe.ray_intervals(
        (0.0, 0.0, 2.0), (math.cos(tip_ang), math.sin(tip_ang), 0.0), 0.0, 6.0
    )
    assert tip_ivs[0][0] == pytest.approx(expected_spline_r - 0.24, abs=1e-3)
    # Positive tooth-crest mesh overlap against smooth R=2.95 reference spline cylinder:
    assert crown_world.intersect(s7_world).volume > 0.05
    assert crown_world.intersect(spro_world).volume > 0.05
    # Smooth-bore crown clears nominal R=2.95 spline cleanly when seated at its cone stop
    # (and shows positive cone-stop engagement when pushed 0.15 mm past the stop):
    z_stop_smooth = smooth_crown.spline_socket_depth + (
        smooth_crown.spline_bore_r - (srv_7kg.shaft_r - srv_7kg._SHAFT_TIP_CHAMFER)
    )
    z_base_smooth = (srv_7kg.total_height - srv_7kg.tab_top_z) - z_stop_smooth
    smooth_world = smooth_crown.assembled_solid().translate((0.0, cy, z_base_smooth))
    assert smooth_world.intersect(s7_world).volume == pytest.approx(0.0, abs=1e-4)
    assert smooth_world.translate((0.0, 0.0, -0.15)).intersect(s7_world).volume > 0.1

    # Screwed-down seating check for BOTH 7 kg and PRO servos: when an M3 x 8 flathead
    # screw pulls the crown down until its 45 deg internal cone meets the 0.30 mm 45 deg
    # spline tip chamfer, the crown base stays strictly above the stationary servo case
    # (zero case binding) and the screw tip clears the blind M3 bore bottom.
    from vibe_cading._b123d_utils import require_build123d
    from vibe_cading.geometry import Solid as _Solid

    _bd = require_build123d("test_injs2065_m3_csk")
    z_stop_local = crown.spline_socket_depth + (
        crown.spline_bore_r - (srv_7kg.shaft_r - srv_7kg._SHAFT_TIP_CHAMFER)
    )
    for srv_ref in (srv_7kg, srv_pro):
        spline_tip_world = srv_ref.total_height - srv_ref.tab_top_z
        case_top_world = srv_ref.body_height - srv_ref.tab_top_z
        z_base_seated = spline_tip_world - z_stop_local
        assert z_base_seated >= case_top_world + 0.19, (
            f"Screwed-down crown base {z_base_seated:.2f} too close to case {case_top_world:.2f}"
        )
        case_clip = _Solid.from_native(
            _bd.Pos(0.0, cy, -srv_ref.tab_top_z)
            * _bd.Box(
                40.0,
                40.0,
                srv_ref.body_height,
                align=(_bd.Align.CENTER, _bd.Align.CENTER, _bd.Align.MIN),
            )
        )
        srv_case = srv_ref.solid.translate((0.0, cy, -srv_ref.tab_top_z)).intersect(case_clip)
        crown_seated = crown.assembled_solid().translate((0.0, cy, z_base_seated))
        assert crown_seated.intersect(srv_case).volume == pytest.approx(0.0, abs=1e-4)

    # Max-spec DIN 7991 M3 x 8 flathead screw (Ø 6.00 x 1.70 mm head with 0.20 mm
    # cylindrical outer land + 8.00 mm overall length) seats cleanly into the crown
    # with zero clash against ShaftBody and positive tip clearance above the bore floor.
    z_csk_bot = crown.pilot_top_z - (crown.screw_countersink_r - crown.shaft_bore_r)
    z_head_top = z_csk_bot + (3.00 - crown.shaft_bore_r) + 0.20
    z_screw_tip = z_head_top - 8.00
    _screw_pts = [
        (0.0, z_screw_tip),
        (1.50, z_screw_tip),
        (1.50, z_head_top - 1.70),
        (3.00, z_head_top - 0.20),
        (3.00, z_head_top),
        (0.0, z_head_top),
    ]
    _m3x8_local = _Solid.from_native(
        _bd.revolve(
            _bd.Face(_bd.Wire.make_polygon([(r, 0.0, z) for r, z in _screw_pts], close=True)),
            axis=_bd.Axis.Z,
        )
    )
    _m3x8_world = _m3x8_local.translate((0.0, cy, INJS2065_CROWN_BASE_Z))
    assert body_asm.translate((0.0, cy, z_body_rest)).intersect(_m3x8_world).volume < 1e-4
    # Positive control: a 1.5 mm taller pan-head screw clashes with ShaftBody.
    assert body_asm.translate((0.0, cy, z_body_rest)).intersect(
        _m3x8_world.translate((0.0, 0.0, 1.5))
    ).volume > 1.0
    # Screw tip stays >= +1.0 mm above the blind M3 bore bottom on both 7 kg & PRO.
    for srv_ref in (srv_7kg, srv_pro):
        spline_tip_world = srv_ref.total_height - srv_ref.tab_top_z
        z_base_seated = spline_tip_world - z_stop_local
        bore_floor_world = spline_tip_world - srv_ref._SHAFT_BORE_DEPTH
        assert (z_base_seated + z_screw_tip) > bore_floor_world + 1.0

    # Static seated clearances:
    for sw in (s7_world, spro_world):
        assert base.intersect(sw).volume == pytest.approx(0.0, abs=1e-4)
        assert clamp.intersect(sw).volume == pytest.approx(0.0, abs=1e-4)
    assert base.intersect(crown_world).volume == pytest.approx(0.0, abs=1e-4)
    assert clamp.intersect(crown_world).volume == pytest.approx(0.0, abs=1e-4)

    # Full deflection sweep theta in [0, 10, ..., 60] deg:
    for theta_deg in range(0, 70, 10):
        lift = cam_v_lift_for_angle(theta_deg, cam_lift=crown.cam_lift, lobes=crown.cam_lobes)
        b_w = body_asm.rotate("Z", float(theta_deg)).translate((0.0, cy, z_body_rest + lift))
        w_w = washer_asm.translate((0.0, cy, z_washer_bot_rest + lift))
        assert crown_world.intersect(b_w).volume < 1e-4, f"Crown-Body clash at theta={theta_deg}"
        assert b_w.intersect(w_w).volume < 1e-4, f"Body-Washer clash at theta={theta_deg}"
        assert base.intersect(b_w).volume < 1e-4, f"Base-Body clash at theta={theta_deg}"
        assert clamp.intersect(b_w).volume < 1e-4, f"Clamp-Body clash at theta={theta_deg}"
        assert base.intersect(w_w).volume < 1e-4, f"Base-Washer clash at theta={theta_deg}"
        assert clamp.intersect(w_w).volume < 1e-4, f"Clamp-Washer clash at theta={theta_deg}"

        # Centering pilot engagement >= +0.40 mm cylindrical (+0.60 mm incl. nose) at max lift;
        # spring gap 5.80 rest / 4.40 max.
        pilot_overlap = (INJS2065_CROWN_BASE_Z + crown.inner_disk_height) - (z_body_rest + lift)
        assert pilot_overlap >= 0.40 - 1e-6
        assert (INJS2065_CROWN_BASE_Z + crown.pilot_top_z) - (z_body_rest + lift) >= 0.60 - 1e-6
        spring_gap = asm.base.SPRING_CEILING_Z - (z_washer_bot_rest + washer.height + lift)
        if theta_deg == 0:
            assert spring_gap == pytest.approx(5.80, abs=1e-4)
        assert spring_gap >= 4.40 - 1e-6

    # Rigid springless lockout spacer SpringSeatWasher(height=7.00) seats at Z=15.00..22.00 mm.
    spacer = SpringSeatWasher(height=7.00, profile=profile)
    spacer_w = spacer.assembled_solid().translate((0.0, cy, z_washer_bot_rest))
    assert spacer_w.bounding_box().zmin == pytest.approx(15.00, abs=1e-4)
    assert spacer_w.bounding_box().zmax == pytest.approx(22.00, abs=1e-4)
    assert spacer_w.intersect(base).volume == pytest.approx(0.0, abs=1e-4)
    assert spacer_w.intersect(body_asm.translate((0.0, cy, z_body_rest))).volume == pytest.approx(
        0.0, abs=1e-4
    )


def test_shaft_with_saver_assemble_injs2065_and_demo():
    """shaft_with_saver.assemble(servo_profile='INJS2065') & demo() return valid named pieces."""
    pieces_5 = assemble(
        servo_profile="INJS2065",
        profile="fdm_standard",
        include_mount=True,
    )
    assert [name for _, name, _ in pieces_5] == [
        "ShaftCrown",
        "ShaftBody",
        "SpringSeatWasher",
        "Injs2065ServoMountBase",
        "Injs2065ServoMountClamp",
    ]

    pieces_6 = assemble(
        servo_profile="INJS2065",
        profile="fdm_standard",
        deflection_deg=20.0,
        include_mount=True,
        include_servo=True,
    )
    assert [name for _, name, _ in pieces_6] == [
        "ShaftCrown",
        "ShaftBody",
        "SpringSeatWasher",
        "Injs2065ServoMountBase",
        "Injs2065ServoMountClamp",
        "Injs2065Servo",
    ]
    for sol, _name, _color in pieces_6:
        assert sol.solid_count == 1 and is_valid_solid(sol)
    # Saver parts and Clamp clear Base, Clamp, and servo cleanly at 20 deg deflection.
    crown_s, body_s, washer_s, base_s, clamp_s, servo_s = [s for s, _, _ in pieces_6]
    assert crown_s.intersect(base_s).volume < 1e-4
    assert body_s.intersect(base_s).volume < 1e-4
    assert washer_s.intersect(base_s).volume < 1e-4
    assert clamp_s.intersect(base_s).volume < 1e-4
    assert clamp_s.intersect(crown_s).volume < 1e-4
    assert clamp_s.intersect(body_s).volume < 1e-4
    assert clamp_s.intersect(washer_s).volume < 1e-4
    assert clamp_s.intersect(servo_s).volume < 1e-4
    # Positive controls: shifting Clamp +1.0 mm in Z engages Base dovetail interlock,
    # and shifting Clamp -0.5 mm in Y hits Base's rear skirt.
    assert clamp_s.translate((0.0, 0.0, 1.0)).intersect(base_s).volume > 14.0
    assert clamp_s.translate((0.0, -0.5, 0.0)).intersect(base_s).volume > 15.0

    # ServoSaverKit(servo_profile="INJS2065") composes Base + Clamp + saver (+ optional servo)
    # while Injs2065ServoMountAssembly stays strictly a 2-piece mount housing.
    kit = ServoSaverKit(servo_profile="INJS2065", profile="fdm_standard", include_servo=True)
    assert [name for _, name, _ in kit.assembly_pieces()] == [
        "Injs2065ServoMountBase",
        "Injs2065ServoMountClamp",
        "ShaftCrown",
        "ShaftBody",
        "SpringSeatWasher",
        "Injs2065Servo",
    ]
    assert kit.solid.solid_count == 6
    assert Injs2065ServoMountAssembly(profile="fdm_standard").solid.solid_count == 2

    # Explicit overrides on ShaftCrown(servo_profile='INJS2065', ...) take precedence.
    custom = ShaftCrown(servo_profile="INJS2065", spline_bore_r=3.05, disc_height=5.8)
    assert custom.spline_bore_r == pytest.approx(3.05)
    assert custom.disc_height == pytest.approx(5.80)
    assert custom.solid.solid_count == 1 and is_valid_solid(custom.solid)

    with pytest.raises(ValueError, match="screw_countersink_r"):
        ShaftCrown(servo_profile="INJS2065", screw_countersink_r=-0.1)
    with pytest.raises(ValueError, match="pilot top outer radius"):
        ShaftCrown(servo_profile="INJS2065", screw_countersink_r=3.15)
    with pytest.raises(ValueError, match="internal spline cone"):
        ShaftCrown(servo_profile="SG90", screw_countersink_r=2.50)
    with pytest.raises(ValueError, match="spline_teeth"):
        ShaftCrown(servo_profile="INJS2065", spline_teeth=2)
    with pytest.raises(ValueError, match="spline_tooth_depth"):
        ShaftCrown(servo_profile="INJS2065", spline_teeth=25, spline_tooth_depth=0.0)
    from vibe_cading.print_settings import FitGrade, ToleranceProfile

    loose_prof = ToleranceProfile(
        name="too_loose",
        process="fdm",
        free=FitGrade(radial=0.30, axial=0.20),
        slip=FitGrade(radial=0.25, axial=0.20),
        press=FitGrade(radial=0.05, axial=0.20),
    )
    with pytest.raises(ValueError, match="spline_tooth_depth"):
        ShaftCrown(servo_profile="INJS2065", profile=loose_prof)

    # Demo smoke check
    demo_pieces = Injs2065ServoMountBase.demo(profile="petg")
    assert [name for _, name, _ in demo_pieces] == [
        "Injs2065ServoMountBase",
        "Injs2065ServoMountClamp",
    ]
    assert demo_pieces[0][0].intersect(demo_pieces[1][0]).volume == pytest.approx(0.0, abs=1e-4)


# ── 5. Automated DfAM-FDM verification on Base, Clamp, and INJS2065 Crown ────


@pytest.mark.parametrize("profile", ["fdm_standard", "petg"])
def test_dfam_injs2065_mount_base_print_orientation(profile: str):
    """Injs2065ServoMountBase.print_solid() has zero planar C1 overhangs and zero C2 failures."""
    base = Injs2065ServoMountBase(profile=profile)
    report = run_dfam_check(base.print_solid(), checks=["topology", "c1", "c2", "c3b", "c5"])
    checks = report["checks"]

    assert checks["topology"]["ok"], checks["topology"]
    assert checks["topology"]["solids"] == 1

    bad_c1 = [
        r for r in checks["c1"]["regions"]
        if r["type"] not in ("horizontal_ceiling", "CYLINDER")
    ]
    assert bad_c1 == [], f"Unexpected non-cylinder C1 overhang: {bad_c1}"
    cyl_c1 = [r for r in checks["c1"]["regions"] if r["type"] == "CYLINDER"]
    assert len(cyl_c1) == 8, f"Expected 8 side-pin CYLINDER regions, got {len(cyl_c1)}"

    assert checks["c2"]["ok"], f"C2 ceiling failure: {checks['c2']}"
    assert checks["c2"]["failed_count"] == 0
    assert len(checks["c2"]["ceilings"]) == 8

    # Zero C3 violations in dovetail slot region (Z_print >= 16.0, Y_print <= 0.0)
    # and zero C3 violations around front M2 screw bore (Z_print >= 14.0, Y_print >= 11.0).
    c3_base = check_wall_thickness(base.print_solid(), max_reported=5000)
    rear_slot_viols = [
        v for v in c3_base["violations"]
        if v["point"]["z"] >= 16.0 and v["point"]["y"] <= 0.0
    ]
    assert rear_slot_viols == [], f"Dovetail C3 violation: {rear_slot_viols[:5]}"
    front_screw_viols = [
        v for v in c3_base["violations"]
        if v["point"]["z"] >= 14.0 and v["point"]["y"] >= 11.0 and abs(v["point"]["x"]) <= 4.0
    ]
    assert front_screw_viols == [], f"Front M2 screw C3 violation: {front_screw_viols[:5]}"
    assert c3_base["min_by_kind"]["floor"] is None or c3_base["min_by_kind"]["floor"] >= 0.80

    assert checks["c3b"]["ok"], checks["c3b"]
    assert checks["c5"]["ok"], checks["c5"]
    assert checks["c5"]["islands_z"] == []


@pytest.mark.parametrize("profile", ["fdm_standard", "petg"])
def test_dfam_injs2065_mount_clamp_100_percent_support_free(profile: str):
    """Injs2065ServoMountClamp.solid passes ALL DfAM checks (standard & fine C3, strict C4)."""
    clamp = Injs2065ServoMountClamp(profile=profile)
    report = run_dfam_check(clamp.solid, strict_grid=True)
    checks = report["checks"]

    assert checks["topology"]["ok"], checks["topology"]
    assert checks["c1"]["ok"] and checks["c1"]["non_bridge_area_mm2"] == pytest.approx(0.0, abs=1e-6)
    assert checks["c2"]["ok"] and checks["c2"]["failed_count"] == 0
    assert checks["c3"]["ok"], checks["c3"]
    assert checks["c3b"]["ok"], checks["c3b"]
    assert checks["c4"]["ok"], checks["c4"]
    assert checks["c5"]["ok"] and checks["c5"]["islands_z"] == []
    assert report["ok"]

    fine_c3 = run_dfam_check(clamp.solid, checks=["c3"], spacing=0.20)["checks"]["c3"]
    assert fine_c3["ok"], f"Fine-spacing C3 failure on INJS2065 clamp: {fine_c3}"


@pytest.mark.parametrize("profile", ["fdm_standard", "petg"])
def test_dfam_injs2065_shaft_crown_passes_all_checks(profile: str):
    """ShaftCrown(servo_profile='INJS2065') passes C1-C5 & strict 0.20 mm layer grid."""
    crown = ShaftCrown(servo_profile="INJS2065", profile=profile)
    report = run_dfam_check(crown.solid, strict_grid=True)
    checks = report["checks"]
    assert checks["topology"]["ok"], checks["topology"]
    assert checks["c1"]["ok"], checks["c1"]
    assert checks["c2"]["ok"], checks["c2"]
    assert checks["c3"]["ok"], checks["c3"]
    assert checks["c3b"]["ok"], checks["c3b"]
    assert checks["c4"]["ok"], checks["c4"]
    assert checks["c5"]["ok"], checks["c5"]
    assert report["ok"]
