# This file is part of vibe-cading.
#
# vibe-cading is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as
# published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
#
# vibe-cading is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""Tests for the parametric 2-piece RC wheel generator (vibe_cading.rc.wheels)."""

from __future__ import annotations

import math

import cadquery as cq
import pytest

from vibe_cading.print_settings import get_profile
from vibe_cading.rc.wheels import (
    WHEEL_PRESETS,
    Basher6BoltInterface,
    HubInterface,
    MonsterBeetleFace,
    RcWheel,
    SlwInterface,
    WheelFace,
    WheelHub,
    WheelRim,
    WheelSpec,
    assemble,
    resolve_wheel_spec,
)


def _intersect_volume(a: cq.Workplane, b: cq.Workplane) -> float:
    inter = a.intersect(b)
    return sum(s.Volume() for s in inter.solids().vals())


# ── Module-scoped immutable fixtures ─────────────────────────────────────────


@pytest.fixture(scope="module")
def default_face() -> MonsterBeetleFace:
    """Shared default MonsterBeetleFace (2.2_mt, basher_6bolt, fdm_standard)."""
    return MonsterBeetleFace(
        preset="2.2_mt", hub_interface="basher_6bolt", profile="fdm_standard"
    )


@pytest.fixture(scope="module")
def default_rim_basher() -> WheelRim:
    """Shared default unvented WheelRim (2.2_mt, basher_6bolt, fdm_standard)."""
    return WheelRim(preset="2.2_mt", profile="fdm_standard")


@pytest.fixture(scope="module")
def default_wheel_basher() -> RcWheel:
    """Shared default RcWheel (2.2_mt, basher_6bolt, 14 mm hex, fdm_standard)."""
    return RcWheel(
        preset="2.2_mt",
        hub_interface="basher_6bolt",
        hex_across_flats=14.0,
        profile="fdm_standard",
    )


@pytest.fixture(scope="module")
def default_wheel_slw() -> RcWheel:
    """Shared default SLW RcWheel (2.2_mt, slw, 12 mm hex, fdm_standard)."""
    return RcWheel(
        preset="2.2_mt",
        hub_interface="slw",
        hex_across_flats=12.0,
        profile="fdm_standard",
    )


# ── Protocol & contract compliance ───────────────────────────────────────────


def test_protocol_compliance(default_face: MonsterBeetleFace) -> None:
    assert isinstance(Basher6BoltInterface(), HubInterface)
    assert isinstance(SlwInterface(), HubInterface)
    assert isinstance(default_face, WheelFace)


def test_resolve_wheel_spec_validation() -> None:
    custom = WheelSpec(outer_bead_diameter=60.0, width=46.0)
    assert resolve_wheel_spec(spec=custom) == custom
    assert resolve_wheel_spec(preset="2.2_mt", overrides={"width": 50.0}).width == 50.0

    with pytest.raises(ValueError, match="either 'spec' or"):
        resolve_wheel_spec(preset="2.8_mt", spec=custom)
    with pytest.raises(ValueError, match="Unknown wheel preset"):
        resolve_wheel_spec(preset="9.9_unknown")
    with pytest.raises(TypeError, match="Unknown WheelSpec override"):
        resolve_wheel_spec(overrides={"nonexistent_dim": 10.0})


# ── Single-solid topology across variants ────────────────────────────────────


@pytest.mark.parametrize("hub_if", ["basher_6bolt", "slw"])
def test_single_solid_topology(
    hub_if: str,
    default_wheel_basher: RcWheel,
    default_wheel_slw: RcWheel,
) -> None:
    wheel = default_wheel_basher if hub_if == "basher_6bolt" else default_wheel_slw
    assert len(wheel.rim.solid.solids().vals()) == 1
    assert len(wheel.face.solid.solids().vals()) == 1
    assert len(wheel.hub.solid.solids().vals()) == 1
    # RcWheel.solid is a 2-body compound (never fused via union)
    assert len(wheel.solid.val().Solids()) == 2


# ── Seated zero-interference + positive control ──────────────────────────────


