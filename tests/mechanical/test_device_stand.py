# SPDX-License-Identifier: Apache-2.0

"""Comprehensive tests for ``vibe_cading.mechanical.mounts.DeviceStand``."""

from __future__ import annotations

import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests._geom_probe import SolidProbe, is_valid_solid
from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Assembly, Solid
from vibe_cading.mechanical.mounts import DeviceStand
from vibe_cading.protocols import AssemblyProtocol, PartProtocol
from vibe_cading.tools.dfam_check import run_dfam_check
from vibe_cading.tools.structural_check import run_structural_check

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_seated_foldable_device(
    stand: DeviceStand,
    *,
    height_mm: float,
    width_mm: float | None = None,
    shift_into_backrest_mm: float = 0.0,
) -> Solid:
    """Build a rigid phone/tablet box seated flush in the deployed foldable stand."""
    bd = require_build123d("test_device_stand")
    w = width_mm if width_mm is not None else min(stand.stand_width - 4.0, 70.0)
    t = stand.device_thickness_mm
    y_seat = stand.fold_y_cradle_seat
    t_front = stand.fold_front_thickness
    align = (bd.Align.CENTER, bd.Align.MIN, bd.Align.MIN)
    dev_flat = Solid.from_native(
        bd.Pos(0.0, y_seat - height_mm, t_front - shift_into_backrest_mm)
        * bd.Box(w, height_mm, t, align=align)
    )
    # Apply the exact upright transformation used by DeviceStand._pose_foldable.
    front_flat, kick_flat = stand._build_foldable_flat_pieces()
    r_k = 3.5
    kick_rot = kick_flat.rotate("X", -stand.fold_open_angle_deg, origin=(0.0, 0.0, r_k))
    front_up = front_flat.rotate("X", -stand.tilt_angle_deg)
    kick_up = kick_rot.rotate("X", -stand.tilt_angle_deg)
    zmin = min(front_up.bounding_box().zmin, kick_up.bounding_box().zmin)
    return dev_flat.rotate("X", -stand.tilt_angle_deg).translate((0.0, 0.0, -zmin))


