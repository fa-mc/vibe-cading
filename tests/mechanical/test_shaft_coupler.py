# SPDX-License-Identifier: Apache-2.0

"""Comprehensive tests for ``vibe_cading.mechanical.couplers.ShaftCoupler``."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests._geom_probe import SolidProbe, is_valid_solid
from vibe_cading.geometry import Solid
from vibe_cading.mechanical.couplers import ShaftCoupler
from vibe_cading.protocols import AssemblyProtocol, PartProtocol
from vibe_cading.tools.dfam_check import run_dfam_check
from vibe_cading.tools.structural_check import run_structural_check

_REPO_ROOT = Path(__file__).resolve().parents[2]


def test_lazy_import_and_instantiation_zero_kernels() -> None:
    """Importing couplers and instantiating ShaftCoupler loads zero CAD kernels."""
    probe = (
        "import sys; "
        "from vibe_cading.mechanical.couplers import ShaftCoupler; "
        "c = ShaftCoupler(); "
        "assert c.bore_a_shape == 'd_shaft' and c.bore_b_shape == 'round'; "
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


def test_default_construction_and_protocols() -> None:
    """Zero-arg ShaftCoupler() satisfies PartProtocol (non-Assembly) with exact bbox."""
    c = ShaftCoupler(profile="fdm_standard")
    assert isinstance(c, PartProtocol)
    assert not isinstance(c, AssemblyProtocol)

    s = c.solid
    assert isinstance(s, Solid)
    assert s.solid_count == 1
    assert is_valid_solid(s)

    bb = s.bounding_box()
    assert abs(bb.xmin - (-10.0)) < 1e-4
    assert abs(bb.xmax - 10.0) < 1e-4
    assert abs(bb.ymin - (-10.0)) < 1e-4
    assert abs(bb.ymax - 10.0) < 1e-4
    assert abs(bb.zmin - 0.0) < 1e-4
    assert abs(bb.zmax - 28.0) < 1e-4
    # Load-bearing outer wall behind captive M3 nuts stays >= 1.5 mm on both hubs.
    assert c.nut_wall_a_outer >= 1.5 - 1e-6
    assert c.nut_wall_b_outer >= 1.5 - 1e-6


@pytest.mark.parametrize("bore_a_shape", ["round", "d_shaft", "hex"])
@pytest.mark.parametrize("bore_b_shape", ["round", "d_shaft", "hex"])
@pytest.mark.parametrize("flexible", [False, True])
def test_all_shape_and_flex_combinations_single_solid(
    bore_a_shape: str,
    bore_b_shape: str,
    flexible: bool,
) -> None:
    """All 18 (bore_a_shape, bore_b_shape, flexible) combinations yield 1 valid solid."""
    c = ShaftCoupler(
        bore_a_shape=bore_a_shape,  # type: ignore[arg-type]
        bore_b_shape=bore_b_shape,  # type: ignore[arg-type]
        flexible=flexible,
        profile="fdm_standard",
    )
    s = c.solid
    assert s.solid_count == 1
    assert is_valid_solid(s)
    assert s.volume > 0.0


def test_equal_bores_and_descending_bores_single_solid() -> None:
    """Identical bores and descending bores (both rigid and flexible) build cleanly with C2 pass."""
    eq = ShaftCoupler(
        bore_a_mm=6.0,
        bore_b_mm=6.0,
        bore_a_shape="round",
        bore_b_shape="round",
        profile="fdm_standard",
    )
    assert eq.solid.solid_count == 1
    assert eq.transition_height == 0.0
    assert is_valid_solid(eq.solid)

    for flex in (False, True):
        desc = ShaftCoupler(
            bore_a_mm=8.0,
            bore_b_mm=5.0,
            bore_a_shape="hex",
            bore_b_shape="d_shaft",
            flexible=flex,
            profile="fdm_standard",
        )
        assert desc.transition_height > 1.0
        assert desc.solid.solid_count == 1
        assert is_valid_solid(desc.solid)
        rep = run_dfam_check(desc.solid, checks=("topology", "c1", "c2", "c3"), spacing=2.0)
        assert rep["checks"]["topology"]["ok"]
        assert rep["checks"]["c2"]["ok"], (flex, rep["checks"]["c2"])
        non_cyl_c1 = [
            r
            for r in rep["checks"]["c1"]["regions"]
            if r.get("type") not in ("CYLINDER", "horizontal_ceiling")
        ]
        assert non_cyl_c1 == [], (flex, non_cyl_c1)
        if not flex:
            assert rep["checks"]["c3"]["ok"], rep["checks"]["c3"]

    # Descending & same-diameter round-upper-bore transitions must also pass C2 with zero slivers.
    for bore_a, bore_b, shape_a in (
        (8.0, 5.0, "d_shaft"),
        (6.0, 5.0, "round"),
        (6.0, 6.0, "d_shaft"),
    ):
        c_rd = ShaftCoupler(
            bore_a_mm=bore_a,
            bore_b_mm=bore_b,
            bore_a_shape=shape_a,  # type: ignore[arg-type]
            bore_b_shape="round",
            flexible=False,
            profile="fdm_standard",
        )
        assert c_rd.solid.solid_count == 1
        rep_rd = run_dfam_check(c_rd.solid, checks=("topology", "c2", "c3"), spacing=2.0)
        assert rep_rd["checks"]["c2"]["ok"], (bore_a, bore_b, shape_a, rep_rd["checks"]["c2"])
        assert rep_rd["checks"]["c3"]["ok"], (bore_a, bore_b, shape_a, rep_rd["checks"]["c3"])


def test_bores_d_flat_hex_flat_nut_pockets_and_set_screws_positive_control() -> None:
    """Positive-control probes verify bores, D-flat/hex-flat orientation, captive nuts, and M3 holes."""
    c = ShaftCoupler(
        bore_a_mm=5.0,
        bore_b_mm=8.0,
        bore_a_shape="d_shaft",
        bore_b_shape="hex",
        flexible=False,
        profile="fdm_standard",
    )
    probe = SolidProbe(c.solid)

    # 1. Central shaft axis Z is completely open end-to-end.
    assert probe.ray_intervals((0.0, 0.0, -2.0), (0.0, 0.0, 1.0), 0.0, c.length + 4.0) == []
    # Positive control: solid coupler wall on -Y opposite the set screws.
    assert probe.contains((0.0, -7.5, c.z_screw_a))
    assert probe.contains((0.0, -7.5, c.z_screw_b))

    # 2. Lower D-shaft flat faces +Y: at r = 2.35 mm (between flat_y ~2.05 and r_bore ~2.55),
    #    +Y is SOLID (the D-flat!), while -Y is OPEN bore void.
    z_a_test = 2.5
    assert probe.contains((0.0, 2.35, z_a_test)), "Expected D-shaft flat solid on +Y"
    assert not probe.contains((0.0, -2.35, z_a_test)), "Expected round bore void on -Y"

    # 3. Upper hex bore has flats perpendicular to ±Y (af/2 + clr = 4.05) and vertices on ±X
    #    (circumradius = 4.677): at radius 4.35 mm, +Y is SOLID (outside flat), +X is VOID (inside vertex).
    z_b_test = c.length - 2.5
    assert probe.contains((0.0, 4.35, z_b_test)), "Expected hex flat solid on +Y"
    assert not probe.contains((4.35, 0.0, z_b_test)), "Expected hex vertex void on +X"

    # 4. Captive M3 nut pockets & drop-in channels open at y_mid, bounded by solid inner & outer walls.
    y_mid_a = 0.5 * (c.y_nut_a_in + c.y_nut_a_out)
    y_mid_b = 0.5 * (c.y_nut_b_in + c.y_nut_b_out)
    assert not probe.contains((0.0, y_mid_a, 1.5)), "Hub A nut drop-in channel blocked"
    assert not probe.contains((0.0, y_mid_b, c.length - 1.5)), "Hub B nut drop-in channel blocked"
    # Solid retaining outer wall outside nut pockets (away from M3 screw hole Z).
    assert probe.contains((0.0, c.outer_radius - 0.8, 1.5))
    assert probe.contains((0.0, c.outer_radius - 0.8, c.length - 1.5))

    # 5. Radial M3 set-screw clearance holes open from +Y outer wall to center bore,
    #    while leaving the opposite -Y wall intact (non-waste-side bounded at Y = 0).
    for z_s in (c.z_screw_a, c.z_screw_b):
        ivs_plus_y = probe.ray_intervals((0.0, 0.0, z_s), (0.0, 1.0, 0.0), 0.0, c.outer_radius + 2.0)
        assert ivs_plus_y == [], f"Radial M3 hole at Z={z_s} blocked: {ivs_plus_y}"
        ivs_minus_y = probe.ray_intervals((0.0, 0.0, z_s), (0.0, -1.0, 0.0), 0.0, c.outer_radius + 2.0)
        assert len(ivs_minus_y) == 1 and (ivs_minus_y[0][1] - ivs_minus_y[0][0]) > 5.0


@pytest.mark.parametrize(
    ("dia_mm", "across_d_mm", "od_mm"),
    [
        (5.0, 4.5, 20.0),
        (6.0, 5.5, 20.0),
        (6.35, 5.85, 22.0),
        (8.0, 7.5, 22.0),
        (10.0, 9.5, 24.0),
    ],
)
def test_commercial_d_shafts_clear_hub_bore_with_zero_interference(
    dia_mm: float,
    across_d_mm: float,
    od_mm: float,
) -> None:
    """Standard commercial 0.5 mm-flat D-shafts (5..10 mm) slide into d_shaft bores cleanly."""
    from vibe_cading._b123d_utils import require_build123d

    bd = require_build123d("test_shaft_coupler")
    c = ShaftCoupler(
        bore_a_mm=dia_mm,
        bore_b_mm=5.0,
        bore_a_shape="d_shaft",
        bore_b_shape="round",
        outer_diameter=od_mm,
        length=32.0,
        profile="cnc",
    )
    flat_y = across_d_mm - dia_mm / 2.0
    shaft = Solid.from_native(
        bd.Cylinder(dia_mm / 2.0, 10.0, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
        - bd.Pos(0.0, flat_y, 0.0)
        * bd.Box(2.0 * dia_mm, 2.0 * dia_mm, 10.0, align=(bd.Align.CENTER, bd.Align.MIN, bd.Align.MIN))
    )
    assert c.solid.intersect(shaft).volume < 1e-4
    # Positive control: rotating the D-shaft 180° (flat on -Y) MUST interfere with the bore's +Y flat.
    assert c.solid.intersect(shaft.rotate("Z", 180.0)).volume > 0.5


def test_flexible_waist_slots_and_measured_bending_compliance_vs_rigid() -> None:
    """Flexible coupler carves a real relief waist + 2 orthogonal bridge slits with >5x compliance."""
    rigid = ShaftCoupler(flexible=False, profile="fdm_standard")
    flex = ShaftCoupler(flexible=True, profile="fdm_standard")

    assert flex.waist_depth >= 2.5
    assert flex.flex_compliance_ratio >= 5.0
    assert flex.solid.volume < rigid.solid.volume - 1000.0

    p_rigid = SolidProbe(rigid.solid)
    p_flex = SolidProbe(flex.solid)

    z1 = flex.flex_tier1_z_bot + 0.5 * flex.flex_slot_height
    z2 = flex.flex_tier2_z_bot + 0.5 * flex.flex_slot_height
    strut_mid = 0.5 * (flex.flex_window_half_width + flex.waist_half_width)
    waist_outside = flex.waist_half_width + 1.2

    # Relief waist removes outer cylinder material at waist_outside while rigid stays solid.
    assert not p_flex.contains((waist_outside, 0.0, z1))
    assert not p_flex.contains((0.0, waist_outside, z2))
    assert p_rigid.contains((waist_outside, 0.0, z1))
    assert p_rigid.contains((0.0, waist_outside, z2))

    # Tier 1 opens straight through ±Y (at X=0), while rigid is solid on both sides.
    assert p_flex.ray_intervals((0.0, -12.0, z1), (0.0, 1.0, 0.0), 0.0, 24.0) == []
    assert len(p_rigid.ray_intervals((0.0, -12.0, z1), (0.0, 1.0, 0.0), 0.0, 24.0)) >= 2
    # Paired bending struts at ±X remain solid in Tier 1.
    assert p_flex.contains((strut_mid, 0.0, z1))
    assert p_flex.contains((-strut_mid, 0.0, z1))

    # Tier 2 opens straight through ±X (at Y=0), while rigid is solid in both walls.
    assert p_flex.ray_intervals((-12.0, 0.0, z2), (1.0, 0.0, 0.0), 0.0, 24.0) == []
    assert len(p_rigid.ray_intervals((-12.0, 0.0, z2), (1.0, 0.0, 0.0), 0.0, 24.0)) == 2
    # Paired bending struts at ±Y remain solid in Tier 2.
    assert p_flex.contains((0.0, strut_mid, z2))
    assert p_flex.contains((0.0, -strut_mid, z2))

    # B-Rep SC1 cross-section inertia confirms real bending compliance >= 5x vs rigid midsection.
    sc_rigid = run_structural_check(rigid.solid, checks=("sc1",), axis="Z", step=1.5)
    sc_flex = run_structural_check(flex.solid, checks=("sc1",), axis="Z", step=0.8)
    rigid_i_mid = min(
        st["i_min_mm4"]
        for st in sc_rigid["checks"]["sc1"]["stations"]
        if 10.0 <= st["s_mm"] <= 18.0
    )
    flex_i_min = min(
        st["i_min_mm4"]
        for st in sc_flex["checks"]["sc1"]["stations"]
        if flex.flex_z_lo <= st["s_mm"] <= flex.flex_z_hi
    )
    assert rigid_i_mid / flex_i_min >= 5.0, (rigid_i_mid, flex_i_min)


def test_profile_sensitivity_and_material_profiles() -> None:
    """Looser profiles widen bores and nut pockets monotonically; shipped FDM profiles build cleanly."""
    v_cnc = ShaftCoupler(profile="cnc").solid.volume
    v_fdm = ShaftCoupler(profile="fdm_standard").solid.volume
    v_petg = ShaftCoupler(profile="petg").solid.volume
    assert v_cnc > v_fdm > v_petg

    for prof_name in ("fdm_standard", "petg", "tpu_95a", "cnc"):
        for flex in (False, True):
            s = ShaftCoupler(flexible=flex, profile=prof_name).solid
            assert s.solid_count == 1
            assert is_valid_solid(s)


def test_dfam_overhang_bridge_and_wall_checks() -> None:
    """Rigid, flexible, extended-length, and large-bore couplers pass C2 bridges & waist C1/C3."""
    cases = [
        dict(flexible=False, profile="fdm_standard"),
        dict(flexible=True, profile="fdm_standard"),
        dict(flexible=True, length=40.0, profile="fdm_standard"),
        dict(flexible=True, bore_a_mm=10.0, bore_b_mm=12.0, outer_diameter=26.0, length=34.0, profile="fdm_standard"),
        dict(flexible=True, profile="petg"),
    ]
    for kw in cases:
        c = ShaftCoupler(**kw)
        rep = run_dfam_check(
            c.solid,
            checks=("topology", "c1", "c2", "c3"),
            spacing=2.0,
        )
        assert rep["checks"]["topology"]["ok"], kw
        # Zero planar or conical C1 overhangs anywhere (only small horizontal M3 cylinder tops).
        non_cyl_c1 = [
            r
            for r in rep["checks"]["c1"]["regions"]
            if r.get("type") not in ("CYLINDER", "horizontal_ceiling")
        ]
        assert non_cyl_c1 == [], (kw, non_cyl_c1)
        # All horizontal bridges (nut drop-in roof + flexible bridge slits) satisfy C2 OH4/OH5.
        assert rep["checks"]["c2"]["ok"], (kw, rep["checks"]["c2"])

        if not c.flexible:
            assert rep["checks"]["c3"]["ok"], (kw, rep["checks"]["c3"])
        else:
            # Zero thin-wall C3 violations anywhere in the flexure waist, struts, or diaphragm;
            # any C3 ray hit on curved hubs must be strictly on the curved outer lip of the
            # perpendicular M3 ClearanceHole (where inward cylinder normals graze the hole wall).
            for v in rep["checks"]["c3"]["violations"]:
                pt = v["point"]
                in_flex_zone = (c.flex_z_lo - 1.0) <= pt["z"] <= (c.flex_z_hi + 1.0)
                assert not in_flex_zone, f"Unexpected C3 violation in flexure zone: {v}"
                near_m3_rim = (
                    pt["y"] > c.outer_radius - 0.6
                    and abs(pt["x"]) <= c.m3_hole_radius + 0.25
                    and min(abs(pt["z"] - c.z_screw_a), abs(pt["z"] - c.z_screw_b))
                    <= c.m3_hole_radius + 0.25
                )
                assert near_m3_rim, f"Unexpected C3 violation away from M3 rim: {v}"


def test_demo_returns_valid_pieces() -> None:
    """ShaftCoupler.demo() returns valid colored AssemblyPiece lists."""
    pieces = ShaftCoupler.demo()
    assert len(pieces) == 2
    for solid, name, color in pieces:
        assert isinstance(solid, Solid)
        assert solid.solid_count == 1
        assert name and color

    single = ShaftCoupler.demo(flexible=True, profile="fdm_standard")
    assert len(single) == 1
    assert single[0][0].solid_count == 1


@pytest.mark.parametrize(
    "bad_kwargs",
    [
        {"bore_a_mm": 0.0},
        {"bore_b_mm": -3.0},
        {"bore_a_mm": True},
        {"bore_a_mm": float("nan")},
        {"outer_diameter": 0.0},
        {"length": -10.0},
        {"bore_a_shape": "square"},
        {"bore_b_shape": "keyed"},
        {"flexible": 1},
        # Insufficient radial wall for M3 captive nut pocket.
        {"bore_b_mm": 10.0, "outer_diameter": 20.0},
        {"bore_b_mm": 8.0, "outer_diameter": 16.0},
        # Too short for dual M3 clamping hubs.
        {"length": 12.0, "flexible": False},
        # Too short for dual M3 clamping hubs + 44° waist + 2-tier flexure slots.
        {"length": 20.0, "flexible": True},
        # Short stepped-down rigid coupler whose 45° transition cone would pinch Hub B's nut web.
        {
            "bore_a_mm": 8.5,
            "bore_b_mm": 6.0,
            "bore_a_shape": "hex",
            "bore_b_shape": "round",
            "outer_diameter": 20.0,
            "length": 16.0,
            "flexible": False,
        },
    ],
)
def test_validation_rejects_invalid_inputs(bad_kwargs: dict) -> None:
    """Invalid parameters and physically impossible dimensions fail fast with ValueError."""
    with pytest.raises(ValueError):
        ShaftCoupler(profile="fdm_standard", **bad_kwargs)