@pytest.mark.parametrize(
    ("hub_if", "hex_size"),
    [("basher_6bolt", 14.0), ("basher_6bolt", 12.0), ("slw", 12.0)],
)
def test_seated_zero_interference_with_positive_control(
    hub_if: str,
    hex_size: float,
    default_wheel_basher: RcWheel,
    default_wheel_slw: RcWheel,
) -> None:
    if (hub_if, hex_size) == ("basher_6bolt", 14.0):
        wheel = default_wheel_basher
    elif (hub_if, hex_size) == ("slw", 12.0):
        wheel = default_wheel_slw
    else:
        wheel = RcWheel(
            preset="2.2_mt",
            hub_interface=hub_if,
            hex_across_flats=hex_size,
            profile="fdm_standard",
        )
    assert _intersect_volume(wheel.rim.solid, wheel.hub.solid) < 1e-3

    # Positive control: shift Hub +1.0 mm into Rim — MUST detect real collision
    shifted_hub = wheel.hub.solid.translate((0.0, 0.0, 1.0))
    assert _intersect_volume(wheel.rim.solid, shifted_hub) > 50.0


@pytest.mark.parametrize("profile_name", ["fdm_standard", "petg", "resin_precise", "cnc"])
def test_basher6bolt_zero_interference_across_print_profiles(
    profile_name: str,
    default_wheel_basher: RcWheel,
) -> None:
    wheel = (
        default_wheel_basher
        if profile_name == "fdm_standard"
        else RcWheel(
            preset="2.2_mt",
            hub_interface="basher_6bolt",
            hex_across_flats=14.0,
            profile=profile_name,
        )
    )
    assert _intersect_volume(wheel.rim.solid, wheel.hub.solid) < 1e-3
    # Rim opens to a Ø 12.2+ mm center wrench bore; Hub raises a central nut boss above +2.8 mm
    rim_wrench_bore_void = cq.Workplane("XY", origin=(0, 0, 0.5)).circle(5.9).extrude(5.0)
    hub_nut_boss_solid = (
        cq.Workplane("XY", origin=(0, 0, 3.1))
        .circle(5.6)
        .circle(3.2)
        .extrude(0.5)
    )
    assert _intersect_volume(wheel.rim.solid, rim_wrench_bore_void) < 1e-3
    assert _intersect_volume(wheel.hub.solid, hub_nut_boss_solid) > 3.0


# ── Kinematic torque-clutch engagement (rotational test) ─────────────────────


