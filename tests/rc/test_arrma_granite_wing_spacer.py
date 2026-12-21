# SPDX-License-Identifier: Apache-2.0

"""Tests for ``ArrmaGraniteWingSpacer``."""

from __future__ import annotations

import math

import pytest
from OCP.Bnd import Bnd_Box
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BRepTools import BRepTools
from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED, TopAbs_WIRE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS, TopoDS_Face, TopoDS_Shape

from vibe_cading.geometry import Solid
from vibe_cading.mechanical.screws.metric import METRIC_SIZES
from vibe_cading.print_settings import get_profile
from vibe_cading.rc.arrma_granite_wing_spacer import ArrmaGraniteWingSpacer


def _exact_bbox(shape: TopoDS_Shape) -> tuple[float, float, float, float, float, float]:
    bb = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, bb, False)
    assert not bb.IsVoid()
    return bb.Get()


def _faces(solid: Solid) -> list[TopoDS_Face]:
    out: list[TopoDS_Face] = []
    exp = TopExp_Explorer(solid.to_ocp(), TopAbs_FACE)
    while exp.More():
        out.append(TopoDS.Face_s(exp.Current()))
        exp.Next()
    return out


def _face_center(face: TopoDS_Face) -> tuple[float, float, float]:
    props = GProp_GProps()
    BRepGProp.SurfaceProperties_s(face, props)
    p = props.CentreOfMass()
    return (p.X(), p.Y(), p.Z())


def _plane_normal(face: TopoDS_Face) -> tuple[float, float, float] | None:
    surf = BRepAdaptor_Surface(face)
    if surf.GetType() != GeomAbs_Plane:
        return None
    d = surf.Plane().Axis().Direction()
    sign = -1.0 if face.Orientation() == TopAbs_REVERSED else 1.0
    return (sign * d.X(), sign * d.Y(), sign * d.Z())


def _inner_wire_count(face: TopoDS_Face) -> int:
    outer = BRepTools.OuterWire_s(face)
    count = 0
    seen = []
    exp = TopExp_Explorer(face, TopAbs_WIRE)
    while exp.More():
        w = TopoDS.Wire_s(exp.Current())
        if not w.IsSame(outer) and not any(w.IsSame(s) for s in seen):
            seen.append(w)
            count += 1
        exp.Next()
    return count


def _is_valid(solid: Solid) -> bool:
    return bool(BRepCheck_Analyzer(solid.to_ocp()).IsValid())


def _downward_horizontal_faces(solid: Solid, min_z: float = 1e-6) -> list[TopoDS_Face]:
    result: list[TopoDS_Face] = []
    for f in _faces(solid):
        n = _plane_normal(f)
        if n is not None and n[2] < -0.999 and _face_center(f)[2] > min_z:
            result.append(f)
    return result


def _cylinder_radii_near_holes(
    spacer: ArrmaGraniteWingSpacer, z_lo: float, z_hi: float
) -> list[float]:
    radii = []
    for f in _faces(spacer.solid):
        surf = BRepAdaptor_Surface(f)
        if surf.GetType() != GeomAbs_Cylinder:
            continue
        cz = _face_center(f)[2]
        if not (z_lo <= cz <= z_hi):
            continue
        cyl = surf.Cylinder()
        loc = cyl.Location()
        if any(abs(loc.X() - hx) < 1e-3 and abs(loc.Y() - hy) < 1e-3 for hx, hy in spacer.hole_centers):
            radii.append(cyl.Radius())
    return radii


# ── Module-scoped immutable fixtures ────────────────────────────────────────

@pytest.fixture(scope="module")
def default_spacer() -> ArrmaGraniteWingSpacer:
    """Shared default ArrmaGraniteWingSpacer with profile='fdm_standard'."""
    return ArrmaGraniteWingSpacer(profile="fdm_standard")


# ── Geometry, topology & lightweighting ─────────────────────────────────────

