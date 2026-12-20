"""Tests for HelicalGear — double-helix geometry and crossed-axis meshing.

Covers the ``double_helix`` constructor flag (herringbone geometry) and the
crossed-helical posing layer (``crossed_mesh_with`` /
``crossed_center_distance_to``) per the design Tests table in
``docs/design_plans/2026-06-26-crossed-helical-mesh_design.md``.
"""

from __future__ import annotations

import math

import pytest

from vibe_cading.geometry import Solid
from vibe_cading.mechanical.gears.helical import HelicalGear
from vibe_cading.mechanical.gears.spur import SpurGear


# ── Module-scoped immutable fixtures ─────────────────────────────────────────
@pytest.fixture(scope="module")
def double_helix_gear() -> HelicalGear:
    """Shared double-helix gear (m=1.5, z=18, fw=12, beta=30, no bore)."""
    return HelicalGear(module=1.5, teeth=18, face_width=12.0, helix_angle=30,
                       double_helix=True)


@pytest.fixture(scope="module")
def crossed_pair_45() -> tuple[HelicalGear, HelicalGear]:
    """Shared crossed-axis (45°, 45°) helical gear pair."""
    return _crossed_pair(45, 45)


@pytest.fixture(scope="module")
def crossed_pair_60_30() -> tuple[HelicalGear, HelicalGear]:
    """Shared crossed-axis (60°, 30°) helical gear pair."""
    return _crossed_pair(60, 30)


@pytest.fixture(scope="module")
def crossed_gear_by_angle(crossed_pair_45, crossed_pair_60_30):
    """Module-scoped cache of single-helix gears keyed by helix_angle."""
    a45, _ = crossed_pair_45
    a60, b30 = crossed_pair_60_30
    cache: dict[float, HelicalGear] = {45: a45, 60: a60, 30: b30}

    def _get(helix_angle: float) -> HelicalGear:
        if helix_angle not in cache:
            cache[helix_angle] = HelicalGear(
                module=2, teeth=20, face_width=12, helix_angle=helix_angle
            )
        return cache[helix_angle]

    return _get


# ── double_helix geometry ────────────────────────────────────────────────────
def test_double_helix_is_single_solid_full_face_width(double_helix_gear):
    """Herringbone gear is one contiguous solid spanning the full face width."""
    g = double_helix_gear
    assert g.solid.solid_count == 1
    bb = g.solid.bounding_box()
    assert math.isclose(bb.zmin, 0.0, abs_tol=1e-6)
    assert math.isclose(bb.zmax, 12.0, abs_tol=1e-6)


def test_double_helix_bore_cuts_through(double_helix_gear):
    """A bore reduces volume and the result stays a single solid."""
    solid_hub = double_helix_gear
    bored = HelicalGear(module=1.5, teeth=18, face_width=12.0, helix_angle=30,
                        bore=5, double_helix=True)
    assert bored.solid.solid_count == 1
    assert bored.solid.volume < solid_hub.solid.volume
    # Pin the *full-through* property — a half-depth bore would still pass the
    # volume-decreased check above. A thin axial probe well inside the bore
    # radius must not intersect the gear anywhere along the full face width.
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

    probe = Solid(
        BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(0.0, 0.0, -1.0), gp_Dir(0.0, 0.0, 1.0)),
            1.0,  # bore radius is 2.5; 1.0 is inside
            14.0,  # span Z = -1 .. 13 (past both faces)
        ).Shape()
    )
    assert bored.solid.intersect(probe).solid_count == 0


def test_single_helix_unchanged_by_double_helix_default():
    """Default double_helix=False still produces a single-helix solid."""
    g = HelicalGear(module=1.5, teeth=18, face_width=12.0, helix_angle=30)
    assert g.double_helix is False
    assert g.solid.solid_count == 1


# ── crossed-axis meshing ─────────────────────────────────────────────────────
def _crossed_pair(b1=45, b2=45, **kw):
    a = HelicalGear(module=2, teeth=20, face_width=12, helix_angle=b1)
    b = HelicalGear(module=2, teeth=20, face_width=12, helix_angle=b2)
    return a, b


