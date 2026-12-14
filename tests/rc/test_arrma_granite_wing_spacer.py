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

"""Tests for ``ArrmaGraniteWingSpacer``."""

from __future__ import annotations

import math

import cadquery as cq
import pytest
from OCP.Bnd import Bnd_Box
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBndLib import BRepBndLib

from vibe_cading.mechanical.screws.metric import METRIC_SIZES
from vibe_cading.print_settings import get_profile
from vibe_cading.rc.arrma_granite_wing_spacer import ArrmaGraniteWingSpacer


def _exact_bbox(shape: cq.Workplane | cq.Shape) -> tuple[float, float, float, float, float, float]:
    occ_shape = shape.val().wrapped if isinstance(shape, cq.Workplane) else shape.wrapped
    bb = Bnd_Box()
    BRepBndLib.AddOptimal_s(occ_shape, bb, False)
    assert not bb.IsVoid()
    return bb.Get()


def _downward_horizontal_faces(wp: cq.Workplane, min_z: float = 1e-6) -> list[cq.Face]:
    return [
        f
        for f in wp.val().Faces()
        if f.geomType() == "PLANE" and f.normalAt().z < -0.999 and f.Center().z > min_z
    ]


def _cylinder_radii_near_holes(
    spacer: ArrmaGraniteWingSpacer, z_lo: float, z_hi: float
) -> list[float]:
    radii = []
    for f in spacer.solid.val().Faces():
        if f.geomType() != "CYLINDER":
            continue
        cz = f.Center().z
        if not (z_lo <= cz <= z_hi):
            continue
        cyl = BRepAdaptor_Surface(f.wrapped).Cylinder()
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
    solids = spacer.solid.solids().vals()
    assert len(solids) == 1
    assert spacer.solid.val().isValid()

    xmin, ymin, zmin, xmax, ymax, zmax = _exact_bbox(spacer.solid)
    assert xmin == pytest.approx(-27.0, abs=1e-6)
    assert xmax == pytest.approx(27.0, abs=1e-6)
    assert ymin == pytest.approx(-16.5, abs=1e-6)
    assert ymax == pytest.approx(16.5, abs=1e-6)
    assert zmin == pytest.approx(0.0, abs=1e-6)
    assert zmax == pytest.approx(22.0, abs=1e-6)

    # 3D Open-X + regular flat-top hexagon Z-wall honeycomb (> 41% volume reduction).
    vol = spacer.solid.val().Volume()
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
    floor_faces = [
        f
        for f in spacer.solid.val().Faces()
        if (
            f.geomType() == "PLANE"
            and f.normalAt().z > 0.999
            and abs(f.Center().z - spacer.groove_floor_z) < 1e-4
        )
    ]
    assert len(floor_faces) == 1
    fxmin, fymin, fzmin, fxmax, fymax, fzmax = _exact_bbox(floor_faces[0])
    assert fzmin == pytest.approx(15.5, abs=1e-6)
    assert fzmax == pytest.approx(15.5, abs=1e-6)
    assert fxmax - fxmin == pytest.approx(2.5, abs=1e-6)
    assert fymax - fymin == pytest.approx(spacer.center_spine_length, abs=1e-6)

    wall_faces = [
        f
        for f in spacer.solid.val().Faces()
        if (
            f.geomType() == "PLANE"
            and abs(abs(f.normalAt().x) - 1.0) < 1e-4
            and abs(abs(f.Center().x) - 1.25) < 1e-4
            and f.Center().z > 15.5
        )
    ]
    assert len(wall_faces) == 2

    # Positive control 1: wider/deeper groove shifts probed B-rep floor and increases cut volume.
    wider = ArrmaGraniteWingSpacer(
        center_groove_width=3.5, center_groove_depth=6.0, profile="fdm_standard"
    )
    wider_floors = [
        f
        for f in wider.solid.val().Faces()
        if (
            f.geomType() == "PLANE"
            and f.normalAt().z > 0.999
            and abs(f.Center().z - 14.0) < 1e-4
        )
    ]
    assert len(wider_floors) == 1
    wxmin, _, _, wxmax, _, _ = _exact_bbox(wider_floors[0])
    assert wxmax - wxmin == pytest.approx(3.5, abs=1e-6)
    assert wider.solid.val().Volume() < spacer.solid.val().Volume()

    # Positive control 2: omitting the groove removes the recessed floor and increases volume.
    no_groove = ArrmaGraniteWingSpacer(center_groove_depth=0.0, profile="fdm_standard")
    assert no_groove.solid.val().Volume() > spacer.solid.val().Volume()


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
    assert all(len(f.innerWires()) == 0 for f in down_faces)