def test_basher6bolt_torque_clutch_kinematic_engagement(
    default_wheel_basher: RcWheel,
) -> None:
    """Seated hub has 0 interference at 0 deg and locks positively at 5 deg."""
    wheel = default_wheel_basher
    assert _intersect_volume(wheel.rim.solid, wheel.hub.solid) < 1e-3

    rotated_hub = wheel.hub.solid.rotate((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 5.0)
    engaged_vol = _intersect_volume(wheel.rim.solid, rotated_hub)
    assert engaged_vol > 10.0, (
        f"Expected positive torque-clutch engagement at 5 deg, got {engaged_vol:.3f} mm^3"
    )


# ── Internal geometry, Monster Beetle silhouette, & axle-nut boss recess ─────


def test_monster_beetle_features_and_internal_cavities(
    default_wheel_basher: RcWheel,
    default_wheel_slw: RcWheel,
) -> None:
    """Probe Monster Beetle cutouts, counterbores, rear gussets, pockets, and nut well."""
    prof = get_profile("fdm_standard")
    hub_if = Basher6BoltInterface()

    # 14 mm hex coplanar wall >= 1.9 mm to M3 pilot tap on Basher6Bolt (21 mm BCD)
    fits, min_wall = hub_if.check_hex_clearance(14.0, profile=prof)
    assert fits is True
    assert min_wall >= 1.9

    wheel = default_wheel_basher
    rim = wheel.rim.solid
    face = wheel.face.solid
    hub = wheel.hub.solid

    bb_rim = rim.val().BoundingBox()
    bb_face = face.val().BoundingBox()
    assert abs(bb_rim.zlen - 48.0) < 1e-3
    assert abs(bb_rim.zmax - 19.0) < 1e-3
    assert abs(bb_rim.zmin - (-29.0)) < 1e-3
    assert abs(bb_face.zmin - 0.0) < 1e-3
    # Non-recessed flat dish floor (6.0 mm, collar_height=0.0, recess_bolts=False)
    assert abs(bb_face.zmax - 6.0) < 1e-3

    # Open 13.0 mm deep dish above web floor
    dish_void_probe = (
        cq.Workplane(
            "XY",
            origin=(
                19.0 * math.cos(math.radians(15.0)),
                19.0 * math.sin(math.radians(15.0)),
                6.2,
            ),
        )
        .circle(1.0)
        .extrude(12.3)
    )
    dish_web_ctrl = (
        cq.Workplane(
            "XY",
            origin=(
                19.0 * math.cos(math.radians(15.0)),
                19.0 * math.sin(math.radians(15.0)),
                0.5,
            ),
        )
        .circle(1.0)
        .extrude(5.3)
    )
    assert _intersect_volume(rim, dish_void_probe) < 1e-3
    assert _intersect_volume(rim, dish_web_ctrl) > 5.0

    # Open center wrench bore in Rim (printed dia 12.50 mm) + raised Hub nut boss at Z = +3.90 mm
    rim_center_bore_void = cq.Workplane("XY", origin=(0.0, 0.0, 0.5)).circle(6.0).extrude(5.0)
    rim_bore_wall_ctrl = (
        cq.Workplane("XY", origin=(0.0, 0.0, 3.2))
        .circle(8.2)
        .circle(6.6)
        .extrude(2.6)
    )
    assert _intersect_volume(rim, rim_center_bore_void) < 1e-3
    assert _intersect_volume(rim, rim_bore_wall_ctrl) > 5.0

    assert abs(wheel.hub.nut_seat_z - 3.90) < 1e-3
    hub_axle_bore_void = cq.Workplane("XY", origin=(0.0, 0.0, -4.5)).circle(2.4).extrude(8.3)
    hub_nut_boss_solid = (
        cq.Workplane("XY", origin=(0.0, 0.0, 3.0))
        .circle(5.6)
        .circle(3.2)
        .extrude(0.85)
    )
    hub_nut_boss_above_void = (
        cq.Workplane("XY", origin=(0.0, 0.0, 3.95))
        .circle(5.6)
        .circle(3.2)
        .extrude(0.55)
    )
    assert _intersect_volume(hub, hub_axle_bore_void) < 1e-3
    assert _intersect_volume(hub, hub_nut_boss_solid) > 5.0
    assert _intersect_volume(hub, hub_nut_boss_above_void) < 1e-3

    # 1. Outer half-circle cutouts at 30 deg flush against inner rim wall (R_in = 24.20):
    #    - VOID inside half-circle at (R=22.0, 30 deg) & right at wall edge (R=23.7, 30 deg)
    #    - SOLID spoke land at (R=22.0, 0 deg)
    #    - SOLID unbroken barrel drum wall outside half-circle at (R=25.7, 30 deg)
    half_void_probe = (
        cq.Workplane(
            "XY",
            origin=(
                22.0 * math.cos(math.radians(30.0)),
                22.0 * math.sin(math.radians(30.0)),
                0.5,
            ),
        )
        .circle(1.0)
        .extrude(5.0)
    )
    spoke_land_ctrl = (
        cq.Workplane("XY", origin=(22.0, 0.0, 0.5))
        .circle(1.0)
        .extrude(5.0)
    )
    barrel_wall_ctrl = (
        cq.Workplane(
            "XY",
            origin=(
                25.7 * math.cos(math.radians(30.0)),
                25.7 * math.sin(math.radians(30.0)),
                0.5,
            ),
        )
        .circle(0.8)
        .extrude(5.0)
    )
    half_edge_probe = (
        cq.Workplane(
            "XY",
            origin=(
                23.7 * math.cos(math.radians(30.0)),
                23.7 * math.sin(math.radians(30.0)),
                0.5,
            ),
        )
        .circle(0.4)
        .extrude(5.0)
    )
    assert _intersect_volume(rim, half_void_probe) < 1e-3
    assert _intersect_volume(rim, half_edge_probe) < 1e-3
    assert _intersect_volume(rim, spoke_land_ctrl) > 5.0
    assert _intersect_volume(rim, barrel_wall_ctrl) > 5.0

    # 2. Middle staggered full round holes at 0 deg (R=15.803, dia 6.40 mm):
    #    - VOID at (R=15.803, 0 deg)
    #    - SOLID radial bridge at (R=15.9, 30 deg)
    inner_void_probe = (
        cq.Workplane("XY", origin=(15.803, 0.0, 0.5))
        .circle(2.0)
        .extrude(5.0)
    )
    inner_land_ctrl = (
        cq.Workplane(
            "XY",
            origin=(
                15.9 * math.cos(math.radians(30.0)),
                15.9 * math.sin(math.radians(30.0)),
                0.5,
            ),
        )
        .circle(1.2)
        .extrude(5.0)
    )
    assert _intersect_volume(rim, inner_void_probe) < 1e-3
    assert _intersect_volume(rim, inner_land_ctrl) > 5.0

    # 3. Non-recessed M3 lug-bolt through-bores (proud heads sit on flat rim top):
    bx, by = hub_if.bolt_positions()[0]
    bolt_bore_void = cq.Workplane("XY", origin=(bx, by, 0.5)).circle(1.5).extrude(5.0)
    bolt_head_seat_ctrl = (
        cq.Workplane("XY", origin=(bx, by, 3.2))
        .circle(2.7)
        .circle(2.1)
        .extrude(2.6)
    )
    assert _intersect_volume(rim, bolt_bore_void) < 1e-3
    assert _intersect_volume(rim, bolt_head_seat_ctrl) > 3.0  # proud head seat (no recess)

    # 4. Rim Basher6Bolt torque-pocket ceiling at Z = 3.00 (2.8 + 0.20 slip.axial):
    pocket_void_probe = (
        cq.Workplane("XY", origin=(0, 0, 2.50))
        .circle(9.8)
        .circle(7.5)
        .extrude(0.45)
    )
    pocket_roof_probe = (
        cq.Workplane("XY", origin=(0, 0, 3.05))
        .circle(9.8)
        .circle(7.5)
        .extrude(0.45)
    )
    assert _intersect_volume(rim, pocket_void_probe) < 1e-3
    assert _intersect_volume(rim, pocket_roof_probe) > 5.0

    # 4b. 45-deg rear spoke gusset buttresses (Z in [-4.5, 0.0]):
    #     SOLID behind spoke (R=22.0, 0 deg) & deep root (R=23.85, Z in [-3.9, -3.4]);
    #     VOID inside half-circle (R=22.0, 30 deg) and inboard (R=18.5, 0 deg).
    gusset_solid_probe = (
        cq.Workplane("XY", origin=(22.0, 0.0, -1.6))
        .circle(0.6)
        .extrude(1.2)
    )
    gusset_deep_probe = (
        cq.Workplane("XY", origin=(23.85, 0.0, -3.9))
        .circle(0.25)
        .extrude(0.5)
    )
    gusset_cutout_void = (
        cq.Workplane(
            "XY",
            origin=(
                22.0 * math.cos(math.radians(30.0)),
                22.0 * math.sin(math.radians(30.0)),
                -1.6,
            ),
        )
        .circle(0.6)
        .extrude(1.2)
    )
    gusset_inboard_void = (
        cq.Workplane("XY", origin=(18.5, 0.0, -1.6))
        .circle(0.6)
        .extrude(1.2)
    )
    assert _intersect_volume(rim, gusset_solid_probe) > 1.0
    assert _intersect_volume(rim, gusset_deep_probe) > 0.05
    assert _intersect_volume(rim, gusset_cutout_void) < 1e-3
    assert _intersect_volume(rim, gusset_inboard_void) < 1e-3

    # 5. SLW Rim pilot pocket shoulder at Z = 2.20 (2.0 + 0.20 slip.axial):
    rim_slw = default_wheel_slw.rim.solid
    slw_void_probe = (
        cq.Workplane("XY", origin=(0, 0, 1.7))
        .circle(6.35)
        .circle(5.95)
        .extrude(0.45)
    )
    slw_roof_probe = (
        cq.Workplane("XY", origin=(0, 0, 2.25))
        .circle(6.35)
        .circle(5.95)
        .extrude(0.45)
    )
    assert _intersect_volume(rim_slw, slw_void_probe) < 1e-3
    assert _intersect_volume(rim_slw, slw_roof_probe) > 1.0

    # 6. Hub 14 mm hex roof at Z = +0.70 (invariant 3.20 mm floor up to nut_seat_z = +3.90):
    hex_void_probe = (
        cq.Workplane("XY", origin=(0, 0, 0.20))
        .circle(6.5)
        .circle(3.5)
        .extrude(0.45)
    )
    hex_roof_probe = (
        cq.Workplane("XY", origin=(0, 0, 0.75))
        .circle(6.5)
        .circle(3.5)
        .extrude(0.45)
    )
    assert _intersect_volume(hub, hex_void_probe) < 1e-3
    assert _intersect_volume(hub, hex_roof_probe) > 5.0


# ── Offset sweep & guardrails ────────────────────────────────────────────────


def test_wheel_offset_sweep_and_guardrails(default_rim_basher: WheelRim) -> None:
    offsets = [0.0, 4.0, 8.0, 12.0, 18.0]
    hub_off8 = None
    for off in offsets:
        hub = WheelHub(
            hex_across_flats=14.0,
            wheel_offset=off,
            hub_interface="basher_6bolt",
            preset="2.2_mt",
            profile="fdm_standard",
        )
        assert len(hub.solid.solids().vals()) == 1
        zmin = hub.solid.val().BoundingBox().zmin
        assert abs(zmin - (-5.0 - off)) < 1e-3
        # Invariant 3.20 mm axial clamping floor between hex roof and nut seat
        hex_roof_z = zmin + hub.hex_depth + 0.20
        assert abs((hub.nut_seat_z - hex_roof_z) - 3.20) < 1e-3
        if off == 8.0:
            hub_off8 = hub

    # High positive offset (8.0 mm): recessed nut well at Z = -4.10 above -7.30 hex roof
    assert hub_off8 is not None
    well_void_probe = (
        cq.Workplane("XY", origin=(0, 0, -3.9))
        .circle(5.8)
        .circle(3.2)
        .extrude(6.5)
    )
    floor_solid_probe = (
        cq.Workplane("XY", origin=(0, 0, -7.1))
        .circle(5.8)
        .circle(3.2)
        .extrude(2.8)
    )
    hex_below_void = (
        cq.Workplane("XY", origin=(0, 0, -12.0))
        .circle(5.8)
        .circle(3.2)
        .extrude(4.5)
    )
    assert _intersect_volume(hub_off8.solid, well_void_probe) < 1e-3
    assert _intersect_volume(hub_off8.solid, floor_solid_probe) > 5.0
    assert _intersect_volume(hub_off8.solid, hex_below_void) < 1e-3

    # Deadband edge case: nut_seat_z == interlock_depth (+2.80 mm at offset = 1.1 mm)
    rim_22 = default_rim_basher
    hub_deadband = WheelHub(
        hex_across_flats=14.0,
        wheel_offset=1.1,
        hub_interface="basher_6bolt",
        preset="2.2_mt",
        profile="fdm_standard",
    )
    assert len(hub_deadband.solid.solids().vals()) == 1
    assert abs(hub_deadband.nut_seat_z - 2.80) < 1e-6
    assert _intersect_volume(rim_22.solid, hub_deadband.solid) < 1e-3

    # Excessive negative offset or oversized hex depth must fail hex-roof guardrail
    with pytest.raises(ValueError, match="hex roof"):
        WheelHub(
            hex_across_flats=14.0,
            wheel_offset=-1.0,
            hub_interface="basher_6bolt",
            preset="2.2_mt",
            profile="fdm_standard",
        )
    with pytest.raises(ValueError, match="hex roof"):
        WheelHub(
            hex_across_flats=12.0,
            hex_depth=5.5,
            hub_interface="slw",
            preset="2.2_mt",
            profile="fdm_standard",
        )


def test_direct_hub_height_adjustment(
    default_rim_basher: WheelRim,
    default_wheel_slw: RcWheel,
) -> None:
    """Verify direct hub_height (length) adjusts Hub height independently of rim preset."""
    rim_22 = default_rim_basher
    for h in (5.0, 8.89, 12.0, 18.0, 25.0):
        hub = WheelHub(
            hex_across_flats=14.0,
            hub_height=h,
            hub_interface="basher_6bolt",
            preset="2.2_mt",
            profile="fdm_standard",
        )
        assert len(hub.solid.solids().vals()) == 1
        assert abs(hub.hub_height - h) < 1e-6
        assert abs(hub.hub_thickness - h) < 1e-6
        assert abs(hub.wheel_offset - (h - 5.0)) < 1e-6
        zmin = hub.solid.val().BoundingBox().zmin
        assert abs(zmin - (-h)) < 1e-3
        hex_roof_z = zmin + hub.hex_depth + 0.20
        assert abs((hub.nut_seat_z - hex_roof_z) - 3.20) < 1e-3
        assert _intersect_volume(rim_22.solid, hub.solid) < 1e-3

    # Forwarding through RcWheel and assemble()
    wheel = RcWheel(preset="2.2_mt", hub_height=12.0, profile="fdm_standard")
    assert abs(wheel.hub.hub_height - 12.0) < 1e-6
    assert abs(wheel.hub.solid.val().BoundingBox().zmin - (-12.0)) < 1e-3
    assert _intersect_volume(wheel.rim.solid, wheel.hub.solid) < 1e-3

    parts = assemble(preset="2.2_mt", hub_height=12.0, profile="fdm_standard")
    assert abs(parts[1][0].val().BoundingBox().zmin - (-12.0)) < 1e-3

    # Direct hub_height also supports stepped 14 mm SLW hubs
    rim_slw = default_wheel_slw.rim
    hub_slw14 = WheelHub(
        hex_across_flats=14.0,
        hub_height=15.0,
        hub_interface="slw",
        preset="2.2_mt",
        profile="fdm_standard",
    )
    assert hub_slw14.fits_coplanar is False
    assert len(hub_slw14.solid.solids().vals()) == 1
    assert abs(hub_slw14.solid.val().BoundingBox().zmin - (-15.0)) < 1e-3
    assert _intersect_volume(rim_slw.solid, hub_slw14.solid) < 1e-3

    # Guardrails for invalid or conflicting hub_height inputs
    for bad_h in (0.0, -2.0):
        with pytest.raises(ValueError, match="hub_height must be positive"):
            WheelHub(hub_height=bad_h, preset="2.2_mt", profile="fdm_standard")
    with pytest.raises(ValueError, match="hex roof"):
        WheelHub(hub_height=4.0, preset="2.2_mt", profile="fdm_standard")
    with pytest.raises(ValueError, match="hub_thickness"):
        WheelHub(
            hub_height=4.0, hex_depth=2.0, preset="2.2_mt", profile="fdm_standard"
        )
    with pytest.raises(ValueError, match="not both"):
        WheelHub(
            wheel_offset=4.0,
            hub_height=12.0,
            preset="2.2_mt",
            profile="fdm_standard",
        )


# ── Generalization presets (incl. 1.9, 2.8, stepped 2.2/3.0 SCT) ─────────────


@pytest.mark.parametrize("preset_name", sorted(WHEEL_PRESETS.keys()))
def test_all_wheel_presets_build_cleanly(
    preset_name: str,
    default_wheel_basher: RcWheel,
) -> None:
    wheel = (
        default_wheel_basher
        if preset_name == "2.2_mt"
        else RcWheel(
            preset=preset_name,
            hub_interface="basher_6bolt",
            hex_across_flats=14.0,
            profile="fdm_standard",
        )
    )
    spec = WHEEL_PRESETS[preset_name]
    bb = wheel.rim.solid.val().BoundingBox()
    expected_max_od = (
        max(spec.outer_bead_diameter, spec.resolved_inner_bead_diameter())
        + 2.0 * spec.flange_height
    )
    assert abs(bb.zlen - spec.width) < 1e-2
    assert abs(bb.xlen - expected_max_od) < 0.05
    assert _intersect_volume(wheel.rim.solid, wheel.hub.solid) < 1e-3


# ── SLW + 14 mm hex clash protection ─────────────────────────────────────────


def test_slw_14mm_hex_clash_protection_and_stepped_hub(
    default_wheel_slw: RcWheel,
) -> None:
    slw = SlwInterface()
    fits, _ = slw.check_hex_clearance(14.0, profile="fdm_standard")
    assert fits is False

    # Zero and small offsets on SLW + 14 mm cannot reach >= 5 mm real flange
    # engagement (bolt_entry_z = 0.0, not +interlock_depth) -> ValueError
    for bad_offset in (0.0, 1.0):
        with pytest.raises(ValueError, match="does not fit coplanar"):
            WheelHub(
                hex_across_flats=14.0,
                wheel_offset=bad_offset,
                hub_interface="slw",
                preset="2.2_mt",
                profile="fdm_standard",
            )

    # Sufficient positive offset builds a valid stepped 14 mm SLW hub
    rim = default_wheel_slw.rim
    hub = WheelHub(
        hex_across_flats=14.0,
        wheel_offset=10.0,
        hub_interface="slw",
        preset="2.2_mt",
        profile="fdm_standard",
    )
    assert hub.fits_coplanar is False
    assert len(hub.solid.solids().vals()) == 1
    assert _intersect_volume(rim.solid, hub.solid) < 1e-3


# ── Polymorphic face injection, exploded view, assemble(), and demo() ────────


def test_polymorphic_face_exploded_and_helpers(
    default_face: MonsterBeetleFace,
) -> None:
    solid_dish_face = MonsterBeetleFace(
        preset="2.2_mt",
        hub_interface="basher_6bolt",
        hole_count=0,
        profile="fdm_standard",
    )
    no_inner_face = MonsterBeetleFace(
        preset="2.2_mt",
        hub_interface="basher_6bolt",
        hole_count=6,
        inner_hole_diameter=0.0,
        profile="fdm_standard",
    )
    assert len(solid_dish_face.solid.solids().vals()) == 1
    assert len(no_inner_face.solid.solids().vals()) == 1
    assert solid_dish_face.solid.val().Volume() > no_inner_face.solid.val().Volume()
    assert no_inner_face.solid.val().Volume() > default_face.solid.val().Volume()

    # Optional recessed lug-bolt counterbore mode remains supported on thicker webs
    thick_flat_face = MonsterBeetleFace(
        preset="2.2_mt", web_thickness=8.5, recess_bolts=False, profile="fdm_standard"
    )
    recessed_face = MonsterBeetleFace(
        preset="2.2_mt", web_thickness=8.5, recess_bolts=True, profile="fdm_standard"
    )
    assert len(recessed_face.solid.solids().vals()) == 1
    assert recessed_face.solid.val().Volume() < thick_flat_face.solid.val().Volume()

    wheel = RcWheel(
        preset="2.2_mt",
        hub_interface="basher_6bolt",
        face=no_inner_face,
        exploded=24.0,
        profile="fdm_standard",
    )
    assert wheel.face is no_inner_face
    assert wheel.rim.face is no_inner_face
    assert len(wheel.solid.val().Solids()) == 2

    # Mismatched face raises ValueError
    other_face = MonsterBeetleFace(preset="2.8_mt", profile="fdm_standard")
    with pytest.raises(ValueError, match="different WheelSpec"):
        RcWheel(preset="2.2_mt", face=other_face, profile="fdm_standard")

    parts = assemble(preset="2.2_mt", exploded=15.0, profile="fdm_standard")
    assert len(parts) == 2
    assert [name for _, name, _ in parts] == ["WheelRim", "WheelHub"]

    demo_items = WheelHub.demo()
    assert len(demo_items) == 3


# ── Optional barrel vent holes ───────────────────────────────────────────────


def test_optional_barrel_vent_holes(
    default_rim_basher: WheelRim,
    default_wheel_basher: RcWheel,
    default_face: MonsterBeetleFace,
) -> None:
    """Verify barrels default to unvented (vented=False) and vented=True cuts vents."""
    # On 2.2_mt, z_vent = z_mid() = -5.0 mm, drum wall R spans [24.20, 27.20],
    # and radial vents (dia 2.5 mm) sit at 0 deg (+X) and 180 deg (-X) when enabled.
    vent_probe = cq.Workplane("YZ", origin=(24.5, 0.0, -5.0)).circle(0.9).extrude(2.4)
    wall_ctrl = vent_probe.rotate((0, 0, 0), (0, 0, 1), 90.0)

    rim_unvented = default_rim_basher
    assert rim_unvented.vented is False
    assert _intersect_volume(rim_unvented.solid, vent_probe) > 5.0
    assert _intersect_volume(rim_unvented.solid, wall_ctrl) > 5.0

    wheel_unvented = default_wheel_basher
    assert wheel_unvented.rim.vented is False
    assert len(wheel_unvented.rim.solid.solids().vals()) == 1
    assert len(wheel_unvented.solid.val().Solids()) == 2
    assert _intersect_volume(wheel_unvented.rim.solid, vent_probe) > 5.0
    assert _intersect_volume(wheel_unvented.rim.solid, wheel_unvented.hub.solid) < 1e-3

    rim_vented = WheelRim(preset="2.2_mt", vented=True, profile="fdm_standard")
    assert rim_vented.vented is True
    assert _intersect_volume(rim_vented.solid, vent_probe) < 1e-3
    assert _intersect_volume(rim_vented.solid, wall_ctrl) > 5.0
    assert (
        wheel_unvented.rim.solid.val().Volume()
        > rim_vented.solid.val().Volume() + 20.0
    )

    rim_zero_vents = WheelRim(
        preset="2.2_mt", vented=True, vent_holes=0, profile="fdm_standard"
    )
    assert rim_zero_vents.vented is False
    assert (
        abs(
            rim_zero_vents.solid.val().Volume()
            - wheel_unvented.rim.solid.val().Volume()
        )
        < 1e-3
    )

    rim_consistent = WheelRim(
        preset="2.2_mt", vented=False, vent_holes=0, profile="fdm_standard"
    )
    assert rim_consistent.vented is False

    # Pre-built face must remain spec-compatible when assembly enables vented=True
    custom_face = default_face
    wheel_with_face = RcWheel(
        preset="2.2_mt", face=custom_face, vented=True, profile="fdm_standard"
    )
    assert wheel_with_face.face is custom_face
    assert wheel_with_face.rim.vented is True

    parts = assemble(preset="2.2_mt", profile="fdm_standard")
    assert len(parts) == 2
    assert [name for _, name, _ in parts] == ["WheelRim", "WheelHub"]
    assert _intersect_volume(parts[0][0], vent_probe) > 5.0

    parts_vented = assemble(preset="2.2_mt", vented=True, profile="fdm_standard")
    assert _intersect_volume(parts_vented[0][0], vent_probe) < 1e-3

    with pytest.raises(ValueError, match="defaults to vented=False"):
        WheelRim(preset="2.2_mt", vent_holes=2, profile="fdm_standard")
    with pytest.raises(ValueError, match="defaults to vented=False"):
        WheelRim(preset="2.2_mt", vented=False, vent_holes=2, profile="fdm_standard")
    with pytest.raises(ValueError, match="defaults to vented=False"):
        RcWheel(preset="2.2_mt", vented=False, vent_holes=2, profile="fdm_standard")
