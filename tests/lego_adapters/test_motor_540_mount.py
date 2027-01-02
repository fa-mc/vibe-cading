# SPDX-License-Identifier: Apache-2.0

"""Comprehensive tests for 540/550 LEGO Control+ XL mount, couplers, Mod 1 hex gears & kit.

Covers:
1. Lazy PEP 562 package re-exports (and absence of abandoned male cross-axle coupler).
2. Manifold validity, exact bboxes, profile propagation (``fdm_standard``, ``petg``,
   ``resin_precise``), volume ordering, and ``SolidProbe`` feature geometry across
   ``Motor540RearPlate``, ``Motor540FrontNose``, ``Motor540MountAssembly``,
   ``Motor540AxleCoupler``, ``Motor540HexCoupler``, ``Mod1HexGear``, and
   ``Motor540MountKit``.
3. Parameter validation guards (``ValueError``) across every public class and builder.
4. Positive-controlled kinematic & interference sweeps:
   - Seated ``0.000 mm^3`` clearances (rear/nose/coupler/gear),
   - Straight drop-in sweep along ``+Z`` (``0.000 mm^3``),
   - ``Motor540FrontNose`` slide-over sweep over both ``Motor540HexCoupler``
     and ``Motor540AxleCoupler`` (``0.000 mm^3``, proving post-grub-screw drop-in),
   - Alignment pin rotational lock positive control (``> 5.0 mm^3`` at 5 deg),
   - Hex gear slide-on sweep (``0.000 mm^3``), thrust-shoulder negative-Z stop
     positive control, and torque lock positive control (``> 1.0 mm^3`` at 10 deg,
     ``> 5.0 mm^3`` at 20 deg for 12T and 16T).
5. Automated DfAM-FDM verification (``run_dfam_check``) across ``fdm_standard``
   and ``petg`` on all 6 printable parts.
6. ``assemble()``, ``build_print_plate()``, ``Motor540MountKit``, and ``demo()``.
"""

from __future__ import annotations

import math

import pytest

from tests._geom_probe import SolidProbe, is_valid_solid
from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Assembly, Solid
from vibe_cading.lego.constants import PIN_HOLE_DIAMETER, STUD_PITCH
from vibe_cading.lego_adapters import motors as motors_pkg
from vibe_cading.lego_adapters.motors import (
    Mod1HexGear,
    Motor540AxleCoupler,
    Motor540FrontNose,
    Motor540HexCoupler,
    Motor540MountAssembly,
    Motor540MountKit,
    Motor540RearPlate,
    assemble,
    build_print_plate,
)
from vibe_cading.lego_adapters.motors._constants import (
    COUPLER_GRUB_Z_ASM,
    COUPLER_HUB_Z0,
    COUPLER_NECK_DIA,
    GEAR_AXIAL_STANDOFF,
    GEAR_FACE_WIDTH,
    HEX_SHAFT_AF,
    JOIN_PIN_DIA,
    JOIN_PIN_XY,
    L1_BORE_DIA,
    L1_SIZE,
    L2_CAVITY_DIA,
    L2_HEIGHT,
    L2_WIDTH,
    LAYER_THICK,
    MOTOR_BOSS_DEPTH,
    MOTOR_BOSS_DIA,
    MOTOR_SCREW_PCD,
    SHAFT_DIA,
    SHAFT_D_FLAT,
)
from vibe_cading.print_settings import resolve_profile
from vibe_cading.protocols import AssemblyProtocol, PartProtocol
from vibe_cading.tools.dfam_check import run_dfam_check


def _overlap_vol(a: Solid, b: Solid) -> float:
    inter = a.intersect(b)
    return inter.volume if inter.solid_count > 0 else 0.0


# ── 1. Package exports & scope ───────────────────────────────────────────────


def test_package_lazy_exports_and_no_abandoned_male_axle():
    """Public __all__ exports resolve cleanly and exclude the abandoned male axle coupler."""
    expected = {
        "Mod1HexGear",
        "Motor540AxleCoupler",
        "Motor540FrontNose",
        "Motor540HexCoupler",
        "Motor540MountAssembly",
        "Motor540MountKit",
        "Motor540RearPlate",
        "assemble",
        "build_print_plate",
    }
    assert set(motors_pkg.__all__) == expected
    for name in expected:
        assert getattr(motors_pkg, name) is not None
    assert not hasattr(motors_pkg, "build_male_axle_coupler")
    assert not hasattr(motors_pkg, "Motor540MaleAxleCoupler")
    with pytest.raises(AttributeError):
        getattr(motors_pkg, "NonExistentMotorPart")


# ── 2. Geometry, dimensions, solid counts & multi-profile propagation ────────