def test_single_valid_solid_and_bounding_box(default_spacer: ArrmaGraniteWingSpacer) -> None:
    spacer = default_spacer
    assert isinstance(spacer.solid, Solid)
    assert spacer.solid.solid_count == 1
    assert _is_valid(spacer.solid)

    bb = spacer.solid.bounding_box()
    assert bb.xmin == pytest.approx(-27.0, abs=1e-6)
    assert bb.xmax == pytest.approx(27.0, abs=1e-6)
    assert bb.ymin == pytest.approx(-16.5, abs=1e-6)
    assert bb.ymax == pytest.approx(16.5, abs=1e-6)
    assert bb.zmin == pytest.approx(0.0, abs=1e-6)
    assert bb.zmax == pytest.approx(22.0, abs=1e-6)

    # 3D Open-X + regular flat-top hexagon Z-wall honeycomb (> 41% volume reduction).
    vol = spacer.solid.volume
    assert 12000.0 < vol < 24000.0


# ── Profile-driven tolerances probed on real B-rep geometry ─────────────────

@pytest.mark.parametrize("profile_name", ["fdm_standard", "petg", "cnc"])
def test_profile_driven_bore_and_counterbore_diameters(
    profile_name: str, default_spacer: ArrmaGraniteWingSpacer
) -> None:
    prof = get_profile(profile_name)
    spacer = (
        default_spacer
        if profile_name == "fdm_standard"
        else ArrmaGraniteWingSpacer(profile=profile_name)
    )

    expected_bore_d = METRIC_SIZES["M3"]["clearance"] + 2.0 * prof.free.radial
    expected_cb_d = spacer.boss_diameter + 2.0 * prof.slip.radial
    expected_cb_depth = spacer.boss_height + prof.slip.axial

    assert spacer.bore_diameter == pytest.approx(expected_bore_d, abs=1e-9)
    assert spacer.counterbore_diameter == pytest.approx(expected_cb_d, abs=1e-9)
    assert spacer.counterbore_depth == pytest.approx(expected_cb_depth, abs=1e-9)

    # Probe actual cut B-rep cylindrical faces on both holes.
    cb_radii = _cylinder_radii_near_holes(spacer, 0.0, spacer.counterbore_depth)
    bore_radii = _cylinder_radii_near_holes(spacer, spacer.counterbore_depth + 0.5, spacer.thickness - 0.1)
    boss_radii = _cylinder_radii_near_holes(spacer, spacer.thickness + 0.1, spacer.total_height_z)

    assert len(cb_radii) >= 2
    assert len(bore_radii) >= 2
    assert len(boss_radii) >= 2
    assert all(r == pytest.approx(expected_cb_d / 2.0, abs=1e-6) for r in cb_radii)
    assert all(r == pytest.approx(expected_bore_d / 2.0, abs=1e-6) for r in bore_radii)
    assert all(r == pytest.approx(spacer.boss_diameter / 2.0, abs=1e-6) for r in boss_radii)


# ── +Z Center Y-Direction Groove Probe & Positive Controls ──────────────────

def test_center_y_groove_geometry_and_controls(default_spacer: ArrmaGraniteWingSpacer) -> None:
    spacer = default_spacer
    spacer_faces = _faces(spacer.solid)
    floor_faces = [
        f
        for f in spacer_faces
        if (n := _plane_normal(f)) is not None
        and n[2] > 0.999
        and abs(_face_center(f)[2] - spacer.groove_floor_z) < 1e-4
    ]
    assert len(floor_faces) == 1
    fxmin, fymin, fzmin, fxmax, fymax, fzmax = _exact_bbox(floor_faces[0])
    assert fzmin == pytest.approx(15.5, abs=1e-6)
    assert fzmax == pytest.approx(15.5, abs=1e-6)
    assert fxmax - fxmin == pytest.approx(2.5, abs=1e-6)
    assert fymax - fymin == pytest.approx(spacer.center_spine_length, abs=1e-6)

    wall_faces = [
        f
        for f in spacer_faces
        if (n := _plane_normal(f)) is not None
        and abs(abs(n[0]) - 1.0) < 1e-4
        and abs(abs(_face_center(f)[0]) - 1.25) < 1e-4
        and _face_center(f)[2] > 15.5
    ]
    assert len(wall_faces) == 2

    # Positive control 1: wider/deeper groove shifts probed B-rep floor and increases cut volume.
    wider = ArrmaGraniteWingSpacer(
        center_groove_width=3.5, center_groove_depth=6.0, profile="fdm_standard"
    )
    wider_floors = [
        f
        for f in _faces(wider.solid)
        if (n := _plane_normal(f)) is not None
        and n[2] > 0.999
        and abs(_face_center(f)[2] - 14.0) < 1e-4
    ]
    assert len(wider_floors) == 1
    wxmin, _, _, wxmax, _, _ = _exact_bbox(wider_floors[0])
    assert wxmax - wxmin == pytest.approx(3.5, abs=1e-6)
    assert wider.solid.volume < spacer.solid.volume

    # Positive control 2: omitting the groove removes the recessed floor and increases volume.
    no_groove = ArrmaGraniteWingSpacer(center_groove_depth=0.0, profile="fdm_standard")
    assert no_groove.solid.volume > spacer.solid.volume


