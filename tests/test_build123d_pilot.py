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

"""Native ``build123d`` pilot (``CableClip``) and D4 cross-backend parity tests.

Covers design brief Tests table rows #13 and #14:
- Zero-CadQuery environment guard (``VIBE_EXPECT_NO_CADQUERY=1``).
- Pure-math ``CableClip.__init__`` validation without importing ``build123d``.
- ``PartProtocol`` / ``CutterProtocol`` conformance, two-tier profile precedence,
  ``Solid.empty()`` on ``mount_hole_diameter=0.0``, and ``demo()``.
- ``check_topology``, 7/7 ``dfam_check --strict-grid``, and all 4 3D B-Rep C6
  kinematic boolean intersections with positive controls.
- D4 cross-backend SVG byte-identity against
  ``tests/fixtures/canonical_box_with_hole_iso_ne.svg``.
- End-to-end compatibility with ``boolean_diff``, ``surface_diff``,
  ``section_slicer``, MCP tools, and zero-copy cross-backend ``Solid.cut`` with
  STEP-imported host plates and pure-OCP ``Gear.bore_cutter``.
"""

from __future__ import annotations

import importlib.util
import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

from vibe_cading.mechanical.enclosures.cable_clip import CableClip
from vibe_cading.protocols import CutterProtocol, PartProtocol

_REPO_ROOT = Path(__file__).resolve().parents[1]
_GOLDEN_SVG = _REPO_ROOT / "tests" / "fixtures" / "canonical_box_with_hole_iso_ne.svg"


def test_zero_cadquery_ci_guard():
    """In the zero-CadQuery build123d CI job, cadquery MUST genuinely be absent."""
    if os.environ.get("VIBE_EXPECT_NO_CADQUERY") == "1":
        assert importlib.util.find_spec("cadquery") is None, (
            "cadquery is installed inside VIBE_EXPECT_NO_CADQUERY=1 environment!"
        )