@pytest.mark.parametrize("profile", ["fdm_standard", "petg", "resin_precise"])
def test_housing_and_drivetrain_valid_bboxes_across_profiles(profile: str):
    """All 6 printable components build valid single solids with exact Control+ XL bboxes."""
    prof = resolve_profile(profile)
    rear = Motor540RearPlate(profile=profile)
    nose = Motor540FrontNose(profile=profile)
    axle_c = Motor540AxleCoupler(profile=profile)
    hex_c = Motor540HexCoupler(profile=profile)
    g12 = Mod1HexGear(12, profile=profile)
    g16 = Mod1HexGear(16, profile=profile)

    for obj in (rear, nose, axle_c, hex_c, g12, g16):
        assert isinstance(obj, PartProtocol)
        assert obj.profile.name == prof.name
        assert isinstance(obj.solid, Solid)
        assert obj.solid.solid_count == 1
        assert obj.solid.volume > 0.0
        assert is_valid_solid(obj.solid)

    # Strict 3x5 RearPlate (39.8 x 23.8 x 8.0 mm)
    bb_r = rear.solid.bounding_box()
    assert bb_r.xmin == pytest.approx(-L2_WIDTH / 2.0, abs=1e-4)
    assert bb_r.xmax == pytest.approx(L2_WIDTH / 2.0, abs=1e-4)
    assert bb_r.ymin == pytest.approx(-L2_HEIGHT / 2.0, abs=1e-4)
    assert bb_r.ymax == pytest.approx(L2_HEIGHT / 2.0, abs=1e-4)
    assert bb_r.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb_r.zmax == pytest.approx(LAYER_THICK, abs=1e-4)

    # Strict 3x3 FrontNose upright (Z = 3..16) & bed-ready print_solid() (Z = 0..13)
    bb_n = nose.solid.bounding_box()
    assert bb_n.xmin == pytest.approx(-L1_SIZE / 2.0, abs=1e-4)
    assert bb_n.xmax == pytest.approx(L1_SIZE / 2.0, abs=1e-4)
    assert bb_n.ymin == pytest.approx(-L1_SIZE / 2.0, abs=1e-4)
    assert bb_n.ymax == pytest.approx(L1_SIZE / 2.0, abs=1e-4)
    assert bb_n.zmin == pytest.approx(3.0, abs=1e-4)
    assert bb_n.zmax == pytest.approx(2.0 * LAYER_THICK, abs=1e-4)

    nose_p = nose.print_solid()
    assert nose_p.solid_count == 1 and is_valid_solid(nose_p)
    assert nose_p.volume == pytest.approx(nose.solid.volume, rel=1e-6)
    bb_np = nose_p.bounding_box()
    assert bb_np.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb_np.zmax == pytest.approx(13.0, abs=1e-4)

    # Couplers: Ø13.0 hub, total height 20.05 mm (asm Z = 3.85..23.90)
    for c in (axle_c, hex_c):
        bb_c = c.solid.bounding_box()
        assert bb_c.xmin == pytest.approx(-6.5, abs=1e-3)
        assert bb_c.xmax == pytest.approx(6.5, abs=1e-3)
        assert bb_c.zmin == pytest.approx(0.0, abs=1e-4)
        assert bb_c.zmax == pytest.approx(20.05, abs=1e-4)
        assert c.total_height == pytest.approx(20.05, abs=1e-6)

    # Gears: Z = 0..7.4 mm, Mod 1 outer diameter ≈ (teeth + 2) mm
    for g, teeth in ((g12, 12), (g16, 16)):
        bb_g = g.solid.bounding_box()
        assert bb_g.zmin == pytest.approx(0.0, abs=1e-4)
        assert bb_g.zmax == pytest.approx(GEAR_FACE_WIDTH, abs=1e-4)
        assert (bb_g.xmax - bb_g.xmin) == pytest.approx(teeth + 2.0, abs=0.2)
        assert g.root_wall_thickness >= 1.0