def test_lazy_import_and_instantiation_zero_kernels() -> None:
    """Importing DeviceStand and instantiating both modes loads zero CAD kernels."""
    probe = (
        "import sys; "
        "from vibe_cading.mechanical.mounts import DeviceStand; "
        "d1 = DeviceStand(); "
        "d2 = DeviceStand(foldable=True); "
        "assert d1.tilt_angle_deg == 65.0 and d2.foldable is True; "
        "leaked = sorted(m for m in sys.modules "
        "if any(m == r or m.startswith(r + '.') for r in ('cadquery', 'build123d', 'OCP'))); "
        "assert not leaked, f'leaked kernels: {leaked}'"
    )
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{_REPO_ROOT}{os.pathsep}{existing_pp}" if existing_pp else str(_REPO_ROOT)
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=str(_REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_default_monolithic_and_foldable_protocols() -> None:
    """DeviceStand satisfies PartProtocol & AssemblyProtocol in both monolithic and foldable modes."""
    mono = DeviceStand(profile="fdm_standard")
    assert isinstance(mono, PartProtocol)
    assert isinstance(mono, AssemblyProtocol)
    assert mono.solid.solid_count == 1
    assert is_valid_solid(mono.solid)

    mono_asm = mono.to_assembly()
    assert isinstance(mono_asm, Assembly)
    mono_pieces = mono.assembly_pieces()
    assert [name for _, name, _ in mono_pieces] == ["DeviceStand"]
    assert mono.rear_kickstand_solid is None

    bb = mono.solid.bounding_box()
    assert abs(bb.xmin - (-37.5)) < 1e-3
    assert abs(bb.xmax - 37.5) < 1e-3
    assert abs(bb.zmin - 0.0) < 1e-3
    assert abs(bb.ymin - mono.mono_y_rear_foot) < 1e-3
    assert abs(bb.ymax - mono.mono_y_front_foot) < 1e-3

    fold = DeviceStand(foldable=True, profile="fdm_standard")
    assert isinstance(fold, PartProtocol)
    assert isinstance(fold, AssemblyProtocol)
    assert fold.solid.solid_count == 2
    fold_pieces = fold.assembly_pieces()
    assert [name for _, name, _ in fold_pieces] == ["Front Frame", "Rear Kickstand"]
    assert fold_pieces[0][2] != fold_pieces[1][2]
    assert fold.front_frame_solid.solid_count == 1
    assert fold.rear_kickstand_solid is not None
    assert fold.rear_kickstand_solid.solid_count == 1
    assert is_valid_solid(fold.front_frame_solid)
    assert is_valid_solid(fold.rear_kickstand_solid)


@pytest.mark.parametrize("tilt_angle_deg", [40.0, 55.0, 65.0, 80.0])
@pytest.mark.parametrize("cable_slot", [True, False])
@pytest.mark.parametrize("foldable", [False, True])
def test_variant_sweep_valid_topology_and_grounded_z(
    tilt_angle_deg: float,
    cable_slot: bool,
    foldable: bool,
) -> None:
    """Every (tilt_angle_deg, cable_slot, foldable) variant builds grounded, valid geometry."""
    d = DeviceStand(
        tilt_angle_deg=tilt_angle_deg,
        cable_slot=cable_slot,
        foldable=foldable,
        profile="fdm_standard",
    )
    pieces = d.assembly_pieces()
    expected_pieces = 2 if foldable else 1
    assert len(pieces) == expected_pieces
    for solid, name, _ in pieces:
        assert solid.solid_count == 1, name
        assert is_valid_solid(solid), name
        bb = solid.bounding_box()
        assert abs(bb.zmin - 0.0) < 1e-3, f"{name} not grounded at Z=0: {bb.zmin}"
    if not foldable:
        bb = d.solid.bounding_box()
        assert abs(bb.ymin - d.mono_y_rear_foot) < 1e-3
        assert abs(bb.ymax - d.mono_y_front_foot) < 1e-3


def test_cable_slot_positive_control_monolithic_and_foldable() -> None:
    """Positive-control B-Rep probes confirm cable_slot opens cradle + rear tunnel vs solid control."""
    # Monolithic: slot open at X=0 in cradle floor & rear tunnel, solid off-center and when cable_slot=False.
    m_slot = DeviceStand(cable_slot=True, foldable=False, profile="fdm_standard")
    m_solid = DeviceStand(cable_slot=False, foldable=False, profile="fdm_standard")
    assert m_slot.solid.volume < m_solid.solid.volume

    pm_slot = SolidProbe(m_slot.solid)
    pm_solid = SolidProbe(m_solid.solid)
    # Center front cradle/pedestal (X=0, Y=6, Z=14): open when cable_slot=True, solid when False.
    assert not pm_slot.contains((0.0, 6.0, 14.0))
    assert pm_solid.contains((0.0, 6.0, 14.0))
    # Rear cable tunnel (X=0, Z=5) clear straight through Y when cable_slot=True, blocked when False.
    ivs_slot = pm_slot.ray_intervals((0.0, -70.0, 5.0), (0.0, 1.0, 0.0), 0.0, 100.0)
    ivs_solid = pm_solid.ray_intervals((0.0, -70.0, 5.0), (0.0, 1.0, 0.0), 0.0, 100.0)
    assert ivs_slot == [], f"Rear cable tunnel blocked: {ivs_slot}"
    assert len(ivs_solid) >= 1
    # Positive control: off-center front cradle pedestal at X = ±24 mm is solid in both!
    assert pm_slot.contains((24.0, 6.0, 14.0))
    assert pm_slot.contains((-24.0, 6.0, 14.0))

    # Foldable: slot open at X=0 through cradle & foot in flat frame, solid when cable_slot=False.
    f_slot = DeviceStand(cable_slot=True, foldable=True, profile="fdm_standard")
    f_solid = DeviceStand(cable_slot=False, foldable=True, profile="fdm_standard")
    ff_slot, _ = f_slot._build_foldable_flat_pieces()
    ff_solid, _ = f_solid._build_foldable_flat_pieces()
    assert ff_slot.volume < ff_solid.volume

    pf_slot = SolidProbe(ff_slot)
    pf_solid = SolidProbe(ff_solid)
    y_foot_probe = f_slot.fold_frame_length - 10.0
    assert not pf_slot.contains((0.0, y_foot_probe, 4.0))
    assert pf_solid.contains((0.0, y_foot_probe, 4.0))
    # Off-center front frame leg remains solid when cable_slot=True.
    x_leg = f_slot.fold_front_width / 2.0 - 4.0
    assert pf_slot.contains((x_leg, y_foot_probe, 4.0))
    assert pf_slot.contains((-x_leg, y_foot_probe, 4.0))


@pytest.mark.parametrize(
    ("tilt_angle_deg", "device_thickness_mm", "stand_width"),
    [
        (40.0, 4.0, 40.0),
        (40.0, 4.0, 75.0),
        (45.0, 5.0, 75.0),
    ],
)
def test_monolithic_cable_slot_clean_through_front_lip_at_shallow_tilts(
    tilt_angle_deg: float,
    device_thickness_mm: float,
    stand_width: float,
) -> None:
    """Shallow-tilt thin-device stands cut the front lip completely through the cable slot (0 slivers)."""
    bd = require_build123d("test_device_stand")
    d = DeviceStand(
        tilt_angle_deg=tilt_angle_deg,
        device_thickness_mm=device_thickness_mm,
        stand_width=stand_width,
        cable_slot=True,
        foldable=False,
        profile="fdm_standard",
    )
    hw = d.cable_slot_width / 2.0
    # Probe box spanning the front-lip region in front of the cradle seat across the slot width.
    lip_probe = (
        Solid.from_native(
            bd.Pos(0.0, d.cradle_depth_mm, -1.0)
            * bd.Box(2.0 * hw - 0.02, 40.0, 60.0, align=(bd.Align.CENTER, bd.Align.MIN, bd.Align.MIN))
        )
        .rotate("X", 90.0 - tilt_angle_deg)
        .translate((0.0, 0.0, d.cradle_elevation_z))
    )
    assert d.solid.intersect(lip_probe).volume < 1e-4

    rep = run_dfam_check(d.solid, checks=("topology", "c1", "c2", "c3"), spacing=2.5)
    assert rep["ok"], (tilt_angle_deg, device_thickness_mm, rep)


def test_cradle_depth_honors_device_thickness_and_profile_clearance() -> None:
    """Cradle pocket scales with device_thickness_mm + 2 * profile.free.radial and clears nominal device."""
    d_cnc = DeviceStand(device_thickness_mm=12.0, profile="cnc")
    d_fdm = DeviceStand(device_thickness_mm=12.0, profile="fdm_standard")
    d_petg = DeviceStand(device_thickness_mm=12.0, profile="petg")
    d_thick = DeviceStand(device_thickness_mm=20.0, profile="fdm_standard")

    assert d_cnc.cradle_depth_mm < d_fdm.cradle_depth_mm < d_petg.cradle_depth_mm
    assert d_thick.cradle_depth_mm > d_fdm.cradle_depth_mm + 7.9

    # Positive-control pocket clearance probe: verify pocket midpoint is open void
    # while backrest behind it and front retaining lip ahead of it are solid.
    theta = math.radians(d_fdm.tilt_angle_deg)
    wy, wz = math.sin(theta), math.cos(theta)
    uy, uz = -math.cos(theta), math.sin(theta)
    # Place test point centered inside the cradle pocket (off-center of cable_slot at X=22).
    p_mid_y = 0.5 * d_fdm.cradle_depth_mm * wy + 4.0 * uy
    p_mid_z = d_fdm.cradle_elevation_z + 0.5 * d_fdm.cradle_depth_mm * wz + 4.0 * uz
    probe = SolidProbe(d_fdm.solid)
    assert not probe.contains((22.0, p_mid_y, p_mid_z)), "Device cradle pocket blocked"
    # Positive control: just behind backrest and inside front lip are solid!
    p_back_y = -2.0 * wy + 20.0 * uy
    p_back_z = d_fdm.cradle_elevation_z - 2.0 * wz + 20.0 * uz
    assert probe.contains((22.0, p_back_y, p_back_z))
    p_lip_y = (d_fdm.cradle_depth_mm + 2.0) * wy + 4.0 * uy
    p_lip_z = d_fdm.cradle_elevation_z + (d_fdm.cradle_depth_mm + 2.0) * wz + 4.0 * uz
    assert probe.contains((22.0, p_lip_y, p_lip_z))


@pytest.mark.parametrize("tilt_angle_deg", [40.0, 65.0, 80.0])
@pytest.mark.parametrize("profile_name", ["fdm_standard", "petg", "tpu_95a", "cnc"])
def test_foldable_kinematics_zero_overlap_and_tight_stop_engagement(
    tilt_angle_deg: float,
    profile_name: str,
) -> None:
    """Foldable stand has < 1e-4 mm^3 overlap at flat, mid, and deployed poses,
    coplanar Z=0 bed in folded pose, grounded Z=0 feet in deployed pose, and
    tight mechanical stop engagement within +1.5° over-travel.
    """
    d = DeviceStand(
        tilt_angle_deg=tilt_angle_deg,
        foldable=True,
        profile=profile_name,
    )
    f_flat, k_flat = d._build_foldable_flat_pieces()
    f_mid, k_mid = d._pose_foldable(open_angle_deg=0.5 * d.fold_open_angle_deg, upright=False)
    f_dep, k_dep = d._get_foldable_deployed()
    f_over, k_over = d._pose_foldable(open_angle_deg=d.fold_open_angle_deg + 1.5, upright=False)

    # Zero overlap across flat/folded, mid-swing, and deployed poses.
    assert f_flat.intersect(k_flat).volume < 1e-4
    assert f_mid.intersect(k_mid).volume < 1e-4
    assert f_dep.intersect(k_dep).volume < 1e-4

    # Kinematic positive control: rotating +1.5° past tilt_angle_deg engages the mechanical stop ledge.
    assert f_over.intersect(k_over).volume > 0.25

    # Folded pose lies coplanar on Z = 0.
    assert abs(f_flat.bounding_box().zmin - 0.0) < 1e-4
    assert abs(k_flat.bounding_box().zmin - 0.0) < 1e-4
    folded_asm = d.folded_assembly()
    assert [p.name for p in folded_asm.parts] == ["Front Frame", "Rear Kickstand"]
    assert d.folded_solid().solid_count == 2

    # Deployed pose grounds BOTH pieces on Z = 0.
    assert abs(f_dep.bounding_box().zmin - 0.0) < 1e-3
    assert abs(k_dep.bounding_box().zmin - 0.0) < 1e-3


def _floor_contact_y_bounds(solid: Solid, z_tol: float = 0.15) -> tuple[float, float]:
    """Return ``(y_min, y_max)`` of actual ``Z <= z_tol`` floor-contact vertices on *solid*."""
    from OCP.BRep import BRep_Tool
    from OCP.TopAbs import TopAbs_VERTEX
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    ys: list[float] = []
    exp = TopExp_Explorer(solid.to_ocp(), TopAbs_VERTEX)
    while exp.More():
        pt = BRep_Tool.Pnt_s(TopoDS.Vertex_s(exp.Current()))
        if pt.Z() <= z_tol:
            ys.append(pt.Y())
        exp.Next()
    assert ys, "Solid has no vertices contacting Z = 0 floor"
    return min(ys), max(ys)


@pytest.mark.parametrize("tilt_angle_deg", [40.0, 65.0, 80.0])
@pytest.mark.parametrize("device_thickness_mm", [12.0, 20.0, 35.0])
@pytest.mark.parametrize("profile_name", ["fdm_standard", "tpu_95a", "cnc"])
def test_foldable_tall_device_clearance_and_real_wheelbase_stability(
    tilt_angle_deg: float,
    device_thickness_mm: float,
    profile_name: str,
) -> None:
    """Portrait phones (150 mm) and tablets (240 mm) across 12..35 mm thickness clear BOTH
    deployed pieces cleanly and stay statically balanced inside the TRUE Z=0 floor contact
    wheelbase (not overhanging cradle lip bbox) across 40°..80°.
    """
    d = DeviceStand(
        tilt_angle_deg=tilt_angle_deg,
        device_thickness_mm=device_thickness_mm,
        foldable=True,
        profile=profile_name,
    )
    f_dep, k_dep = d._get_foldable_deployed()

    dev_phone = _make_seated_foldable_device(d, height_mm=150.0)
    dev_tablet = _make_seated_foldable_device(d, height_mm=240.0)
    # Positive control: shifting the phone 1 mm into the backrest MUST intersect Front Frame.
    dev_ctrl = _make_seated_foldable_device(
        d, height_mm=150.0, shift_into_backrest_mm=1.0
    )

    assert dev_phone.intersect(f_dep).volume < 1e-4
    assert dev_phone.intersect(k_dep).volume < 1e-4
    assert dev_tablet.intersect(f_dep).volume < 1e-4
    assert dev_tablet.intersect(k_dep).volume < 1e-4
    assert dev_ctrl.intersect(f_dep).volume > 100.0

    # Static tip-resistance check against TRUE Z=0 floor contact vertices.
    y_rear_contact, _ = _floor_contact_y_bounds(k_dep)
    _, y_front_contact = _floor_contact_y_bounds(f_dep)
    for label, dev in (("phone_150", dev_phone), ("tablet_240", dev_tablet)):
        bb_dev = dev.bounding_box()
        cog_y = 0.5 * (bb_dev.ymin + bb_dev.ymax)
        assert cog_y > y_rear_contact + 4.0, (
            label, tilt_angle_deg, device_thickness_mm, cog_y, y_rear_contact
        )
        assert cog_y < y_front_contact - 4.0, (
            label, tilt_angle_deg, device_thickness_mm, cog_y, y_front_contact
        )


@pytest.mark.parametrize("tilt_angle_deg", [42.7, 42.85, 43.0, 43.2, 43.4, 43.5])
@pytest.mark.parametrize("stand_width", [60.0, 75.0, 120.0, 150.0])
def test_monolithic_43deg_knee_fillet_band_builds_cleanly(
    tilt_angle_deg: float,
    stand_width: float,
) -> None:
    """Monolithic stand builds cleanly across the 42.7°..43.5° A-frame knee transition band."""
    d = DeviceStand(
        tilt_angle_deg=tilt_angle_deg,
        stand_width=stand_width,
        foldable=False,
        profile="fdm_standard",
    )
    assert d.solid.solid_count == 1
    assert is_valid_solid(d.solid)


@pytest.mark.parametrize("tilt_angle_deg", [40.0, 65.0, 80.0])
def test_monolithic_dfam_and_structural_pass(tilt_angle_deg: float) -> None:
    """Monolithic DeviceStand passes full DfAM (C1/C2/C3, 0 overhang) and SC1 across 40°..80°."""
    s = DeviceStand(
        tilt_angle_deg=tilt_angle_deg,
        cable_slot=True,
        foldable=False,
        profile="fdm_standard",
    ).solid
    dfam = run_dfam_check(s, checks=("topology", "c1", "c2", "c3"), spacing=2.0)
    assert dfam["ok"], (tilt_angle_deg, dfam)
    assert dfam["checks"]["c1"]["ok"]
    assert dfam["checks"]["c2"]["ok"]
    assert dfam["checks"]["c3"]["ok"]

    sc = run_structural_check(s, checks=("sc1",), axis="X", step=4.0)
    assert sc["checks"]["sc1"]["ok"], (tilt_angle_deg, sc["checks"]["sc1"])


def test_foldable_flat_dfam_zero_planar_overhangs_bridges_and_wall_pass() -> None:
    """Both foldable flat pieces have zero planar C1 overhangs, zero ceilings, and pass C2 & C3.

    Curved cylindrical/conical C1 overhangs on the flat pieces are strictly inherited
    from the horizontal ``PrintInPlaceHinge`` barrel and self-capturing pin cones.
    """
    d = DeviceStand(foldable=True, profile="fdm_standard")
    for solid, name, _ in d.folded_assembly().assembly_pieces():
        rep = run_dfam_check(solid, checks=("topology", "c1", "c2", "c3"), spacing=2.0)
        assert rep["checks"]["topology"]["ok"], name
        planar_c1 = [r for r in rep["checks"]["c1"]["regions"] if r.get("type") == "PLANE"]
        assert planar_c1 == [], (name, planar_c1)
        assert rep["checks"]["c1"]["horizontal_ceiling_area_mm2"] == 0.0, name
        assert rep["checks"]["c2"]["ok"], (name, rep["checks"]["c2"])
        assert rep["checks"]["c3"]["ok"], (name, rep["checks"]["c3"])


def test_demo_returns_valid_pieces() -> None:
    """DeviceStand.demo() returns valid colored AssemblyPiece lists."""
    pieces = DeviceStand.demo()
    assert len(pieces) == 3  # 1 monolithic + 2 foldable pieces
    for solid, name, color in pieces:
        assert isinstance(solid, Solid)
        assert solid.solid_count == 1
        assert name and color

    single = DeviceStand.demo(foldable=False, profile="fdm_standard")
    assert len(single) == 1
    assert single[0][1] == "DeviceStand"


@pytest.mark.parametrize(
    "bad_kwargs",
    [
        {"tilt_angle_deg": 35.0},
        {"tilt_angle_deg": 85.0},
        {"tilt_angle_deg": True},
        {"tilt_angle_deg": float("nan")},
        {"device_thickness_mm": 0.0},
        {"device_thickness_mm": 3.0},
        {"device_thickness_mm": 40.0},
        {"stand_width": 0.0},
        {"stand_width": 30.0},
        {"stand_width": 350.0},
        {"stand_width": 42.0, "foldable": True},
        {"cable_slot": 1},
        {"foldable": "yes"},
    ],
)
def test_validation_rejects_invalid_inputs(bad_kwargs: dict) -> None:
    """Out-of-range and wrong-type parameters fail fast with ValueError."""
    with pytest.raises(ValueError):
        DeviceStand(profile="fdm_standard", **bad_kwargs)


def test_foldable_narrow_width_error_reports_hinge_budget() -> None:
    """Narrow foldable stand_width reports the actual hinge budget rather than a stale threshold."""
    with pytest.raises(ValueError, match="hinge width"):
        DeviceStand(stand_width=42.0, foldable=True, profile="fdm_standard")