def test_crossed_mesh_returns_two_single_solids(crossed_pair_45):
    a, b = crossed_pair_45
    s_self, s_other = a.crossed_mesh_with(b)
    assert s_self.solid_count == 1
    assert s_other.solid_count == 1


def test_crossed_mesh_90deg_pose(crossed_pair_45):
    """Σ=90° (45°+45°): other's axis swings to −Y, X/Z centred on cd."""
    a, b = crossed_pair_45
    cd = a.crossed_center_distance_to(b)
    _, other = a.crossed_mesh_with(b)
    bb = other.bounding_box()
    assert bb.ymax <= 1e-6 and bb.ymin < -1.0          # axis swung to −Y
    assert math.isclose((bb.xmin + bb.xmax) / 2, cd, abs_tol=1e-6)
    assert math.isclose((bb.zmin + bb.zmax) / 2, 0.0, abs_tol=1e-6)


def test_crossed_center_distance_handles_unequal_helix(crossed_pair_60_30):
    """Different helix angles → different transverse modules; the crossed
    distance works where the parallel one (rightly) refuses."""
    a, b = crossed_pair_60_30             # same normal module, different β
    assert math.isclose(a.crossed_center_distance_to(b),
                        a.pitch_radius + b.pitch_radius, abs_tol=1e-9)
    assert a.pitch_radius != b.pitch_radius
    with pytest.raises(ValueError):
        a.center_distance_to(b)             # parallel: transverse modules differ


@pytest.mark.parametrize("b1,b2,expected", [
    (45, 45, 90.0),     # same hand → |β1|+|β2|
    (60, 30, 90.0),
    (45, -45, 0.0),     # opposite hand → ||β1|−|β2||
    (60, -30, 30.0),
])
def test_derived_shaft_angle_hand_detection(b1, b2, expected, crossed_gear_by_angle):
    a = crossed_gear_by_angle(b1)
    b = crossed_gear_by_angle(b2)
    assert math.isclose(a._derived_shaft_angle(b), expected)


def test_shaft_angle_override_changes_pose(crossed_pair_45):
    a, b = crossed_pair_45                # derived Σ = 90
    _, derived = a.crossed_mesh_with(b)
    _, forced = a.crossed_mesh_with(b, shaft_angle=60)
    bd, bf = derived.bounding_box(), forced.bounding_box()
    assert (bd.ymin, bd.ymax) != (bf.ymin, bf.ymax)


def test_crossed_mesh_rejects_non_helical(crossed_pair_45):
    a, _ = crossed_pair_45
    spur = SpurGear(module=2, teeth=20, face_width=12)
    with pytest.raises(TypeError):
        a.crossed_mesh_with(spur)
    assert not hasattr(spur, "crossed_mesh_with")


def test_crossed_mesh_rejects_module_and_pa_mismatch(crossed_pair_45):
    a, _ = crossed_pair_45
    wrong_module = HelicalGear(module=3, teeth=20, face_width=12, helix_angle=45)
    with pytest.raises(ValueError):
        a.crossed_mesh_with(wrong_module)
    wrong_pa = HelicalGear(module=2, teeth=20, face_width=12, helix_angle=45,
                           pressure_angle=25)
    with pytest.raises(ValueError):
        a.crossed_mesh_with(wrong_pa)


def test_parallel_mesh_with_unaffected():
    """Backward-compat: the base parallel mesh path is intact for spur gears."""
    a = SpurGear(module=2, teeth=20, face_width=8)
    b = SpurGear(module=2, teeth=20, face_width=8)
    pa, pb = a.mesh_with(b)
    assert pa.solid_count == 1 and pb.solid_count == 1
    cd = a.center_distance_to(b)
    bb = pb.bounding_box()
    assert abs((bb.xmin + bb.xmax) / 2 - cd) < 1.0