def test_profile_volume_monotonicity_and_detailed_geometry_probes():
    """Looser profiles widen bores (smaller solid volume); B-Rep probes match spec."""
    # RearPlate, Couplers, and Gears remove more material under petg than fdm_standard > resin_precise
    for factory in (
        lambda p: Motor540RearPlate(profile=p).solid.volume,
        lambda p: Motor540FrontNose(profile=p).solid.volume,
        lambda p: Motor540AxleCoupler(profile=p).solid.volume,
        lambda p: Motor540HexCoupler(profile=p).solid.volume,
        lambda p: Mod1HexGear(12, profile=p).solid.volume,
    ):
        assert factory("petg") < factory("fdm_standard") < factory("resin_precise")

    prof = resolve_profile("fdm_standard")

    # ── RearPlate SolidProbe ──
    rear = Motor540RearPlate(profile=prof)
    rp = SolidProbe(rear.solid)
    # Crown pilot radius at Z = 1.5 mm (< MOTOR_BOSS_DEPTH) & step into Ø14 cavity above
    boss_ivs = rp.ray_intervals((0.0, 0.0, MOTOR_BOSS_DEPTH - 2.0), (1.0, 0.0, 0.0), 0.0, 10.0)
    assert boss_ivs[0][0] == pytest.approx(MOTOR_BOSS_DIA / 2.0 + prof.slip.radial, abs=1e-3)
    # Ø14.0 coupler cavity at Z = 6.5 mm (> MOTOR_BOSS_DEPTH + 45-deg step)
    cav_ivs = rp.ray_intervals((0.0, 0.0, MOTOR_BOSS_DEPTH + 2.8), (1.0, 0.0, 0.0), 0.0, 10.0)
    assert cav_ivs[0][0] == pytest.approx(L2_CAVITY_DIA / 2.0, abs=1e-3)
    # 2x press-fit pin sockets at (-8, +8) & (+8, -8): 2.7 mm floor, Ø4.8 + 2*press.radial
    expected_sock_r = JOIN_PIN_DIA / 2.0 + prof.press.radial
    for px, py in ((-JOIN_PIN_XY, JOIN_PIN_XY), (JOIN_PIN_XY, -JOIN_PIN_XY)):
        assert rp.contains((px, py, 1.5)), "Socket floor must be solid below Z=2.7"
        assert not rp.contains((px, py, 5.0)), "Socket bore must be open at Z=5.0"
        s_ivs = rp.ray_intervals((px, py, 5.0), (1.0, 0.0, 0.0), 0.0, 5.0)
        assert s_ivs[0][0] == pytest.approx(expected_sock_r, abs=1e-3)
    # 2x M3 flat-head screws at 45-deg diagonal on 25 mm PCD
    diag = (MOTOR_SCREW_PCD / 2.0) / math.sqrt(2.0)
    for sx, sy in ((diag, diag), (-diag, -diag)):
        assert not rp.contains((sx, sy, 2.0)), "M3 shank through-hole must be open"
        assert not rp.contains((sx, sy, 7.6)), "M3 recessed flat-head mouth must be open"
    # 6 side pin holes at Y = -8, 0, +8; Z = 4.0
    for py in (-STUD_PITCH, 0.0, STUD_PITCH):
        assert not rp.contains((16.0, py, 4.0))
        assert not rp.contains((-16.0, py, 4.0))

    # ── FrontNose SolidProbe ──
    nose = Motor540FrontNose(profile=prof)
    np = SolidProbe(nose.solid)
    # Center Ø8.8 mm coupler bore at Z = 12.0 mm
    bore_ivs = np.ray_intervals((0.0, 0.0, 12.0), (1.0, 0.0, 0.0), 0.0, 10.0)
    assert bore_ivs[0][0] == pytest.approx(L1_BORE_DIA / 2.0, abs=1e-3)
    # 2x integral Ø4.8 mm alignment pins at (-8, +8), (+8, -8), Z = 5.5 mm
    for px, py in ((-JOIN_PIN_XY, JOIN_PIN_XY), (JOIN_PIN_XY, -JOIN_PIN_XY)):
        assert np.contains((px, py, 5.5))
        pin_ivs = np.ray_intervals((px, py, 5.5), (1.0, 0.0, 0.0), 0.0, 4.0)
        assert pin_ivs[0][1] == pytest.approx(PIN_HOLE_DIAMETER / 2.0, abs=1e-3)
    # 4 front Control+ XL pin holes at (±8, 0), (0, ±8)
    for px, py in ((STUD_PITCH, 0.0), (-STUD_PITCH, 0.0), (0.0, STUD_PITCH), (0.0, -STUD_PITCH)):
        assert not np.contains((px, py, 12.0))

    # ── HexCoupler SolidProbe ──
    hex_c = Motor540HexCoupler(profile=prof)
    hp = SolidProbe(hex_c.solid)
    # Round shaft bore at Z = 2.0 mm (below round_root_top = 3.65)
    expected_shaft_r = SHAFT_DIA / 2.0 + prof.free.radial
    r_ivs_pos = hp.ray_intervals((0.0, 0.0, 2.0), (1.0, 0.0, 0.0), 0.0, 7.0)
    r_ivs_neg = hp.ray_intervals((0.0, 0.0, 2.0), (-1.0, 0.0, 0.0), 0.0, 7.0)
    assert r_ivs_pos[0][0] == pytest.approx(expected_shaft_r, abs=1e-3)
    assert r_ivs_neg[0][0] == pytest.approx(expected_shaft_r, abs=1e-3)
    # D-flat on +X at Z = 10.0 mm (above bevel, clear of grub at 7.65)
    expected_flat_x = (SHAFT_D_FLAT - SHAFT_DIA / 2.0) + prof.free.radial
    d_ivs_pos = hp.ray_intervals((0.0, 0.0, 10.0), (1.0, 0.0, 0.0), 0.0, 5.0)
    d_ivs_neg = hp.ray_intervals((0.0, 0.0, 10.0), (-1.0, 0.0, 0.0), 0.0, 5.0)
    assert d_ivs_pos[0][0] == pytest.approx(expected_flat_x, abs=1e-3)
    assert d_ivs_neg[0][0] == pytest.approx(expected_shaft_r, abs=1e-3)
    # Radial M3 grub screw bore open on +X at Z_local = 7.65, closed on -X
    assert not hp.contains((2.5, 0.0, hex_c.grub_z_local))
    assert hp.contains((-2.5, 0.0, hex_c.grub_z_local))
    # Solid septum between conical bore apex (~14.74) and M3 end tap floor (15.65)
    assert hp.contains((0.0, 0.0, 15.20))
    assert not hp.contains((0.0, 0.0, 18.0))
    # Integral Ø7.4 mm gear thrust shoulder at Z_local = 12.15..12.40 (world Z = 16.00..16.25)
    assert hex_c.hex_shoulder_z_local == pytest.approx(12.40, abs=1e-6)
    shoulder_ivs = hp.ray_intervals((0.0, 0.0, 12.28), (0.0, 1.0, 0.0), 0.0, 5.0)
    assert shoulder_ivs[0][1] == pytest.approx(COUPLER_NECK_DIA / 2.0, abs=1e-3)
    # Hex shaft across flats = 6.0 mm along ±Y at Z = 17.0
    hex_y_ivs = hp.ray_intervals((0.0, 0.0, 17.0), (0.0, 1.0, 0.0), 0.0, 5.0)
    assert hex_y_ivs[0][1] == pytest.approx(HEX_SHAFT_AF / 2.0, abs=1e-3)

    # Disabling grub_screw & end_retainer_screw closes those bores cleanly
    hex_plain = Motor540HexCoupler(profile=prof, grub_screw=None, end_retainer_screw=None)
    hp_plain = SolidProbe(hex_plain.solid)
    assert hp_plain.contains((2.5, 0.0, hex_plain.grub_z_local))
    assert hp_plain.contains((0.0, 0.0, 18.0))

    # ── Mod1HexGear SolidProbe ──
    g12 = Mod1HexGear(12, profile=prof)
    gp = SolidProbe(g12.solid)
    bore_y_ivs = gp.ray_intervals((0.0, 0.0, 3.7), (0.0, 1.0, 0.0), 0.0, 8.0)
    assert bore_y_ivs[0][0] == pytest.approx(HEX_SHAFT_AF / 2.0 + prof.slip.radial, abs=1e-3)

    # Custom tooth counts & profile_shift build cleanly
    g20 = Mod1HexGear(20, profile=prof, profile_shift=0.25)
    assert g20.solid.solid_count == 1 and is_valid_solid(g20.solid)
    assert g20.pitch_diameter == pytest.approx(20.0)