# ── OH5(b) Stepped Bridging & Positive Control ──────────────────────────────

@pytest.mark.parametrize("bridge_mode", ["stepped", "membrane"])
def test_oh5_bridged_counterbores_have_no_inner_wires(
    bridge_mode: str, default_spacer: ArrmaGraniteWingSpacer
) -> None:
    spacer = (
        default_spacer
        if bridge_mode == "stepped"
        else ArrmaGraniteWingSpacer(counterbore_bridge=bridge_mode, profile="fdm_standard")
    )
    down_faces = _downward_horizontal_faces(spacer.solid)
    assert len(down_faces) >= 2
    assert all(_inner_wire_count(f) == 0 for f in down_faces)


def test_oh5_none_positive_control_flags_annular_inner_wires() -> None:
    """Positive control: unbridged mode MUST produce inner wires on the Z=cbore step."""
    spacer_none = ArrmaGraniteWingSpacer(counterbore_bridge="none", profile="fdm_standard")
    down_faces = _downward_horizontal_faces(spacer_none.solid)
    step_faces = [
        f for f in down_faces if abs(_face_center(f)[2] - spacer_none.counterbore_depth) < 1e-4
    ]
    assert len(step_faces) == 2
    assert all(_inner_wire_count(f) == 1 for f in step_faces)


# ── C4 Layer Grid Alignment ─────────────────────────────────────────────────

def test_horizontal_faces_align_to_layer_grid(default_spacer: ArrmaGraniteWingSpacer) -> None:
    spacer = default_spacer
    h = spacer.layer_height
    horiz_z = [
        _face_center(f)[2]
        for f in _faces(spacer.solid)
        if (n := _plane_normal(f)) is not None and abs(n[2]) > 0.999
    ]
    assert len(horiz_z) >= 7
    for z in horiz_z:
        if z <= 1e-6 or abs(z - spacer.groove_floor_z) < 1e-6:
            continue
        k = z / h
        assert abs(k - round(k)) < 1e-4, f"Off-grid horizontal face at Z={z}"

    # 4.6 mm on-grid override has zero off-grid horizontal planes.
    on_grid_spacer = ArrmaGraniteWingSpacer(center_groove_depth=4.6, profile="fdm_standard")
    for f in _faces(on_grid_spacer.solid):
        n = _plane_normal(f)
        if n is not None and abs(n[2]) > 0.999:
            z = _face_center(f)[2]
            if z <= 1e-6:
                continue
            k = z / on_grid_spacer.layer_height
            assert abs(k - round(k)) < 1e-4, f"4.6 mm override off-grid face at Z={z}"


# ── C6 Kinematic Mating Fit ─────────────────────────────────────────────────

def test_kinematic_stacking_fit(default_spacer: ArrmaGraniteWingSpacer) -> None:
    spacer = default_spacer
    upper = spacer.solid.translate((0.0, 0.0, spacer.thickness))

    seated_inter = spacer.solid.intersect(upper).volume
    shift_x = spacer.solid.intersect(upper.translate((0.5, 0.0, 0.0))).volume
    shift_y = spacer.solid.intersect(upper.translate((0.0, 0.5, 0.0))).volume

    assert seated_inter == pytest.approx(0.0, abs=1e-6)
    assert shift_x > 1.0
    assert shift_y > 1.0