def test_cable_clip_pure_math_validation_without_build123d():
    """Constructor validation runs in pure Python with zero build123d import."""
    # Valid defaults and boundary cable_diameter=2.0 with opening_ratio=0.80.
    default_clip = CableClip(profile="fdm_standard")
    assert default_clip.r_inner == pytest.approx(3.15)
    assert default_clip.r_outer == pytest.approx(4.50)
    assert default_clip.y_center == pytest.approx(9.00)
    assert default_clip.ear_x == pytest.approx(9.00)
    assert default_clip.d_hole == pytest.approx(3.30)

    small_clip = CableClip(
        cable_diameter=2.0, opening_ratio=0.80, profile="fdm_standard"
    )
    assert 2.0 * small_clip.opening_ratio * small_clip.r_inner < 2.0

    no_hole_clip = CableClip(mount_hole_diameter=0.0, profile="fdm_standard")
    assert no_hole_clip.d_hole == 0.0

    # Invalid ranges must raise ValueError.
    with pytest.raises(ValueError, match="cable_diameter"):
        CableClip(cable_diameter=1.5, profile="fdm_standard")
    with pytest.raises(ValueError, match="opening_ratio"):
        CableClip(opening_ratio=0.70, profile="fdm_standard")
    with pytest.raises(ValueError, match="opening_ratio"):
        CableClip(opening_ratio=0.95, profile="fdm_standard")
    with pytest.raises(ValueError, match="non-retaining"):
        # At cable_diameter=2.0 on fdm_standard (r_inner=1.15), 2*0.88*1.15 = 2.024 >= 2.0
        CableClip(cable_diameter=2.0, opening_ratio=0.88, profile="fdm_standard")
    with pytest.raises(ValueError, match="wall_thickness"):
        CableClip(wall_thickness=0.80, profile="fdm_standard")
    with pytest.raises(ValueError, match="flange_thickness"):
        CableClip(flange_thickness=1.0, profile="fdm_standard")
    with pytest.raises(ValueError, match="mount_hole_diameter"):
        CableClip(mount_hole_diameter=-1.0, profile="fdm_standard")
    with pytest.raises(ValueError, match="width"):
        CableClip(width=5.0, profile="fdm_standard")
    with pytest.raises(ValueError, match="flange_length"):
        CableClip(flange_length=4.0, profile="fdm_standard")
    with pytest.raises(ValueError, match="width"):
        CableClip(mount_hole_diameter=0.0, width=0.0, profile="fdm_standard")
    with pytest.raises(ValueError, match="flange_length"):
        CableClip(mount_hole_diameter=0.0, flange_length=0.0, profile="fdm_standard")

    # Clean subprocess check: constructing CableClip does not import build123d/OCP/cadquery.
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{_REPO_ROOT}{os.pathsep}{existing_pp}" if existing_pp else str(_REPO_ROOT)
    )
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; "
            "from vibe_cading.mechanical.enclosures import CableClip; "
            "c = CableClip(cable_diameter=2.0, opening_ratio=0.80, profile='fdm_standard'); "
            "leaked = [m for m in sys.modules if m.startswith(('build123d', 'cadquery', 'OCP'))]; "
            "assert not leaked, f'leaked: {leaked}'",
        ],
        cwd=str(_REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr


def test_cable_clip_protocols_two_tier_precedence_and_empty_cutter(monkeypatch):
    pytest.importorskip("build123d")
    from vibe_cading.geometry import Solid

    monkeypatch.setenv("PRINT_PROFILE", "cnc")
    clip_petg = CableClip(profile="petg")
    assert isinstance(clip_petg, PartProtocol)
    assert isinstance(clip_petg, CutterProtocol)
    assert isinstance(clip_petg.solid, Solid)

    # Two-tier precedence: constructor "petg" beats PRINT_PROFILE="cnc",
    # and call-time "cnc" overrides constructor "petg".
    cutter_petg = clip_petg.to_cutter()
    cutter_cnc = clip_petg.to_cutter(profile="cnc")
    assert isinstance(cutter_petg, Solid)
    assert isinstance(cutter_cnc, Solid)
    assert cutter_petg.bounding_box().zlen == pytest.approx(3.0 + 2 * 0.20, abs=1e-3)
    assert cutter_cnc.bounding_box().zlen == pytest.approx(3.0 + 2 * 0.02, abs=1e-3)
    assert cutter_petg.volume > cutter_cnc.volume

    # mount_hole_diameter=0.0 yields Solid.empty() cutter.
    no_holes = CableClip(mount_hole_diameter=0.0, profile="fdm_standard")
    assert no_holes.to_cutter().is_empty is True

    # demo() returns list[AssemblyPiece] of Solid items.
    pieces = CableClip.demo(profile="fdm_standard")
    assert len(pieces) == 2
    assert all(isinstance(p[0], Solid) for p in pieces)


def test_cable_clip_topology_dfam_and_3d_c6_kinematics():
    bd = pytest.importorskip("build123d")
    from vibe_cading.geometry import Solid
    from vibe_cading.tools.check_topology import check_solid
    from vibe_cading.tools.dfam_check import run_dfam_check

    clip = CableClip(profile="fdm_standard")
    solid = clip.solid

    # Topology check: single contiguous solid.
    assert check_solid("CableClip", solid, ignore=0) is True
    assert solid.solid_count == 1

    # All 7 DfAM checks pass with strict_grid=True.
    report = run_dfam_check(solid, strict_grid=True)
    assert report["ok"] is True, report
    assert set(report["checks"].keys()) == {
        "topology", "c1", "c2", "c3", "c3b", "c4", "c5",
    }
    assert all(c["ok"] for c in report["checks"].values()), report["checks"]

    # 3D B-Rep C6 kinematic boolean intersections with positive controls:
    # (1) Seated nominal cable cylinder at (0, y_center) -> zero interference.
    cable_seated = Solid.from_native(
        bd.Pos(0.0, clip.y_center, clip.width / 2.0)
        * bd.Cylinder(clip.cable_diameter / 2.0, clip.width + 4.0)
    )
    assert solid.intersect(cable_seated).volume == pytest.approx(0.0, abs=1e-4)

    # (2) Throat-displaced cable positive control at (0, tip_cy) -> positive interference.
    cable_throat = Solid.from_native(
        bd.Pos(0.0, clip.tip_cy, clip.width / 2.0)
        * bd.Cylinder(clip.cable_diameter / 2.0, clip.width + 4.0)
    )
    assert solid.intersect(cable_throat).volume > 0.0

    # (3) Seated M3 SHCS head (Ø5.5 x 3.0 mm) at both ears -> zero interference.
    for sign in (-1.0, 1.0):
        head_seated = Solid.from_native(
            bd.Pos(sign * clip.ear_x, clip.flange_thickness + 1.5, clip.width / 2.0)
            * bd.Rot(90.0, 0.0, 0.0)
            * bd.Cylinder(5.5 / 2.0, 3.0)
        )
        assert solid.intersect(head_seated).volume == pytest.approx(0.0, abs=1e-4)

    # (4) Shifted-inward M3 SHCS head positive control -> positive collision with saddle.
    head_inward = Solid.from_native(
        bd.Pos(clip.r_outer + 1.0, clip.flange_thickness + 1.5, clip.width / 2.0)
        * bd.Rot(90.0, 0.0, 0.0)
        * bd.Cylinder(5.5 / 2.0, 3.0)
    )
    assert solid.intersect(head_inward).volume > 0.0


def test_d4_cross_backend_svg_byte_identity_in_build123d():
    """D4 proof: native build123d box-with-hole matches the CadQuery-generated golden SVG byte-for-byte."""
    bd = pytest.importorskip("build123d")
    from vibe_cading.geometry import Solid

    with bd.BuildPart() as bp:
        bd.Box(20.0, 12.0, 8.0)
        bd.Hole(radius=3.0)

    rendered = Solid.from_native(bp).to_svg("iso_ne").encode("utf-8")
    golden = _GOLDEN_SVG.read_bytes()
    assert rendered == golden


def test_cable_clip_tooling_mcp_and_zero_copy_cross_backend_cuts(tmp_path):
    bd = pytest.importorskip("build123d")
    from vibe_cading.geometry import Solid, import_step
    from vibe_cading.mcp import tools as mcp_tools
    from vibe_cading.mechanical.gears.base import Gear
    from vibe_cading.mechanical.gears.bore import RoundBore
    from vibe_cading.tools.boolean_diff import compare_shapes
    from vibe_cading.tools.section_slicer import slice_solid
    from vibe_cading.tools.surface_diff import compare as compare_surfaces
    from vibe_cading.tools.surface_diff import load_triangles

    clip = CableClip(profile="fdm_standard")
    solid = clip.solid

    # 1. boolean_diff (self-comparison -> 0 residual volume, Jaccard ~1.0)
    step_b = tmp_path / "clip_b.step"
    solid.export_step(step_b)
    diff = compare_shapes(solid, import_step(step_b))
    assert diff["vol_a_minus_b_mm3"] == pytest.approx(0.0, abs=1e-2)
    assert diff["vol_b_minus_a_mm3"] == pytest.approx(0.0, abs=1e-2)
    assert diff["jaccard"] == pytest.approx(1.0, abs=1e-4)

    # 2. surface_diff (self-comparison -> 100% agreement)
    tris_a = load_triangles(str(step_b))
    tris_b = load_triangles("vibe_cading.mechanical.enclosures.cable_clip.CableClip")
    cmp = compare_surfaces(tris_a, tris_b)
    assert cmp.agreement == pytest.approx(100.0, abs=1e-3)

    # 3. section_slicer (horizontal mid-plane Z = 5.0)
    sliced = slice_solid(solid, "Z", [5.0], out_dir=tmp_path, stem="clip", report=True)
    assert len(sliced["slices"]) == 1
    assert sliced["slices"][0]["edge_count"] > 0
    assert Path(sliced["slices"][0]["svg_path"]).exists()
    assert len(sliced["slices"][0]["report"]) > 0

    # 4. All 4 geometry MCP tools on CableClip (zero CadQuery)
    fqn = "vibe_cading.mechanical.enclosures.cable_clip.CableClip"
    compiled = mcp_tools.compile_model(
        {"class_path": fqn, "params": {"profile": "fdm_standard"}, "outputs": ["step", "stl", "svg"]}
    )
    assert compiled["geometry_summary"]["solids"] == 1
    assert {a["format"] for a in compiled["artifacts"]} == {"step", "stl", "svg"}

    inspected = mcp_tools.inspect_model(
        {
            "class_path": fqn,
            "params": {"profile": "fdm_standard"},
            "checks": ["topology", "summary", "holes", "faces", "dfam"],
            "dfam_params": {"strict_grid": True},
        }
    )
    assert inspected["ok"] is True
    assert inspected["dfam"]["ok"] is True

    sectioned = mcp_tools.section_model(
        {"class_path": fqn, "params": {"profile": "fdm_standard"}, "axis": "Z", "positions": [5.0]}
    )
    assert sectioned["slices"][0]["edge_count"] > 0

    inter = mcp_tools.check_interference(
        {
            "model_a": {"class_path": fqn, "params": {"profile": "fdm_standard"}},
            "model_b": {"class_path": fqn, "params": {"profile": "fdm_standard"}, "translate": [0, 0, 50]},
        }
    )
    assert inter["interferes"] is False
    assert inter["intersection_volume_mm3"] == pytest.approx(0.0)

    # 5. Zero-copy cross-backend Solid.cut: CableClip.to_cutter() on STEP-loaded host plate.
    plate_raw = Solid.from_native(
        bd.Pos(0.0, -3.0, clip.width / 2.0) * bd.Box(30.0, 6.0, 12.0)
    )
    plate_step = tmp_path / "host_plate.step"
    plate_raw.export_step(plate_step)
    host_plate = import_step(plate_step)
    drilled = host_plate.cut(clip.to_cutter(profile="fdm_standard"))
    expected_removed = 2.0 * math.pi * (clip.d_hole / 2.0) ** 2 * 6.0
    assert host_plate.volume - drilled.volume == pytest.approx(expected_removed, abs=1e-2)
    assert drilled.solid_count == 1

    # 6. Zero-copy cross-backend Solid.cut: pure-OCP Gear.bore_cutter on build123d cylinder.
    # RoundBore(3.0) discretizes as an inscribed 64-gon, so verify exact polygonal bore volume
    # (within 0.01 mm^3 of the scaled bore cutter volume and 0.5% of the analytical circle).
    blank = Solid.from_native(
        bd.Pos(0.0, 0.0, 5.0) * bd.Cylinder(10.0, 10.0)
    )
    bore = Gear.bore_cutter(RoundBore(3.0), face_width=10.0)
    bored = blank.cut(bore)
    expected_poly_vol = bore.volume * (10.0 / bore.bounding_box().zlen)
    expected_circle_vol = math.pi * (1.5 ** 2) * 10.0
    assert blank.volume - bored.volume == pytest.approx(expected_poly_vol, abs=1e-2)
    assert blank.volume - bored.volume == pytest.approx(expected_circle_vol, rel=5e-3)
    assert bored.solid_count == 1