# ── 3. Parameter validation guards ───────────────────────────────────────────


def test_parameter_validation_guards():
    """Invalid dimensions, unsupported screw sizes, and breached walls raise ValueError."""
    # RearPlate guards
    with pytest.raises(ValueError, match="motor_boss_dia"):
        Motor540RearPlate(profile="fdm_standard", motor_boss_dia=0.0)
    with pytest.raises(ValueError, match="cavity_dia"):
        Motor540RearPlate(profile="fdm_standard", cavity_dia=10.0)
    with pytest.raises(ValueError, match="motor_boss_depth"):
        Motor540RearPlate(profile="fdm_standard", motor_boss_depth=7.5)
    with pytest.raises(ValueError, match="join_socket_depth"):
        Motor540RearPlate(profile="fdm_standard", join_socket_depth=0.5)
    with pytest.raises(ValueError, match="motor_screw_pcd"):
        Motor540RearPlate(profile="fdm_standard", motor_screw_pcd=20.0)
    with pytest.raises(ValueError, match="motor_screw_pcd"):
        Motor540RearPlate(profile="fdm_standard", motor_screw_pcd=32.0)
    with pytest.raises(ValueError, match="finite"):
        Motor540RearPlate(profile="fdm_standard", motor_screw_pcd=float("nan"))
    with pytest.raises(ValueError, match="finite"):
        Motor540RearPlate(profile="fdm_standard", motor_boss_depth=float("nan"))
    with pytest.raises(ValueError, match="join_pin_dia"):
        Motor540RearPlate(profile="fdm_standard", join_pin_dia=7.5)

    # FrontNose guards
    with pytest.raises(ValueError, match="bore_dia"):
        Motor540FrontNose(profile="fdm_standard", bore_dia=12.0)
    with pytest.raises(ValueError, match="finite"):
        Motor540FrontNose(profile="fdm_standard", bore_dia=float("inf"))
    with pytest.raises(ValueError, match="join_pin_len"):
        Motor540FrontNose(profile="fdm_standard", join_pin_len=8.5)
    with pytest.raises(ValueError, match="join_pin_dia"):
        Motor540FrontNose(profile="fdm_standard", join_pin_dia=7.5)

    # AxleCoupler guards
    with pytest.raises(ValueError, match="axle_depth"):
        Motor540AxleCoupler(profile="fdm_standard", front_protrusion=2.0)
    with pytest.raises(ValueError, match="finite"):
        Motor540AxleCoupler(profile="fdm_standard", front_protrusion=float("nan"))
    with pytest.raises(ValueError, match="grub_screw"):
        Motor540AxleCoupler(profile="fdm_standard", grub_screw="M99")
    with pytest.raises(ValueError, match="too large"):
        Motor540AxleCoupler(profile="fdm_standard", grub_screw="M8")

    # HexCoupler guards
    with pytest.raises(ValueError, match="hex_af"):
        Motor540HexCoupler(profile="fdm_standard", hex_af=4.0)
    with pytest.raises(ValueError, match="finite"):
        Motor540HexCoupler(profile="fdm_standard", front_protrusion=float("inf"))
    with pytest.raises(ValueError, match="hex_af"):
        Motor540HexCoupler(profile="petg", hex_af=7.7)
    with pytest.raises(ValueError, match="hex_af"):
        Motor540MountKit(gear_teeth=(16,), hex_af=8.0, profile="petg")
    with pytest.raises(ValueError, match="root_r"):
        Motor540MountKit(gear_teeth=(12, 8), profile="fdm_standard")
    with pytest.raises(ValueError, match="gear_face_width"):
        Motor540MountKit(
            gear_teeth=(12,),
            front_protrusion=6.0,
            gear_face_width=7.4,
            end_retainer_screw=None,
            profile="fdm_standard",
        )
    with pytest.raises(ValueError, match="Septum"):
        Motor540HexCoupler(profile="fdm_standard", front_protrusion=5.0, end_retainer_screw="M3")
    with pytest.raises(ValueError, match="end_retainer_screw"):
        Motor540HexCoupler(profile="fdm_standard", end_retainer_screw="M6")

    # Mod1HexGear guards
    with pytest.raises(ValueError, match="teeth"):
        Mod1HexGear(teeth=5, profile="fdm_standard")
    with pytest.raises(ValueError, match="root_r"):
        Mod1HexGear(teeth=10, profile="fdm_standard")
    with pytest.raises(ValueError, match="root_r"):
        Mod1HexGear(teeth=11, profile="fdm_standard")
    with pytest.raises(ValueError, match="face_width"):
        Mod1HexGear(teeth=12, profile="fdm_standard", face_width=0.0)

    # Kit & plate guards
    with pytest.raises(ValueError, match="coupler_type"):
        Motor540MountKit(coupler_type="male_axle", profile="fdm_standard")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="gap"):
        build_print_plate(profile="fdm_standard", gap=0.0)
    with pytest.raises(ValueError, match="at least one"):
        build_print_plate(
            profile="fdm_standard",
            include_housing=False,
            include_female_coupler=False,
            include_hex_coupler=False,
            gear_teeth=(),
        )