# ── 3D Z-Wall Honeycomb Overhang & Weight Reduction ─────────────────────────

def test_honeycomb_reduces_volume_and_has_no_overhangs(
    default_spacer: ArrmaGraniteWingSpacer,
) -> None:
    spacer_hc = default_spacer
    spacer_solid_z = ArrmaGraniteWingSpacer(enable_honeycomb=False, profile="fdm_standard")

    delta_vol = spacer_solid_z.solid.volume - spacer_hc.solid.volume
    assert delta_vol > 2000.0

    hc_faces = _faces(spacer_hc.solid)

    # Zero non-horizontal downward planar faces exceed 45 deg overhang from vertical.
    max_neg_nz = -math.sin(math.radians(45.0)) - 1e-4
    steep_overhangs = [
        f
        for f in hc_faces
        if (n := _plane_normal(f)) is not None and -0.999 < n[2] < max_neg_nz
    ]
    assert not steep_overhangs

    # All 32 regular flat-top hexagon ceilings (20 end-lobe + 12 arm) have 0 inner wires,
    # and all 32 * 4 angled hex walls sit at exact 30.0 deg from vertical (|nz| = 0.5).
    hex_ceilings = [
        f
        for f in hc_faces
        if (n := _plane_normal(f)) is not None
        and n[2] < -0.999
        and _face_center(f)[2] >= spacer_hc.honeycomb_deck - 1e-4
    ]
    assert len(hex_ceilings) == 32
    assert all(_inner_wire_count(f) == 0 for f in hex_ceilings)

    angled_hex_walls = [
        f
        for f in hc_faces
        if (n := _plane_normal(f)) is not None
        and 0.1 < abs(n[2]) < 0.9
        and (
            spacer_hc.honeycomb_deck - 1e-4
            <= _face_center(f)[2]
            <= spacer_hc.thickness - spacer_hc.honeycomb_deck + 1e-4
        )
    ]
    assert len(angled_hex_walls) == 32 * 4
    assert all(abs(abs(_plane_normal(f)[2]) - 0.5) < 1e-4 for f in angled_hex_walls)


# ── Parameter overrides & validation ────────────────────────────────────────

@pytest.mark.parametrize(
    "kwargs",
    [
        {"screw_size": "M4"},
        {"thickness": 15.0},
        {"center_spine_length": 33.0},
        {"center_groove_depth": 0.0},
        {"enable_honeycomb": False},
        {"counterbore_bridge": "membrane"},
    ],
)
def test_parameter_overrides_build_cleanly(kwargs: dict) -> None:
    spacer = ArrmaGraniteWingSpacer(profile="fdm_standard", **kwargs)
    assert spacer.solid.solid_count == 1
    assert _is_valid(spacer.solid)


@pytest.mark.parametrize(
    "bad_kwargs",
    [
        {"thickness": 0.0},
        {"thickness": -5.0},
        {"screw_size": "M99"},
        {"counterbore_bridge": "invalid"},
        {"screw_size": "M5"},  # 5.6 mm bore leaves < 2*0.9 mm wall inside 7.0 mm boss
        {"end_corner_radius": 7.5},  # > min(14.0, 33.0) / 2
        {"center_spine_length": 35.0},  # > height (33.0)
        {"center_spine_length": 8.0},  # too short to clear X-arm junction + fillet
        {"center_groove_width": 4.5},  # leaves < 0.9 mm spine wall outside groove+chamfers
        {"center_groove_depth": 19.5},  # leaves < 0.9 mm thickness beneath groove floor
        {"arm_width": 14.0},  # leaves insufficient X-arm / side-window clearance
        {"honeycomb_deck": 1.0},  # below counterbore_depth + 2*layer_height
        {"honeycomb_wall": 0.4},  # below 2-perimeter _MIN_WALL
        {"honeycomb_web_thickness": 0.4},  # below 2-perimeter _MIN_WALL
    ],
)
def test_invalid_parameters_raise_value_error(bad_kwargs: dict) -> None:
    with pytest.raises(ValueError):
        ArrmaGraniteWingSpacer(profile="fdm_standard", **bad_kwargs)
