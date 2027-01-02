# SPDX-License-Identifier: Apache-2.0

"""Tests for basher 2-piece and scale 3-piece RC wheels (vibe_cading.rc.wheels)."""

from __future__ import annotations

from functools import lru_cache
import inspect
import math

import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec

from vibe_cading.geometry import Solid
from vibe_cading.print_settings import get_profile
from vibe_cading.rc.wheels import (
    WHEEL_FACEPLATES,
    WHEEL_FACES,
    WHEEL_PRESETS,
    Basher5BoltInterface,
    Basher6BoltInterface,
    HubInterface,
    MeshFaceplate,
    ModularRcWheel,
    MonsterBeetleFace,
    MonsterBeetleFaceplate,
    RcWheel,
    SlwInterface,
    WheelCore,
    WheelFace,
    WheelFaceplate,
    WheelHub,
    WheelRim,
    WheelSpec,
    assemble,
    assemble_modular,
    resolve_wheel_spec,
)


def _cyl(radius: float, height: float, origin: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> Solid:
    ax = gp_Ax2(gp_Pnt(*origin), gp_Dir(0.0, 0.0, 1.0))
    return Solid(BRepPrimAPI_MakeCylinder(ax, radius, height).Shape())


def _ring(
    r_outer: float,
    r_inner: float,
    height: float,
    origin: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> Solid:
    return _cyl(r_outer, height, origin).cut(_cyl(r_inner, height + 2.0, (origin[0], origin[1], origin[2] - 1.0)))


def _hex_prism(across_flats: float, height: float, z0: float = 0.0) -> Solid:
    corner_r = (across_flats / 2.0) / math.cos(math.radians(30.0))
    poly = BRepBuilderAPI_MakePolygon()
    for i in range(6):
        ang = math.radians(i * 60.0)
        poly.Add(gp_Pnt(corner_r * math.cos(ang), corner_r * math.sin(ang), z0))
    poly.Close()
    face = BRepBuilderAPI_MakeFace(poly.Wire()).Face()
    return Solid(BRepPrimAPI_MakePrism(face, gp_Vec(0.0, 0.0, height)).Shape())


def _radial_cyl_x(
    radius: float,
    length: float,
    origin: tuple[float, float, float],
) -> Solid:
    ax = gp_Ax2(gp_Pnt(*origin), gp_Dir(1.0, 0.0, 0.0))
    return Solid(BRepPrimAPI_MakeCylinder(ax, radius, length).Shape())


def _intersect_volume(a: Solid, b: Solid) -> float:
    inter = a.intersect(b)
    return sum(s.volume for s in inter.solids())


def _dummy_m4_locknut(nut_seat_z: float) -> Solid:
    """Simulated M4 flanged wheel locknut (Ø10x1.2 flange + 7mm hex x 5.0 + Ø4x2.0 axle tip)."""
    flange = _cyl(5.0, 1.2, (0.0, 0.0, nut_seat_z))
    hex_body = _hex_prism(7.0, 5.0, z0=nut_seat_z)
    axle_tip = _cyl(2.0, 2.0, (0.0, 0.0, nut_seat_z + 5.0))
    return flange.union(hex_body).union(axle_tip)


def _dummy_bolt_shanks(
    hub_interface: HubInterface,
    z_bottom: float,
    z_top: float,
    radius: float = 1.4,
) -> list[Solid]:
    """Simulated central hub bolt shanks spanning ``[z_bottom, z_top]``."""
    height = z_top - z_bottom
    return [
        _cyl(radius, height, (bx, by, z_bottom))
        for bx, by in hub_interface.bolt_positions()
    ]


# ── Module-scoped immutable fixtures ─────────────────────────────────────────


def _canonical_init_items(cls: type, kwargs: dict[str, object]) -> tuple[tuple[str, object], ...]:
    """Bind ``kwargs`` against ``cls.__init__`` (flattening ``**spec_overrides``)."""
    bound = inspect.signature(cls.__init__).bind(None, **kwargs)
    bound.apply_defaults()
    args = {k: v for k, v in bound.arguments.items() if k != "self"}
    overrides = args.pop("spec_overrides", None)
    if isinstance(overrides, dict):
        args.update(overrides)
    return tuple(sorted(args.items()))


@lru_cache(maxsize=None)
def _cached_modular_wheel_keyed(
    bound_items: tuple[tuple[str, object], ...],
) -> ModularRcWheel:
    return ModularRcWheel(**dict(bound_items))


def _cached_modular_wheel(**kwargs: object) -> ModularRcWheel:
    """Return a module-cached ModularRcWheel keyed by live __init__ defaults."""
    return _cached_modular_wheel_keyed(_canonical_init_items(ModularRcWheel, kwargs))


@lru_cache(maxsize=None)
def _cached_mesh_faceplate_keyed(
    bound_items: tuple[tuple[str, object], ...],
) -> MeshFaceplate:
    return MeshFaceplate(**dict(bound_items))


def _cached_mesh_faceplate(**kwargs: object) -> MeshFaceplate:
    """Return a module-cached MeshFaceplate keyed by live __init__ defaults."""
    return _cached_mesh_faceplate_keyed(_canonical_init_items(MeshFaceplate, kwargs))


@pytest.fixture(scope="module")
def default_basher_face() -> MonsterBeetleFace:
    return MonsterBeetleFace(
        preset="2.2_mt", hub_interface="basher_6bolt", profile="fdm_standard"
    )


@pytest.fixture(scope="module")
def default_basher_rim() -> WheelRim:
    return WheelRim(preset="2.2_mt", hub_interface="basher_6bolt", profile="fdm_standard")


@pytest.fixture(scope="module")
def default_basher_6lug() -> RcWheel:
    return RcWheel(
        preset="2.2_mt",
        hub_interface="basher_6bolt",
        hex_across_flats=14.0,
        profile="fdm_standard",
    )


@pytest.fixture(scope="module")
def default_basher_5lug() -> RcWheel:
    return RcWheel(
        preset="2.2_mt",
        hub_interface="basher_5bolt",
        hex_across_flats=14.0,
        profile="fdm_standard",
    )


@pytest.fixture(scope="module")
def default_basher_slw() -> RcWheel:
    return RcWheel(
        preset="2.2_mt",
        hub_interface="slw",
        hex_across_flats=12.0,
        profile="fdm_standard",
    )


@pytest.fixture(scope="module")
def default_mesh_6lug() -> MeshFaceplate:
    return MeshFaceplate(
        preset="2.2_mt", hub_interface="basher_6bolt", profile="fdm_standard"
    )


@pytest.fixture(scope="module")
def default_mb_6lug() -> MonsterBeetleFaceplate:
    return MonsterBeetleFaceplate(
        preset="2.2_mt", hub_interface="basher_6bolt", profile="fdm_standard"
    )


@pytest.fixture(scope="module")
def default_core_basher6() -> WheelCore:
    return WheelCore(preset="2.2_mt", hub_interface="basher_6bolt", profile="fdm_standard")


@pytest.fixture(scope="module")
def default_modular_basher6() -> ModularRcWheel:
    return ModularRcWheel(
        preset="2.2_mt",
        hub_interface="basher_6bolt",
        faceplate="mesh",
        hex_across_flats=14.0,
        profile="fdm_standard",
    )


@pytest.fixture(scope="module")
def default_modular_basher5() -> ModularRcWheel:
    return ModularRcWheel(
        preset="2.2_mt",
        hub_interface="basher_5bolt",
        faceplate="mesh",
        hex_across_flats=14.0,
        profile="fdm_standard",
    )


@pytest.fixture(scope="module")
def default_modular_slw() -> ModularRcWheel:
    return ModularRcWheel(
        preset="2.2_mt",
        hub_interface="slw",
        faceplate="mesh",
        hex_across_flats=12.0,
        profile="fdm_standard",
    )


# ── Protocol & contract compliance ───────────────────────────────────────────


def test_protocol_compliance(
    default_basher_face: MonsterBeetleFace,
    default_mesh_6lug: MeshFaceplate,
    default_mb_6lug: MonsterBeetleFaceplate,
) -> None:
    assert isinstance(Basher6BoltInterface(), HubInterface)
    assert isinstance(Basher5BoltInterface(), HubInterface)
    assert isinstance(SlwInterface(), HubInterface)
    assert isinstance(default_basher_face, WheelFace)
    assert isinstance(default_mesh_6lug, WheelFaceplate)
    assert isinstance(default_mb_6lug, WheelFaceplate)
    assert set(WHEEL_FACES.keys()) == {"monster_beetle"}
    assert set(WHEEL_FACEPLATES.keys()) == {"mesh", "monster_beetle"}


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


# ── 2-Piece Basher Wheel (WheelRim + MonsterBeetleFace + WheelHub) ───────────


@pytest.mark.parametrize("hub_if", ["basher_6bolt", "basher_5bolt", "slw"])
def test_basher_2piece_topology_and_kinematics(
    hub_if: str,
    default_basher_6lug: RcWheel,
    default_basher_5lug: RcWheel,
    default_basher_slw: RcWheel,
) -> None:
    wheel = {
        "basher_6bolt": default_basher_6lug,
        "basher_5bolt": default_basher_5lug,
        "slw": default_basher_slw,
    }[hub_if]
    assert wheel.rim.solid.solid_count == 1
    assert wheel.face.solid.solid_count == 1
    assert wheel.hub.solid.solid_count == 1
    assert wheel.solid.solid_count == 2

    # Seated zero-interference + positive control
    assert _intersect_volume(wheel.rim.solid, wheel.hub.solid) < 1e-3
    assert _intersect_volume(wheel.rim.solid, wheel.hub.solid.translate((0.0, 0.0, 1.0))) > 50.0

    if hub_if in ("basher_6bolt", "basher_5bolt"):
        rot_vol = _intersect_volume(wheel.rim.solid, wheel.hub.solid.rotate("Z", 5.0))
        assert rot_vol > 10.0


def test_basher_monster_beetle_features_and_guardrails(
    default_basher_6lug: RcWheel,
    default_basher_rim: WheelRim,
) -> None:
    rim = default_basher_6lug.rim.solid
    bb_rim = rim.bounding_box()
    assert abs(bb_rim.zlen - 48.0) < 1e-3
    assert abs(bb_rim.zmax - 19.0) < 1e-3
    assert abs(bb_rim.zmin - (-29.0)) < 1e-3

    # Outer half-circle cutout (30 deg) & inner round hole (0 deg) + rear 45-deg gusset
    half_void = _cyl(
        1.0,
        5.0,
        (22.0 * math.cos(math.radians(30.0)), 22.0 * math.sin(math.radians(30.0)), 0.5),
    )
    inner_void = _cyl(2.0, 5.0, (15.803, 0.0, 0.5))
    gusset_solid = _cyl(0.6, 1.2, (22.0, 0.0, -1.6))
    assert _intersect_volume(rim, half_void) < 1e-3
    assert _intersect_volume(rim, inner_void) < 1e-3
    assert _intersect_volume(rim, gusset_solid) > 1.0

    # Vented option cuts radial vents cleanly
    vent_probe = _radial_cyl_x(0.9, 2.4, (24.5, 0.0, -5.0))
    assert default_basher_rim.vented is False
    assert _intersect_volume(default_basher_rim.solid, vent_probe) > 5.0
    rim_vented = WheelRim(preset="2.2_mt", vented=True, profile="fdm_standard")
    assert rim_vented.vented is True
    assert _intersect_volume(rim_vented.solid, vent_probe) < 1e-3

    # Basher assemble() stays backwards-compatible
    parts = assemble(preset="2.2_mt", profile="fdm_standard")
    assert len(parts) == 2
    assert [name for _, name, _ in parts] == ["WheelRim", "WheelHub"]

    # SLW + recess_bolts=True breaches open center wrench bore -> fail loud
    with pytest.raises(ValueError, match="open center wrench bore"):
        MonsterBeetleFace(
            preset="2.2_mt",
            hub_interface="slw",
            web_thickness=8.5,
            recess_bolts=True,
            profile="fdm_standard",
        )

    # Mismatched hole_count that auto-scales cleanly must preserve bolt walls (>= 1.5 mm)
    # while explicit oversized inner_hole_diameter breaching a bolt wall must fail loud.
    for hub_if, other_count in (("basher_6bolt", 5), ("basher_5bolt", 6)):
        mb_auto = MonsterBeetleFace(
            preset="2.2_mt",
            hub_interface=hub_if,
            hole_count=other_count,
            profile="fdm_standard",
        )
        assert mb_auto.solid.solid_count == 1
        with pytest.raises(ValueError, match="clips bolt|clips lug"):
            MonsterBeetleFace(
                preset="2.2_mt",
                hub_interface=hub_if,
                hole_count=other_count,
                inner_hole_diameter=6.4,
                profile="fdm_standard",
            )


# ── 3-Piece Modular Scale Wheel (WheelCore + WheelFaceplate + WheelHub) ──────


@pytest.mark.parametrize("hub_if", ["basher_6bolt", "basher_5bolt", "slw"])
def test_single_solid_topology_3piece(
    hub_if: str,
    default_modular_basher6: ModularRcWheel,
    default_modular_basher5: ModularRcWheel,
    default_modular_slw: ModularRcWheel,
) -> None:
    wheel = {
        "basher_6bolt": default_modular_basher6,
        "basher_5bolt": default_modular_basher5,
        "slw": default_modular_slw,
    }[hub_if]
    assert wheel.core.solid.solid_count == 1
    assert wheel.faceplate is not None
    assert wheel.faceplate.solid.solid_count == 1
    assert wheel.hub.solid.solid_count == 1
    # ModularRcWheel.solid is a 3-body compound (never fused via union)
    assert wheel.solid.solid_count == 3


def test_bare_core_plus_hub_without_faceplate() -> None:
    wheel = ModularRcWheel(
        preset="2.2_mt",
        hub_interface="basher_5bolt",
        faceplate=None,
        web_style="solid",
        profile="fdm_standard",
    )
    assert wheel.faceplate is None
    assert wheel.core.solid.solid_count == 1
    assert wheel.hub.solid.solid_count == 1
    assert wheel.solid.solid_count == 2
    assert _intersect_volume(wheel.core.solid, wheel.hub.solid) < 1e-3

    with pytest.raises(ValueError, match="faceplate=None"):
        ModularRcWheel(preset="2.2_mt", faceplate=None, center_hole=False)


# ── Pairwise seated zero-interference + positive controls ────────────────────


@pytest.mark.parametrize(
    ("hub_if", "hex_size", "fp_name", "center_hole"),
    [
        ("basher_6bolt", 14.0, "mesh", True),
        ("basher_6bolt", 12.0, "mesh", False),
        ("basher_5bolt", 14.0, "mesh", True),
        ("basher_5bolt", 14.0, "monster_beetle", False),
        ("slw", 12.0, "mesh", True),
        ("slw", 12.0, "monster_beetle", False),
    ],
)
def test_pairwise_zero_interference_with_positive_controls(
    hub_if: str,
    hex_size: float,
    fp_name: str,
    center_hole: bool,
    default_modular_basher6: ModularRcWheel,
    default_modular_basher5: ModularRcWheel,
    default_modular_slw: ModularRcWheel,
) -> None:
    if (hub_if, hex_size, fp_name, center_hole) == ("basher_6bolt", 14.0, "mesh", True):
        wheel = default_modular_basher6
    elif (hub_if, hex_size, fp_name, center_hole) == ("basher_5bolt", 14.0, "mesh", True):
        wheel = default_modular_basher5
    elif (hub_if, hex_size, fp_name, center_hole) == ("slw", 12.0, "mesh", True):
        wheel = default_modular_slw
    else:
        wheel = _cached_modular_wheel(
            preset="2.2_mt",
            hub_interface=hub_if,
            faceplate=fp_name,
            center_hole=center_hole,
            hex_across_flats=hex_size,
            profile="fdm_standard",
        )
    assert wheel.faceplate is not None
    fp_world = wheel.faceplate.solid.translate((0.0, 0.0, wheel.core.spec.web_thickness))

    assert _intersect_volume(wheel.core.solid, wheel.hub.solid) < 1e-3
    assert _intersect_volume(wheel.core.solid, fp_world) < 1e-3
    assert _intersect_volume(fp_world, wheel.hub.solid) < 1e-3

    # Positive controls: axial shifts MUST detect real collision
    assert _intersect_volume(wheel.core.solid, wheel.hub.solid.translate((0.0, 0.0, 1.0))) > 50.0
    assert _intersect_volume(wheel.core.solid, fp_world.translate((0.0, 0.0, -1.0))) > 50.0


@pytest.mark.parametrize("profile_name", ["fdm_standard", "petg", "resin_precise", "cnc"])
@pytest.mark.parametrize("hub_if", ["basher_6bolt", "basher_5bolt"])
def test_zero_interference_across_print_profiles(
    profile_name: str,
    hub_if: str,
    default_modular_basher6: ModularRcWheel,
    default_modular_basher5: ModularRcWheel,
) -> None:
    if profile_name == "fdm_standard" and hub_if == "basher_6bolt":
        wheel = default_modular_basher6
    elif profile_name == "fdm_standard" and hub_if == "basher_5bolt":
        wheel = default_modular_basher5
    else:
        wheel = _cached_modular_wheel(
            preset="2.2_mt",
            hub_interface=hub_if,
            faceplate="mesh",
            hex_across_flats=14.0,
            profile=profile_name,
        )
    assert wheel.faceplate is not None
    fp_world = wheel.faceplate.solid.translate((0.0, 0.0, wheel.core.spec.web_thickness))
    assert _intersect_volume(wheel.core.solid, wheel.hub.solid) < 1e-3
    assert _intersect_volume(wheel.core.solid, fp_world) < 1e-3
    assert _intersect_volume(fp_world, wheel.hub.solid) < 1e-3


# ── Kinematic engagement: N-lobe clutch + central bolt-shank alignment ───────


@pytest.mark.parametrize("hub_if", ["basher_6bolt", "basher_5bolt", "slw"])
def test_clutch_and_bolt_alignment_kinematics(
    hub_if: str,
    default_modular_basher6: ModularRcWheel,
    default_modular_basher5: ModularRcWheel,
    default_modular_slw: ModularRcWheel,
) -> None:
    """Seated 0 deg clears clutch & N bolt shanks; 5 deg rotation engages positively."""
    wheel = {
        "basher_6bolt": default_modular_basher6,
        "basher_5bolt": default_modular_basher5,
        "slw": default_modular_slw,
    }[hub_if]
    assert wheel.faceplate is not None
    t_web = wheel.core.spec.web_thickness
    t_fp = wheel.faceplate.faceplate_thickness
    fp_world = wheel.faceplate.solid.translate((0.0, 0.0, t_web))

    # 1. Hub <-> Core N-lobe clutch rotational engagement (basher standards)
    if hub_if in ("basher_6bolt", "basher_5bolt"):
        assert _intersect_volume(wheel.core.solid, wheel.hub.solid) < 1e-3
        hub_rot_vol = _intersect_volume(wheel.core.solid, wheel.hub.solid.rotate("Z", 5.0))
        assert hub_rot_vol > 10.0, (
            f"{hub_if}: expected Hub-Core clutch engagement > 10 mm^3 at 5 deg, "
            f"got {hub_rot_vol:.3f}"
        )

    # 2. Central N bolt shanks pass through Faceplate -> Core freely at 0 deg
    #    and interfere when Faceplate rotates 5 deg relative to the bolt circle.
    shanks = _dummy_bolt_shanks(wheel.core.hub_interface, 0.2, t_web + t_fp - 0.2, radius=1.3)
    seated_bolt_vol = sum(
        _intersect_volume(wheel.core.solid, s) + _intersect_volume(fp_world, s)
        for s in shanks
    )
    assert seated_bolt_vol < 1e-3

    fp_rot = fp_world.rotate("Z", 5.0)
    rot_bolt_vol = sum(_intersect_volume(fp_rot, s) for s in shanks)
    assert rot_bolt_vol > 5.0, (
        f"{hub_if}: expected bolt-shank engagement > 5 mm^3 at 5 deg, got {rot_bolt_vol:.3f}"
    )


# ── Always-open Core bore, closed-cap M4 locknut clearance & 5-lug hex wall ──


@pytest.mark.parametrize("preset", ["2.2_mt", "1.9_crawler"])
@pytest.mark.parametrize(
    ("hub_if", "hex_af"),
    [("basher_6bolt", 14.0), ("basher_5bolt", 14.0), ("slw", 12.0)],
)
@pytest.mark.parametrize("fp_name", ["mesh", "monster_beetle"])
@pytest.mark.parametrize("profile_name", ["fdm_standard", "petg"])
def test_closed_center_cap_m4_locknut_clearance_and_always_open_core(
    preset: str,
    hub_if: str,
    hex_af: float,
    fp_name: str,
    profile_name: str,
) -> None:
    """Core always preserves open center wrench bore; closed cap clears M4 locknut + 2.0 mm tip."""
    wheel = _cached_modular_wheel(
        preset=preset,
        hub_interface=hub_if,
        faceplate=fp_name,
        center_hole=False,
        hex_across_flats=hex_af,
        profile=profile_name,
    )
    assert wheel.faceplate is not None
    assert wheel.faceplate.center_hole is False

    # Core ALWAYS keeps its center wrench bore open regardless of faceplate center_hole
    bore_probe_r = 5.4 if hub_if == "slw" else 5.9
    core_bore_void = _cyl(
        bore_probe_r,
        wheel.core.spec.web_thickness - 0.8,
        (0.0, 0.0, 0.4),
    )
    assert _intersect_volume(wheel.core.solid, core_bore_void) < 1e-3

    # Simulated M4 flange locknut + 2.0 mm stub axle seated on WheelHub clears closed cap
    fp_world = wheel.faceplate.solid.translate((0.0, 0.0, wheel.core.spec.web_thickness))
    nut = _dummy_m4_locknut(wheel.hub.nut_seat_z)
    assert _intersect_volume(fp_world, nut) < 1e-3

    # Also verify worst-case max_nut_seat_z (hub_interface.max_hex_roof_z + 3.20 mm)
    worst_nut = _dummy_m4_locknut(wheel.core.hub_interface.max_hex_roof_z + 3.20)
    assert _intersect_volume(fp_world, worst_nut) < 1e-3

    # Positive control: shifting the dummy locknut +5.0 mm MUST hit the cap roof
    assert _intersect_volume(fp_world, nut.translate((0.0, 0.0, 5.0))) > 5.0


def test_5lug_14mm_hex_wall_and_faceplate_dfam_guardrails() -> None:
    """Verify 5-lug 14 mm hex wall, SLW flange taper, recessed C3, and open-bore guardrails."""
    hub5_if = Basher5BoltInterface()
    for prof_name in ("fdm_standard", "petg"):
        fits, min_wall = hub5_if.check_hex_clearance(14.0, profile=prof_name)
        assert fits is True
        assert min_wall >= 1.50

    # 3D solid wall probe between closest bolt (234 deg) and 14 mm hex corner (240 deg)
    hub5 = WheelHub(
        hex_across_flats=14.0,
        hub_interface="basher_5bolt",
        preset="2.2_mt",
        profile="fdm_standard",
    )
    assert hub5.solid.solid_count == 1
    ang_b = math.radians(234.0)
    ang_h = math.radians(240.0)
    r_corner = (7.0 + 0.15) / math.cos(math.radians(30.0))
    bx, by = 11.0 * math.cos(ang_b), 11.0 * math.sin(ang_b)
    hx, hy = r_corner * math.cos(ang_h), r_corner * math.sin(ang_h)
    dx, dy = bx - hx, by - hy
    dist = math.hypot(dx, dy)
    ux, uy = dx / dist, dy / dist
    mid_d = (dist - 1.34) / 2.0
    wall_probe = _cyl(0.55, 3.0, (hx + ux * mid_d, hy + uy * mid_d, -3.5))
    assert _intersect_volume(hub5.solid, wall_probe) > 2.5

    # Custom thin-web SLW with center_hole=False must fail dome-wall guardrail loudly
    with pytest.raises(ValueError, match="dome wall"):
        MeshFaceplate(
            preset="2.2_mt",
            hub_interface="slw",
            center_hole=False,
            web_thickness=4.0,
            faceplate_thickness=3.2,
            profile="fdm_standard",
        )

    # Custom thin-web SLW with thick faceplate uses a 45-deg self-supporting flange taper
    from vibe_cading.tools.dfam_check import run_dfam_check

    slw_flange_fp = MeshFaceplate(
        preset="2.2_mt",
        hub_interface="slw",
        center_hole=False,
        web_thickness=4.1,
        faceplate_thickness=5.0,
        profile="fdm_standard",
    )
    slw_dfam = run_dfam_check(slw_flange_fp.solid)
    assert slw_dfam["checks"]["c1"]["ok"] is True
    assert slw_dfam["checks"]["c2"]["ok"] is True
    assert slw_dfam["checks"]["c3"]["ok"] is True

    # MeshFaceplate recessed lug bolts must retain >= 1.35 mm counterbore outer wall (DfAM C3)
    for hub_if in ("basher_6bolt", "basher_5bolt"):
        rec_fp = _cached_mesh_faceplate(
            preset="2.2_mt",
            hub_interface=hub_if,
            faceplate_thickness=5.0,
            recess_bolts=True,
            profile="fdm_standard",
        )
        rec_dfam = run_dfam_check(rec_fp.solid)
        assert rec_dfam["checks"]["c3"]["ok"] is True, (
            f"{hub_if} recessed C3 failed: {rec_dfam['checks']['c3']}"
        )

    # SLW + center_hole=True + recess_bolts=True breaches open wrench bore -> fail loud
    for fp_cls in (MeshFaceplate, MonsterBeetleFaceplate):
        for prof_name in ("fdm_standard", "petg", "resin_precise", "cnc"):
            with pytest.raises(ValueError, match="open center wrench bore"):
                fp_cls(
                    preset="2.2_mt",
                    hub_interface="slw",
                    center_hole=True,
                    faceplate_thickness=5.0,
                    recess_bolts=True,
                    profile=prof_name,
                )

    # MonsterBeetleFaceplate tip-fillet guards: tiny outer_hole_diameter (<= 2*free.radial)
    # and dense hole_count=12 must build cleanly without raw OCCT fillet crashes.
    for tiny_dia, prof_name in ((0.3, "fdm_standard"), (0.3, "petg"), (0.4, "petg")):
        fp_tiny = MonsterBeetleFaceplate(
            preset="2.2_mt",
            hub_interface="basher_6bolt",
            outer_hole_diameter=tiny_dia,
            profile=prof_name,
        )
        assert fp_tiny.solid.solid_count == 1
    for hub_if in ("basher_6bolt", "slw"):
        fp_12 = MonsterBeetleFaceplate(
            preset="2.2_mt",
            hub_interface=hub_if,
            hole_count=12,
            profile="fdm_standard",
        )
        assert fp_12.solid.solid_count == 1

    # MonsterBeetleFaceplate mismatched hole_count auto-caps via true Euclidean bolt distance;
    # explicit oversized inner_hole_diameter breaching a bolt wall must fail loud.
    for hub_if, other_count in (
        ("basher_6bolt", 5),
        ("basher_6bolt", 8),
        ("basher_5bolt", 4),
        ("basher_5bolt", 6),
    ):
        fp_auto = MonsterBeetleFaceplate(
            preset="2.2_mt",
            hub_interface=hub_if,
            hole_count=other_count,
            profile="fdm_standard",
        )
        assert fp_auto.solid.solid_count == 1
        with pytest.raises(ValueError, match="clips bolt|clips lug"):
            MonsterBeetleFaceplate(
                preset="2.2_mt",
                hub_interface=hub_if,
                hole_count=other_count,
                inner_hole_diameter=6.4,
                profile="fdm_standard",
            )


# ── Pin-free flat Core, clean Mesh outer ring, spoked vs solid & cutouts ─────


def test_pin_free_flat_core_clean_outer_ring_and_spoked_windows(
    default_modular_basher6: ModularRcWheel,
    default_modular_basher5: ModularRcWheel,
    default_mb_6lug: MonsterBeetleFaceplate,
) -> None:
    """Confirm zero alignment-pin bulges on Core, clean Mesh ring, and open spoked windows."""
    prof = get_profile("fdm_standard")
    hub6_if = Basher6BoltInterface()

    fits, min_wall = hub6_if.check_hex_clearance(14.0, profile=prof)
    assert fits is True
    assert min_wall >= 1.9

    wheel = default_modular_basher6
    core = wheel.core.solid
    assert wheel.faceplate is not None
    fp = wheel.faceplate.solid
    hub = wheel.hub.solid

    bb_core = core.bounding_box()
    bb_fp = fp.bounding_box()
    assert abs(bb_core.zlen - 48.0) < 1e-3
    assert abs(bb_core.zmax - 19.0) < 1e-3
    assert abs(bb_core.zmin - (-29.0)) < 1e-3
    assert abs(bb_fp.zmin - 0.0) < 1e-3
    assert abs(bb_fp.zmax - 3.2) < 1e-3

    # 1. Pin-free flat Core front seating ring at Z = +web_thickness (zero bulges above +6.2 mm)
    core_top_ring_void = _ring(23.8, 16.0, 2.5, (0.0, 0.0, 6.2))
    assert _intersect_volume(core, core_top_ring_void) < 1e-3
    core5_top_ring_void = core_top_ring_void
    assert _intersect_volume(default_modular_basher5.core.solid, core5_top_ring_void) < 1e-3

    # Positive control: shifting the ring probe down into the Core web detects solid material
    core_web_ctrl = core_top_ring_void.translate((0.0, 0.0, -3.0))
    assert _intersect_volume(core, core_web_ctrl) > 50.0

    # 2. Clean unbroken MeshFaceplate outer ring (no inward pin bosses at R = 19.0..21.85 mm)
    for ang_deg in (0.0, 60.0, 120.0, 180.0, 240.0, 300.0):
        rad = math.radians(ang_deg)
        boss_absent_probe = _cyl(
            0.6, 2.6, (20.4 * math.cos(rad), 20.4 * math.sin(rad), 0.3)
        )
        assert _intersect_volume(fp, boss_absent_probe) < 1e-3

    # 3. Spoked Core lightening window (6-lug at 0 deg, 5-lug at -18 deg) vs solid Core
    #    Also checks Z in [-4.2, 0] to confirm rear gusset does NOT project into windows.
    win_probe_6 = _cyl(1.0, 9.0, (16.5, 0.0, -3.5))
    spoke_ctrl_6 = _cyl(
        1.2,
        5.0,
        (17.0 * math.cos(math.radians(30.0)), 17.0 * math.sin(math.radians(30.0)), 0.5),
    )
    assert _intersect_volume(core, win_probe_6) < 1e-3
    assert _intersect_volume(core, spoke_ctrl_6) > 5.0

    solid_core = WheelCore(preset="2.2_mt", web_style="solid", profile="fdm_standard")
    assert _intersect_volume(solid_core.solid, win_probe_6) > 5.0

    core5 = default_modular_basher5.core.solid
    win_probe_5 = _cyl(
        1.0,
        9.0,
        (16.5 * math.cos(math.radians(-18.0)), 16.5 * math.sin(math.radians(-18.0)), -3.5),
    )
    spoke_ctrl_5 = _cyl(
        1.2,
        5.0,
        (17.0 * math.cos(math.radians(18.0)), 17.0 * math.sin(math.radians(18.0)), 0.5),
    )
    assert _intersect_volume(core5, win_probe_5) < 1e-3
    assert _intersect_volume(core5, spoke_ctrl_5) > 5.0

    # 4. Rear 45-deg gusset solidly backs the continuous outer perimeter ring
    gusset_probe = _cyl(0.5, 1.0, (22.5, 0.0, -1.5))
    assert _intersect_volume(core, gusset_probe) > 0.5

    # 5. Hub M4 direct nut boss at Z = +3.90 mm
    assert abs(wheel.hub.nut_seat_z - 3.90) < 1e-3
    hub_boss_solid = _ring(5.6, 3.2, 0.85, (0.0, 0.0, 3.0))
    assert _intersect_volume(hub, hub_boss_solid) > 5.0

    # 6. MonsterBeetleFaceplate outer half-circle (30 deg) & inner round hole (0 deg)
    mb = default_mb_6lug.solid
    half_void = _cyl(
        1.0,
        2.4,
        (22.0 * math.cos(math.radians(30.0)), 22.0 * math.sin(math.radians(30.0)), 0.4),
    )
    inner_void = _cyl(1.8, 2.4, (15.803, 0.0, 0.4))
    land_ctrl = _cyl(
        1.0,
        2.4,
        (15.9 * math.cos(math.radians(30.0)), 15.9 * math.sin(math.radians(30.0)), 0.4),
    )
    assert _intersect_volume(mb, half_void) < 1e-3
    assert _intersect_volume(mb, inner_void) < 1e-3
    assert _intersect_volume(mb, land_ctrl) > 5.0


# ── Offset sweep & direct hub_height guardrails ──────────────────────────────


def test_wheel_offset_sweep_and_guardrails(default_core_basher6: WheelCore) -> None:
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
        assert hub.solid.solid_count == 1
        zmin = hub.solid.bounding_box().zmin
        assert abs(zmin - (-5.0 - off)) < 1e-3
        hex_roof_z = zmin + hub.hex_depth + 0.20
        assert abs((hub.nut_seat_z - hex_roof_z) - 3.20) < 1e-3
        if off == 8.0:
            hub_off8 = hub

    assert hub_off8 is not None
    well_void_probe = _ring(5.8, 3.2, 6.5, (0.0, 0.0, -3.9))
    floor_solid_probe = _ring(5.8, 3.2, 2.8, (0.0, 0.0, -7.1))
    assert _intersect_volume(hub_off8.solid, well_void_probe) < 1e-3
    assert _intersect_volume(hub_off8.solid, floor_solid_probe) > 5.0

    hub_deadband = WheelHub(
        hex_across_flats=14.0,
        wheel_offset=1.1,
        hub_interface="basher_6bolt",
        preset="2.2_mt",
        profile="fdm_standard",
    )
    assert hub_deadband.solid.solid_count == 1
    assert abs(hub_deadband.nut_seat_z - 2.80) < 1e-6
    assert _intersect_volume(default_core_basher6.solid, hub_deadband.solid) < 1e-3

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
    default_core_basher6: WheelCore,
    default_modular_slw: ModularRcWheel,
) -> None:
    for h in (5.0, 8.89, 12.0, 18.0, 25.0):
        hub = WheelHub(
            hex_across_flats=14.0,
            hub_height=h,
            hub_interface="basher_6bolt",
            preset="2.2_mt",
            profile="fdm_standard",
        )
        assert hub.solid.solid_count == 1
        assert abs(hub.hub_height - h) < 1e-6
        assert abs(hub.wheel_offset - (h - 5.0)) < 1e-6
        assert abs(hub.solid.bounding_box().zmin - (-h)) < 1e-3
        assert _intersect_volume(default_core_basher6.solid, hub.solid) < 1e-3

    wheel = ModularRcWheel(preset="2.2_mt", hub_height=12.0, profile="fdm_standard")
    assert abs(wheel.hub.hub_height - 12.0) < 1e-6
    assert abs(wheel.hub.solid.bounding_box().zmin - (-12.0)) < 1e-3
    assert _intersect_volume(wheel.core.solid, wheel.hub.solid) < 1e-3

    parts = assemble_modular(preset="2.2_mt", hub_height=12.0, profile="fdm_standard")
    assert len(parts) == 3
    assert [name for _, name, _ in parts] == ["WheelHub", "WheelCore", "WheelFaceplate"]
    assert abs(parts[0][0].bounding_box().zmin - (-12.0)) < 1e-3

    hub_slw14 = WheelHub(
        hex_across_flats=14.0,
        hub_height=15.0,
        hub_interface="slw",
        preset="2.2_mt",
        profile="fdm_standard",
    )
    assert hub_slw14.fits_coplanar is False
    assert hub_slw14.solid.solid_count == 1
    assert _intersect_volume(default_modular_slw.core.solid, hub_slw14.solid) < 1e-3

    with pytest.raises(ValueError, match="not both"):
        WheelHub(wheel_offset=4.0, hub_height=12.0, preset="2.2_mt", profile="fdm_standard")


# ── Generalization presets across 6-lug, 5-lug & SLW ─────────────────────────


@pytest.mark.parametrize("preset_name", sorted(WHEEL_PRESETS.keys()))
@pytest.mark.parametrize("hub_if", ["basher_6bolt", "basher_5bolt"])
def test_all_wheel_presets_build_cleanly(
    preset_name: str,
    hub_if: str,
    default_modular_basher6: ModularRcWheel,
    default_modular_basher5: ModularRcWheel,
) -> None:
    if preset_name == "2.2_mt" and hub_if == "basher_6bolt":
        wheel = default_modular_basher6
    elif preset_name == "2.2_mt" and hub_if == "basher_5bolt":
        wheel = default_modular_basher5
    else:
        wheel = _cached_modular_wheel(
            preset=preset_name,
            hub_interface=hub_if,
            faceplate="mesh",
            hex_across_flats=14.0,
            profile="fdm_standard",
        )
    spec = WHEEL_PRESETS[preset_name]
    bb = wheel.core.solid.bounding_box()
    expected_max_od = (
        max(spec.outer_bead_diameter, spec.resolved_inner_bead_diameter())
        + 2.0 * spec.flange_height
    )
    assert abs(bb.zlen - spec.width) < 1e-2
    assert abs(bb.xlen - expected_max_od) < 0.05
    assert wheel.faceplate is not None
    fp_world = wheel.faceplate.solid.translate((0.0, 0.0, spec.web_thickness))
    assert _intersect_volume(wheel.core.solid, wheel.hub.solid) < 1e-3
    assert _intersect_volume(wheel.core.solid, fp_world) < 1e-3


def test_19_crawler_monster_beetle_petg_slw_and_5lug() -> None:
    """Regression guard: 1.9_crawler + MonsterBeetleFaceplate builds cleanly on petg."""
    for hub_if, hex_af in (("slw", 12.0), ("basher_5bolt", 14.0), ("basher_6bolt", 14.0)):
        w = _cached_modular_wheel(
            preset="1.9_crawler",
            hub_interface=hub_if,
            faceplate="monster_beetle",
            center_hole=False,
            hex_across_flats=hex_af,
            profile="petg",
        )
        assert w.faceplate is not None
        assert w.faceplate.solid.solid_count == 1
        fp_world = w.faceplate.solid.translate((0.0, 0.0, w.core.spec.web_thickness))
        assert _intersect_volume(w.core.solid, fp_world) < 1e-3
        assert _intersect_volume(w.core.solid, w.hub.solid) < 1e-3


# ── SLW + 14 mm hex clash protection ─────────────────────────────────────────


def test_slw_14mm_hex_clash_protection_and_stepped_hub(
    default_modular_slw: ModularRcWheel,
) -> None:
    slw = SlwInterface()
    fits, _ = slw.check_hex_clearance(14.0, profile="fdm_standard")
    assert fits is False

    for bad_offset in (0.0, 1.0):
        with pytest.raises(ValueError, match="does not fit coplanar"):
            WheelHub(
                hex_across_flats=14.0,
                wheel_offset=bad_offset,
                hub_interface="slw",
                preset="2.2_mt",
                profile="fdm_standard",
            )

    hub = WheelHub(
        hex_across_flats=14.0,
        wheel_offset=10.0,
        hub_interface="slw",
        preset="2.2_mt",
        profile="fdm_standard",
    )
    assert hub.fits_coplanar is False
    assert hub.solid.solid_count == 1
    assert _intersect_volume(default_modular_slw.core.solid, hub.solid) < 1e-3


# ── Polymorphic faceplate injection, exploded view, assemble_modular & demo ──


def test_polymorphic_faceplate_exploded_and_helpers(
    default_mb_6lug: MonsterBeetleFaceplate,
) -> None:
    solid_dish = MonsterBeetleFaceplate(
        preset="2.2_mt", hub_interface="basher_6bolt", hole_count=0, profile="fdm_standard"
    )
    closed_mesh = MeshFaceplate(
        preset="2.2_mt", hub_interface="basher_6bolt", center_hole=False, profile="fdm_standard"
    )
    assert solid_dish.solid.solid_count == 1
    assert solid_dish.solid.volume > default_mb_6lug.solid.volume

    wheel = ModularRcWheel(
        preset="2.2_mt",
        hub_interface="basher_6bolt",
        faceplate=closed_mesh,
        exploded=24.0,
        profile="fdm_standard",
    )
    assert wheel.faceplate is closed_mesh
    assert wheel.solid.solid_count == 3

    with pytest.raises(ValueError, match="conflicting with center_hole"):
        ModularRcWheel(
            preset="2.2_mt",
            hub_interface="basher_6bolt",
            faceplate=closed_mesh,
            center_hole=True,
            profile="fdm_standard",
        )

    other_fp = MeshFaceplate(preset="2.8_mt", profile="fdm_standard")
    with pytest.raises(ValueError, match="different WheelSpec"):
        ModularRcWheel(preset="2.2_mt", faceplate=other_fp, profile="fdm_standard")

    fp_5lug = MeshFaceplate(preset="2.2_mt", hub_interface="basher_5bolt", profile="fdm_standard")
    with pytest.raises(ValueError, match="uses hub_interface"):
        ModularRcWheel(
            preset="2.2_mt", hub_interface="basher_6bolt", faceplate=fp_5lug, profile="fdm_standard"
        )

    recessed = _cached_mesh_faceplate(
        preset="2.2_mt",
        hub_interface="basher_6bolt",
        faceplate_thickness=5.0,
        recess_bolts=True,
        profile="fdm_standard",
    )
    assert recessed.solid.solid_count == 1

    with pytest.raises(ValueError, match="clamping flange"):
        MeshFaceplate(
            preset="2.2_mt",
            faceplate_thickness=3.2,
            recess_bolts=True,
            profile="fdm_standard",
        )

    parts = assemble_modular(preset="2.2_mt", exploded=15.0, profile="fdm_standard")
    assert len(parts) == 3
    assert [name for _, name, _ in parts] == ["WheelHub", "WheelCore", "WheelFaceplate"]

    bare_parts = assemble_modular(preset="2.2_mt", faceplate=None, profile="fdm_standard")
    assert len(bare_parts) == 2
    assert [name for _, name, _ in bare_parts] == ["WheelHub", "WheelCore"]

    assert len(WheelHub.demo(profile="fdm_standard")) == 3
    assert len(MeshFaceplate.demo(profile="fdm_standard")) == 3


# ── Optional barrel vent holes on WheelCore ──────────────────────────────────


def test_optional_core_vent_holes(
    default_core_basher6: WheelCore,
    default_mesh_6lug: MeshFaceplate,
) -> None:
    vent_probe = _radial_cyl_x(0.9, 2.4, (24.5, 0.0, -5.0))
    wall_ctrl = vent_probe.rotate("Z", 90.0)

    assert default_core_basher6.vented is False
    assert _intersect_volume(default_core_basher6.solid, vent_probe) > 5.0
    assert _intersect_volume(default_core_basher6.solid, wall_ctrl) > 5.0

    core_vented = WheelCore(preset="2.2_mt", vented=True, profile="fdm_standard")
    assert core_vented.vented is True
    assert _intersect_volume(core_vented.solid, vent_probe) < 1e-3
    assert _intersect_volume(core_vented.solid, wall_ctrl) > 5.0
    assert default_core_basher6.solid.volume > core_vented.solid.volume + 20.0

    wheel_vented = ModularRcWheel(
        preset="2.2_mt",
        faceplate=default_mesh_6lug,
        vented=True,
        profile="fdm_standard",
    )
    assert wheel_vented.faceplate is default_mesh_6lug
    assert wheel_vented.core.vented is True

    parts_vented = assemble_modular(preset="2.2_mt", vented=True, profile="fdm_standard")
    assert _intersect_volume(parts_vented[1][0], vent_probe) < 1e-3

    with pytest.raises(ValueError, match="defaults to vented=False"):
        WheelCore(preset="2.2_mt", vent_holes=2, profile="fdm_standard")
    with pytest.raises(ValueError, match="defaults to vented=False"):
        ModularRcWheel(preset="2.2_mt", vented=False, vent_holes=2, profile="fdm_standard")