# ── 4. Kinematic sweeps & positive controls ──────────────────────────────────


@pytest.mark.parametrize("profile", ["fdm_standard", "petg"])
def test_kinematics_drop_in_slide_over_and_positive_controls(profile: str):
    """Seated 0.000 mm^3, drop-in sweep 0.000 mm^3, slide-over hex 0.000 mm^3, strong locks."""
    rear = Motor540RearPlate(profile=profile).solid
    nose = Motor540FrontNose(profile=profile).solid
    axle_c = Motor540AxleCoupler(profile=profile).solid.translate((0.0, 0.0, COUPLER_HUB_Z0))
    hex_c = Motor540HexCoupler(profile=profile).solid.translate((0.0, 0.0, COUPLER_HUB_Z0))
    g12 = Mod1HexGear(12, profile=profile).solid.translate(
        (0.0, 0.0, 2.0 * LAYER_THICK + GEAR_AXIAL_STANDOFF)
    )
    g16 = Mod1HexGear(16, profile=profile).solid.translate(
        (0.0, 0.0, 2.0 * LAYER_THICK + GEAR_AXIAL_STANDOFF)
    )

    # 1. Seated clearances (0.000 mm^3)
    for label, a, b in (
        ("rear vs nose", rear, nose),
        ("rear vs axle_coupler", rear, axle_c),
        ("nose vs axle_coupler", nose, axle_c),
        ("rear vs hex_coupler", rear, hex_c),
        ("nose vs hex_coupler", nose, hex_c),
        ("g12 vs hex_coupler", g12, hex_c),
        ("g12 vs nose", g12, nose),
        ("g16 vs hex_coupler", g16, hex_c),
        ("g16 vs nose", g16, nose),
    ):
        assert _overlap_vol(a, b) < 1e-4, f"Seated interference in {label} ({profile})"

    # 2. Straight drop-in sweep along +Z: rear vs nose (0.000 mm^3)
    for dz in (0.0, 1.5, 3.0, 5.0):
        assert _overlap_vol(rear, nose.translate((0.0, 0.0, dz))) < 1e-4

    # 3. FrontNose slide-over sweep over BOTH hex_coupler and axle_coupler (0.000 mm^3),
    #    including a seated square-ended M3x2.5 grub screw shifted by worst-case crown-pilot slip.
    prof = resolve_profile(profile)
    bd = require_build123d("test_grub_clearance")
    d_flat_x = SHAFT_D_FLAT - SHAFT_DIA / 2.0  # 1.1625 mm

    def _seated_grub_solid(length: float, radial_shift: float = 0.0) -> Solid:
        with bd.BuildPart() as g_bp:
            with bd.BuildSketch(bd.Plane.YZ.offset(d_flat_x + radial_shift)):
                with bd.Locations((0.0, COUPLER_GRUB_Z_ASM)):
                    bd.Circle(1.5)  # nominal M3 major OD = 3.0 mm (conservative square end)
            bd.extrude(amount=length)
        return Solid.from_native(g_bp.part)

    grub_m3x2p5 = _seated_grub_solid(2.5, radial_shift=prof.slip.radial)
    grub_overlong = _seated_grub_solid(3.5, radial_shift=0.0)

    for dz in (0.0, 3.0, 7.0, 11.0, 14.0):
        nose_dz = nose.translate((0.0, 0.0, dz))
        assert _overlap_vol(nose_dz, hex_c) < 1e-4
        assert _overlap_vol(nose_dz, axle_c) < 1e-4
        assert _overlap_vol(nose_dz, grub_m3x2p5) < 1e-4, (
            f"Seated M3x2.5 grub screw hit FrontNose at dz={dz} ({profile})"
        )
    # Positive control: an over-long M3x3.5 grub screw MUST collide with the Ø8.8 nose bore.
    assert _overlap_vol(nose, grub_overlong) > 0.5, "Positive control failed for over-long grub screw"

    # 4. Gear slide-on/off sweep along +Z over hex_coupler (0.000 mm^3) + thrust-shoulder stop.
    for dz in (0.0, 2.5, 5.0, 7.5):
        assert _overlap_vol(g12.translate((0.0, 0.0, dz)), hex_c) < 1e-4

    # Positive control — pushing gear -0.20 mm toward nose hits the Ø7.4 thrust shoulder, NOT the nose!
    for teeth, gear_s in ((12, g12), (16, g16)):
        pushed = gear_s.translate((0.0, 0.0, -0.20))
        assert _overlap_vol(pushed, hex_c) > 0.5, (
            f"{teeth}T gear did not stop against Ø7.4 thrust shoulder at dz=-0.20"
        )
        assert _overlap_vol(pushed, nose) < 1e-4, (
            f"{teeth}T gear contacted stationary FrontNose before thrust shoulder stopped it"
        )

    # Worst-case axial stackup: coupler bottomed directly onto motor crown (-0.15 mm shift)
    # still keeps a gear resting on its Ø7.4 shoulder clear of the stationary FrontNose.
    hex_c_crown_seated = hex_c.translate((0.0, 0.0, -0.15))
    g12_crown_seated = g12.translate((0.0, 0.0, -0.15))
    assert _overlap_vol(g12_crown_seated, hex_c_crown_seated) < 1e-4
    assert _overlap_vol(g12_crown_seated, nose) < 1e-4

    # 5. Positive control — alignment pin rotational lock (> 5.0 mm^3 at 5 deg)
    pin_rot_vol = _overlap_vol(rear, nose.rotate("Z", 5.0))
    assert pin_rot_vol > 5.0, f"Pin rotational lock too weak: {pin_rot_vol:.3f} mm^3"

    # 6. Positive control — radial coupler shift engages nose bore (> 1.0 mm^3)
    assert _overlap_vol(nose, hex_c.translate((1.0, 0.0, 0.0))) > 1.0
    assert _overlap_vol(nose, axle_c.translate((1.0, 0.0, 0.0))) > 1.0

    # 7. Positive control — hex gear rotational torque lock (10 deg > 1.0 mm^3, 20 deg > 5.0 mm^3)
    for teeth, gear_s in ((12, g12), (16, g16)):
        hex_lock_10 = _overlap_vol(gear_s.rotate("Z", 10.0), hex_c)
        hex_lock_20 = _overlap_vol(gear_s.rotate("Z", 20.0), hex_c)
        assert hex_lock_10 > 1.0, f"{teeth}T 10-deg hex torque lock too weak: {hex_lock_10:.3f} mm^3"
        assert hex_lock_20 > 5.0, f"{teeth}T 20-deg hex torque lock too weak: {hex_lock_20:.3f} mm^3"