def test_oh5_none_positive_control_flags_annular_inner_wires() -> None:
    """Positive control: unbridged mode MUST produce inner wires on the Z=cbore step."""
    spacer_none = ArrmaGraniteWingSpacer(counterbore_bridge="none", profile="fdm_standard")
    down_faces = _downward_horizontal_faces(spacer_none.solid)
    step_faces = [f for f in down_faces if abs(f.Center().z - spacer_none.counterbore_depth) < 1e-4]
    assert len(step_faces) == 2
    assert all(len(f.innerWires()) == 1 for f in step_faces)


# ── C4 Layer Grid Alignment ─────────────────────────────────────────────────

def test_horizontal_faces_align_to_layer_grid(default_spacer: ArrmaGraniteWingSpacer) -> None:
    spacer = default_spacer
    h = spacer.layer_height
    horiz_z = [
        f.Center().z
        for f in spacer.solid.val().Faces()
        if f.geomType() == "PLANE" and abs(f.normalAt().z) > 0.999
    ]
    assert len(horiz_z) >= 7
    for z in horiz_z:
        if z <= 1e-6 or abs(z - spacer.groove_floor_z) < 1e-6:
            continue
        k = z / h
        assert abs(k - round(k)) < 1e-4, f"Off-grid horizontal face at Z={z}"

    # 4.6 mm on-grid override has zero off-grid horizontal planes.
    on_grid_spacer = ArrmaGraniteWingSpacer(center_groove_depth=4.6, profile="fdm_standard")
    for f in on_grid_spacer.solid.val().Faces():
        if f.geomType() == "PLANE" and abs(f.normalAt().z) > 0.999:
            z = f.Center().z
            if z <= 1e-6:
                continue
            k = z / on_grid_spacer.layer_height
            assert abs(k - round(k)) < 1e-4, f"4.6 mm override off-grid face at Z={z}"


# ── C6 Kinematic Mating Fit ─────────────────────────────────────────────────

def test_kinematic_stacking_fit(default_spacer: ArrmaGraniteWingSpacer) -> None:
    spacer = default_spacer
    upper = spacer.solid.translate((0.0, 0.0, spacer.thickness))

    seated_inter = spacer.solid.intersect(upper).val().Volume()
    shift_x = spacer.solid.intersect(upper.translate((0.5, 0.0, 0.0))).val().Volume()
    shift_y = spacer.solid.intersect(upper.translate((0.0, 0.5, 0.0))).val().Volume()

    assert seated_inter == pytest.approx(0.0, abs=1e-6)
    assert shift_x > 1.0
    assert shift_y > 1.0


# ── 3D Z-Wall Honeycomb Overhang & Weight Reduction ─────────────────────────

def test_honeycomb_reduces_volume_and_has_no_overhangs(
    default_spacer: ArrmaGraniteWingSpacer,
) -> None:
    spacer_hc = default_spacer
    spacer_solid_z = ArrmaGraniteWingSpacer(enable_honeycomb=False, profile="fdm_standard")

    delta_vol = spacer_solid_z.solid.val().Volume() - spacer_hc.solid.val().Volume()
    assert delta_vol > 2000.0

    # Zero non-horizontal downward planar faces exceed 45 deg overhang from vertical.
    max_neg_nz = -math.sin(math.radians(45.0)) - 1e-4
    steep_overhangs = [
        f
        for f in spacer_hc.solid.val().Faces()
        if f.geomType() == "PLANE" and -0.999 < f.normalAt().z < max_neg_nz
    ]
    assert not steep_overhangs

    # All 32 regular flat-top hexagon ceilings (20 end-lobe + 12 arm) have 0 inner wires,
    # and all 32 * 4 angled hex walls sit at exact 30.0 deg from vertical (|nz| = 0.5).
    hex_ceilings = [
        f
        for f in spacer_hc.solid.val().Faces()
        if (
            f.geomType() == "PLANE"
            and f.normalAt().z < -0.999
            and f.Center().z >= spacer_hc.honeycomb_deck - 1e-4
        )
    ]
    assert len(hex_ceilings) == 32
    assert all(len(f.innerWires()) == 0 for f in hex_ceilings)

    angled_hex_walls = [
        f
        for f in spacer_hc.solid.val().Faces()
        if (
            f.geomType() == "PLANE"
            and 0.1 < abs(f.normalAt().z) < 0.9
            and (
                spacer_hc.honeycomb_deck - 1e-4
                <= f.Center().z
                <= spacer_hc.thickness - spacer_hc.honeycomb_deck + 1e-4
            )
        )
    ]
    assert len(angled_hex_walls) == 32 * 4
    assert all(abs(abs(f.normalAt().z) - 0.5) < 1e-4 for f in angled_hex_walls)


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
    assert len(spacer.solid.solids().vals()) == 1
    assert spacer.solid.val().isValid()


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