# ── 5. Automated DfAM verification ───────────────────────────────────────────


@pytest.mark.parametrize("profile", ["fdm_standard", "petg"])
def test_dfam_housing_and_couplers(profile: str):
    """RearPlate, FrontNose (flipped), HexCoupler, and AxleCoupler pass DfAM checks.

    Note: ``c3`` is intentionally excluded from the strict pass/fail gate on
    these four parts because of documented accepted deviations (see
    ``vibe_cading/lego_adapters/motors/README.md``): RearPlate's strict 3-stud
    M3 countersink top scallop & ``0.18-0.23 mm`` side-CB membrane, FrontNose's
    ``R = 1.5 mm`` corner-fillet grazing by ``Ø6.2 mm`` side-pin counterbores
    and ``0.60 mm`` annular wall between the ``Ø8.8 mm`` center bore and
    ``Ø6.0 mm`` front pin counterbores, and the cylindrical tangent lips where
    the radial M3 grub tap meets the ``Ø7.4 mm`` coupler neck.
    """
    # RearPlate: zero non-cylinder C1, zero C2 ceilings, C3b & C5 pass
    rear_rep = run_dfam_check(
        Motor540RearPlate(profile=profile).solid,
        checks=["topology", "c1", "c2", "c3b", "c5"],
    )["checks"]
    assert rear_rep["topology"]["ok"] and rear_rep["topology"]["solids"] == 1
    assert [
        r for r in rear_rep["c1"]["regions"] if r["type"] != "CYLINDER"
    ] == []
    assert rear_rep["c2"]["ok"] and rear_rep["c2"]["failed_count"] == 0
    assert rear_rep["c3b"]["ok"]
    assert rear_rep["c5"]["ok"] and rear_rep["c5"]["islands_z"] == []

    # FrontNose.print_solid(): zero non-cylinder C1, zero C2 OH5 ceilings (counterbore_chamfer="far")
    nose_rep = run_dfam_check(
        Motor540FrontNose(profile=profile).print_solid(),
        checks=["topology", "c1", "c2", "c3b", "c5"],
    )["checks"]
    assert nose_rep["topology"]["ok"] and nose_rep["topology"]["solids"] == 1
    assert [
        r for r in nose_rep["c1"]["regions"] if r["type"] != "CYLINDER"
    ] == []
    assert nose_rep["c2"]["ok"] and nose_rep["c2"]["failed_count"] == 0
    assert nose_rep["c3b"]["ok"]
    assert nose_rep["c5"]["ok"] and nose_rep["c5"]["islands_z"] == []

    # HexCoupler: only 1 OH3 grub cylinder, zero C2 ceilings (45-deg conical roof), C3b & C5 pass
    hex_rep = run_dfam_check(
        Motor540HexCoupler(profile=profile).solid,
        checks=["topology", "c1", "c2", "c3b", "c5"],
    )["checks"]
    assert hex_rep["topology"]["ok"] and hex_rep["topology"]["solids"] == 1
    assert len(hex_rep["c1"]["regions"]) == 1
    assert hex_rep["c1"]["regions"][0]["type"] == "CYLINDER"
    assert hex_rep["c2"]["ok"] and hex_rep["c2"]["failed_count"] == 0
    assert hex_rep["c3b"]["ok"]
    assert hex_rep["c5"]["ok"] and hex_rep["c5"]["islands_z"] == []

    # AxleCoupler: zero non-cylinder overhangs on petg; only <=0.05 mm^2 inner-valley micro-steps on fdm_standard
    axle_rep = run_dfam_check(
        Motor540AxleCoupler(profile=profile).solid,
        checks=["topology", "c1", "c2", "c3b", "c5"],
    )["checks"]
    assert axle_rep["topology"]["ok"] and axle_rep["topology"]["solids"] == 1
    non_cyl = [r for r in axle_rep["c1"]["regions"] if r["type"] != "CYLINDER"]
    if profile == "petg":
        assert non_cyl == []
        assert axle_rep["c2"]["ok"]
    else:
        assert all(
            r["type"] == "horizontal_ceiling" and r["area_mm2"] < 0.05
            for r in non_cyl
        )
    assert axle_rep["c3b"]["ok"]
    assert axle_rep["c5"]["ok"] and axle_rep["c5"]["islands_z"] == []


@pytest.mark.parametrize("profile", ["fdm_standard", "petg"])
@pytest.mark.parametrize("teeth", [12, 16])
def test_dfam_mod1_hex_gears_pass_all_checks(profile: str, teeth: int):
    """Mod1HexGear 12T & 16T pass topology, C1 (0.0 mm^2), C2, C3 (min wall >= 1.0), C3b & C4."""
    gear = Mod1HexGear(teeth=teeth, profile=profile)
    # Straight-extruded 2D prism anchored at Z=0 has constant cross-section across Z;
    # checking topology+c1+c2+c3+c3b+c4 covers overhangs, ceilings, wall thickness, holes & grid cleanly.
    report = run_dfam_check(
        gear.solid,
        checks=["topology", "c1", "c2", "c3", "c3b", "c4"],
        strict_grid=True,
    )
    ck = report["checks"]
    assert ck["topology"]["ok"] and ck["topology"]["solids"] == 1
    assert ck["c1"]["ok"] and ck["c1"]["non_bridge_area_mm2"] == pytest.approx(0.0, abs=1e-6)
    assert ck["c2"]["ok"] and ck["c2"]["failed_count"] == 0
    assert ck["c3"]["ok"] and ck["c3"]["min_by_kind"]["wall"] >= 1.0
    assert ck["c3b"]["ok"]
    assert ck["c4"]["ok"]
    assert report["ok"]


# ── 6. Assemblies, Motor540MountKit, assemble(), build_print_plate() & demo ─


def test_mount_assembly_kit_assemble_and_print_plate():
    """MountAssembly, Motor540MountKit, assemble(), build_print_plate() & demo() work cleanly."""
    # 2-piece housing assembly
    mount_asm = Motor540MountAssembly(profile="petg")
    assert isinstance(mount_asm, PartProtocol) and isinstance(mount_asm, AssemblyProtocol)
    assert [n for _, n, _ in mount_asm.assembly_pieces()] == [
        "Motor540RearPlate",
        "Motor540FrontNose",
    ]
    assert mount_asm.solid.solid_count == 2
    mount_plate = mount_asm.to_print_assembly(gap=6.0)
    assert len(mount_plate.parts) == 2
    assert _overlap_vol(mount_plate.parts[0].solid, mount_plate.parts[1].solid) == pytest.approx(0.0, abs=1e-6)
    for part in mount_plate.parts:
        assert part.solid.bounding_box().zmin == pytest.approx(0.0, abs=1e-4)

    # Full kit (hex6 default)
    kit_hex = Motor540MountKit(coupler_type="hex6", profile="petg")
    assert isinstance(kit_hex, PartProtocol) and isinstance(kit_hex, AssemblyProtocol)
    assert [n for _, n, _ in kit_hex.assembly_pieces()] == [
        "Motor540RearPlate",
        "Motor540FrontNose",
        "Motor540HexCoupler",
        "Mod1HexGear_12T",
    ]
    assert kit_hex.solid.solid_count == 4

    # Default print plate has all 6 verified parts flat on Z = 0 with zero pairwise overlap
    plate_asm = kit_hex.to_print_assembly(gap=6.0)
    assert isinstance(plate_asm, Assembly)
    assert [p.name for p in plate_asm.parts] == [
        "Motor540RearPlate",
        "Motor540FrontNose",
        "Motor540AxleCoupler",
        "Motor540HexCoupler",
        "Mod1HexGear_12T",
        "Mod1HexGear_16T",
    ]
    for p in plate_asm.parts:
        assert p.solid.bounding_box().zmin == pytest.approx(0.0, abs=1e-4)
    for i in range(len(plate_asm.parts)):
        for j in range(i + 1, len(plate_asm.parts)):
            assert _overlap_vol(plate_asm.parts[i].solid, plate_asm.parts[j].solid) == pytest.approx(
                0.0, abs=1e-6
            )
    assert kit_hex.print_plate(gap=6.0).solid_count == 6

    # Female-axle kit variant
    kit_axle = Motor540MountKit(
        coupler_type="female_axle",
        profile="fdm_standard",
        include_female_coupler_on_plate=True,
    )
    assert [n for _, n, _ in kit_axle.assembly_pieces()] == [
        "Motor540RearPlate",
        "Motor540FrontNose",
        "Motor540AxleCoupler",
    ]
    assert [p.name for p in kit_axle.to_print_assembly().parts] == [
        "Motor540RearPlate",
        "Motor540FrontNose",
        "Motor540AxleCoupler",
    ]

    # Single-int gear_teeth coercion and empty gear_teeth=()
    kit_single = Motor540MountKit(coupler_type="hex6", profile="fdm_standard", gear_teeth=16)
    assert kit_single.gear_teeth == (16,)
    assert kit_single.assembly_pieces()[-1][1] == "Mod1HexGear_16T"

    kit_no_gears = Motor540MountKit(coupler_type="hex6", profile="fdm_standard", gear_teeth=())
    assert len(kit_no_gears.assembly_pieces()) == 3

    # Drivetrain-only reprint plate via build_print_plate()
    dt_asm, dt_intent = build_print_plate(
        profile="petg",
        include_housing=False,
        include_female_coupler=False,
        gear_teeth=(12, 16),
    )
    assert [p.name for p in dt_asm.parts] == [
        "Motor540HexCoupler",
        "Mod1HexGear_12T",
        "Mod1HexGear_16T",
    ]
    assert dt_intent.structural is not None
    assert dt_intent.structural.min_wall_loops == 6
    assert dt_intent.structural.min_infill_pct == pytest.approx(100.0)

    # Module-level assemble()
    asm_hex = assemble(coupler_type="hex6", profile="fdm_standard", gear_teeth=16)
    assert [n for _, n, _ in asm_hex] == [
        "Motor540RearPlate",
        "Motor540FrontNose",
        "Motor540HexCoupler",
        "Mod1HexGear_16T",
    ]
    asm_axle = assemble(coupler_type="female_axle", profile="fdm_standard", include_housing=False)
    assert [n for _, n, _ in asm_axle] == ["Motor540AxleCoupler"]

    # Demo smoke checks across all classes
    for cls in (
        Motor540RearPlate,
        Motor540FrontNose,
        Motor540MountAssembly,
        Motor540AxleCoupler,
        Motor540HexCoupler,
        Mod1HexGear,
        Motor540MountKit,
    ):
        pieces = cls.demo(profile="fdm_standard")
        assert len(pieces) >= 1
        assert all(isinstance(s, Solid) and s.volume > 0 for s, _, _ in pieces)
