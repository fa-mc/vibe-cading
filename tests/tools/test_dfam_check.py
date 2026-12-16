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

"""Positive-control and falsifier tests for :mod:`vibe_cading.tools.dfam_check`.

Covers every positive control specified in
``vibe/skills/dfam-fdm/references/verification.md`` and
``vibe/skills/dfam-fdm/references/stacks/cadquery.md``.
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
import time
from pathlib import Path

import pytest
from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Tool
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepPrimAPI import (
    BRepPrimAPI_MakeBox,
    BRepPrimAPI_MakeCone,
    BRepPrimAPI_MakeCylinder,
    BRepPrimAPI_MakePrism,
)
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS

from vibe_cading.geometry import Solid
from vibe_cading.tools import dfam_check as DC
from vibe_cading.tools.hole_finder import find_cylindrical_features_from_solid

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _box_on_bed(
    lx: float, ly: float, lz: float, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0
) -> Solid:
    return Solid(BRepPrimAPI_MakeBox(lx, ly, lz).Shape()).translate(
        (dx - 0.5 * lx, dy - 0.5 * ly, dz)
    )


def _cyl_on_bed(radius: float, height: float, *, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0) -> Solid:
    ax = gp_Ax2(gp_Pnt(dx, dy, dz), gp_Dir(0.0, 0.0, 1.0))
    return Solid(BRepPrimAPI_MakeCylinder(ax, radius, height).Shape())


def _cone_on_bed(r1: float, r2: float, height: float) -> Solid:
    return Solid(BRepPrimAPI_MakeCone(r1, r2, height).Shape())


def _poly_prism_xy(pts_xy: list[tuple[float, float]], height: float, dz: float = 0.0) -> Solid:
    poly = BRepBuilderAPI_MakePolygon()
    for x, y in pts_xy:
        poly.Add(gp_Pnt(x, y, dz))
    poly.Close()
    face = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
    solid_shape = BRepPrimAPI_MakePrism(face, gp_Vec(0.0, 0.0, height)).Shape()
    return Solid(solid_shape)


def _poly_prism_xz(pts_xz: list[tuple[float, float]], width_y: float) -> Solid:
    y0 = -0.5 * width_y
    poly = BRepBuilderAPI_MakePolygon()
    for x, z in pts_xz:
        poly.Add(gp_Pnt(x, y0, z))
    poly.Close()
    face = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
    solid_shape = BRepPrimAPI_MakePrism(face, gp_Vec(0.0, width_y, 0.0)).Shape()
    return Solid(solid_shape)


def _wedge_prism(angle_from_vertical_deg: float, width: float = 10.0, height: float = 10.0) -> Solid:
    """Build a wedge whose overhanging sloped underside leans *angle* deg from vertical."""
    run = height * math.tan(math.radians(angle_from_vertical_deg))
    pts = [(0.0, 0.0), (0.0, height), (run, height)]
    return _poly_prism_xz(pts, width)


def _fillet_edges(solid: Solid, radius: float, predicate) -> Solid:
    occ = solid.to_ocp()
    maker = BRepFilletAPI_MakeFillet(occ)
    exp = TopExp_Explorer(occ, TopAbs_EDGE)
    added = False
    while exp.More():
        edge = TopoDS.Edge_s(exp.Current())
        bb = Bnd_Box()
        BRepBndLib.AddOptimal_s(edge, bb, False)
        bounds = bb.Get()
        if predicate(bounds):
            maker.Add(radius, edge)
            added = True
        exp.Next()
    assert added, "No matching edges for fillet predicate"
    maker.Build()
    return Solid(maker.Shape())


# --------------------------------------------------------------------------
# C1 — Overhang map
# --------------------------------------------------------------------------

def test_c1_box_and_30deg_wedge_pass_60deg_wedge_fails():
    box = _box_on_bed(10, 10, 10)
    assert DC.check_overhangs(box, max_overhang_deg=45.0)["total_area_mm2"] == pytest.approx(0.0)

    w30 = _wedge_prism(30.0, width=10.0, height=10.0)
    res30 = DC.check_overhangs(w30, max_overhang_deg=45.0)
    assert res30["ok"] is True
    assert res30["non_bridge_area_mm2"] == pytest.approx(0.0)

    w60 = _wedge_prism(60.0, width=10.0, height=10.0)
    res60 = DC.check_overhangs(w60, max_overhang_deg=45.0)
    assert res60["ok"] is False
    # Sloped face length = height / cos(60) = 20 mm; width = 10 mm -> 200 mm2
    assert res60["non_bridge_area_mm2"] == pytest.approx(200.0, rel=1e-3)


def test_c1_slab_on_thin_pier_reports_underside_minus_pier():
    slab = _box_on_bed(10, 10, 2, dz=5.0)
    pier = _box_on_bed(1, 1, 5)
    part = slab.union(pier)
    res = DC.check_overhangs(part, max_overhang_deg=45.0)
    assert res["horizontal_ceiling_area_mm2"] == pytest.approx(99.0, rel=1e-3)


def test_c1_45deg_bed_chamfer_passes_at_45_fails_at_40():
    # 45° bottom chamfered cylinder: bottom cone (r1=4, r2=5, h=1) + upper cylinder (r=5, h=7)
    cone_chamfer = Solid(BRepPrimAPI_MakeCone(4.0, 5.0, 1.0).Shape())
    cyl_body = _cyl_on_bed(5.0, 7.0, dz=1.0)
    cyl = cone_chamfer.union(cyl_body)
    assert DC.check_overhangs(cyl, max_overhang_deg=45.0)["non_bridge_area_mm2"] == pytest.approx(0.0)
    assert DC.check_overhangs(cyl, max_overhang_deg=40.0)["non_bridge_area_mm2"] > 0.0


def _count_ocp_triangles(
    shape,
    tolerance: float,
    *,
    is_relative: bool,
    angular_tolerance: float = 0.1,
) -> int:
    """Mesh *shape* directly with ``BRepMesh_IncrementalMesh`` and sum face triangles."""
    BRepMesh_IncrementalMesh(shape, tolerance, is_relative, angular_tolerance, True)
    total = 0
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = TopoDS.Face_s(exp.Current())
        loc = TopLoc_Location()
        poly = BRep_Tool.Triangulation_s(face, loc)
        if poly is not None:
            total += poly.NbTriangles()
        exp.Next()
    return total


def test_c1_reversed_face_normal_and_is_relative_tessellation_parity():
    # Top face of a bed-resting box is upward (+Z); reversed orientation flips normal to -Z.
    box = _box_on_bed(10.0, 10.0, 5.0)
    top_face = None
    exp = TopExp_Explorer(box.to_ocp(), TopAbs_FACE)
    while exp.More():
        face = TopoDS.Face_s(exp.Current())
        if DC._occ_bbox(face)[2] > 4.9:
            top_face = face
            break
        exp.Next()
    assert top_face is not None
    assert DC._face_normal(top_face)[2] == pytest.approx(1.0)
    reversed_face = TopoDS.Face_s(top_face.Reversed())
    assert DC._face_normal(reversed_face)[2] == pytest.approx(-1.0)

    # Non-tautological falsifier for isRelative=True on curved pure-OCP cylinders:
    # use fresh TopoDS_Shape instances per call (BRepMesh caches triangulation on
    # the shape) across regimes where isRelative=True and isRelative=False diverge.
    for tol, ang_tol in ((0.05, 0.5), (0.001, 0.1)):
        _, t_solid = Solid(BRepPrimAPI_MakeCylinder(10.0, 20.0).Shape()).tessellate(
            tol, angular_tolerance=ang_tol
        )
        n_rel = _count_ocp_triangles(
            BRepPrimAPI_MakeCylinder(10.0, 20.0).Shape(),
            tol,
            is_relative=True,
            angular_tolerance=ang_tol,
        )
        n_abs = _count_ocp_triangles(
            BRepPrimAPI_MakeCylinder(10.0, 20.0).Shape(),
            tol,
            is_relative=False,
            angular_tolerance=ang_tol,
        )
        assert n_rel != n_abs, f"Regime tol={tol}, ang={ang_tol} failed to distinguish isRelative"
        assert len(t_solid) == n_rel
        assert len(t_solid) != n_abs


# --------------------------------------------------------------------------
# C2 — Bridge spans
# --------------------------------------------------------------------------

def test_c2_deck_on_two_piers_span_20_fails_span_5_passes():
    # 20 x 5 deck supported only at its two 2 mm ends -> span 20 mm
    deck = _box_on_bed(24, 5, 2, dz=5.0)
    pier_l = _box_on_bed(2, 5, 5, dx=-11.0)
    pier_r = _box_on_bed(2, 5, 5, dx=11.0)
    bad_bridge = deck.union(pier_l).union(pier_r)
    res_bad = DC.check_bridges(bad_bridge, max_bridge_mm=10.0)
    assert res_bad["ok"] is False
    assert res_bad["ceilings"][0]["reason"] == "span_exceeds_limit"
    assert res_bad["ceilings"][0]["span_mm"] == pytest.approx(20.0, abs=0.05)

    # Same 20 x 5 deck supported along its two 20 mm sides -> span 5 mm
    deck2 = _box_on_bed(20, 9, 2, dz=5.0)
    side_a = _box_on_bed(20, 2, 5, dy=-3.5)
    side_b = _box_on_bed(20, 2, 5, dy=3.5)
    good_bridge = deck2.union(side_a).union(side_b)
    res_good = DC.check_bridges(good_bridge, max_bridge_mm=10.0)
    assert res_good["ok"] is True
    assert res_good["ceilings"][0]["span_mm"] == pytest.approx(5.0, abs=0.05)


def test_c2_cantilever_fails():
    wall = _box_on_bed(4, 10, 8, dx=-2.0)
    shelf = _box_on_bed(6, 10, 2, dx=3.0, dz=6.0)
    part = wall.union(shelf)
    res = DC.check_bridges(part, max_bridge_mm=10.0)
    assert res["ok"] is False
    assert res["ceilings"][0]["reason"] == "unsupported_cantilever"


def test_c2_counterbore_opening_down_fails_and_sacrificial_membrane_passes():
    # Counterbore opening toward Z=0 bed -> annular ceiling step has innerWire -> fails
    block = (
        _box_on_bed(20, 20, 10)
        .cut(_cyl_on_bed(6.5 / 2.0, 3.0))
        .cut(_cyl_on_bed(3.4 / 2.0, 10.0))
    )
    res_bad = DC.check_bridges(block, max_bridge_mm=10.0)
    assert res_bad["ok"] is False
    assert res_bad["ceilings"][0]["reason"] == "interior_free_edge"

    # Add 0.2 mm sacrificial membrane disc (Ø6.5 at Z=3.0..3.2) -> bridges cleanly!
    membrane = _cyl_on_bed(6.5 / 2.0, 0.2, dz=3.0)
    fixed = block.union(membrane)
    res_good = DC.check_bridges(fixed, max_bridge_mm=10.0)
    assert res_good["ok"] is True


# --------------------------------------------------------------------------
# C3 — Minimum wall / pin / floor thickness
# --------------------------------------------------------------------------

def test_c3_positive_controls():
    e, h = 0.45, 0.2

    # Clean 10 mm cube -> passes
    cube = _box_on_bed(10, 10, 10)
    assert DC.check_wall_thickness(cube, e=e, h=h)["ok"] is True

    # 0.3 mm fin protruding 6 mm -> fails as wall
    fin_part = cube.union(_box_on_bed(6.0, 0.3, 6.0, dx=8.0, dy=0.0, dz=0.0))
    res_fin = DC.check_wall_thickness(fin_part, e=e, h=h)
    assert res_fin["ok"] is False
    assert res_fin["min_by_kind"]["wall"] == pytest.approx(0.3, abs=0.02)

    # Plate with a 2.1*e wall (passes) and a 2.5*e square pin (fails)
    plate = _box_on_bed(20, 20, 2)
    ok_wall = _box_on_bed(2.1 * e, 10.0, 5.0, dx=-5.0, dz=2.0)
    bad_pin = _box_on_bed(2.5 * e, 2.5 * e, 5.0, dx=5.0, dz=2.0)
    res_wp = DC.check_wall_thickness(plate.union(ok_wall).union(bad_pin), e=e, h=h)
    assert res_wp["ok"] is False
    assert any(v["kind"] == "pin" for v in res_wp["violations"])
    assert not any(v["kind"] == "wall" for v in res_wp["violations"])

    # Tapering rib from 3.0 mm to 0.6 mm tip over 6 mm
    rib = _poly_prism_xy([(-1.5, 0.0), (1.5, 0.0), (0.3, 6.0), (-0.3, 6.0)], 5.0)
    res_rib = DC.check_wall_thickness(rib, e=e, h=h)
    assert res_rib["ok"] is False
    assert res_rib["min_by_kind"]["wall"] < 2.0 * e

    # 3-layer floor (0.6 mm < 4*0.2 = 0.8) fails; 4-layer floor (0.8 mm) passes
    cup_3 = _box_on_bed(12, 12, 5).cut(_box_on_bed(8, 8, 5, dz=0.6))
    assert DC.check_wall_thickness(cup_3, e=e, h=h)["ok"] is False
    cup_4 = _box_on_bed(12, 12, 5).cut(_box_on_bed(8, 8, 5, dz=0.8))
    assert DC.check_wall_thickness(cup_4, e=e, h=h)["ok"] is True

    # Twin 0.5 mm walls separated by 0.1 mm gap -> both detected at ~0.5 mm
    twin = _box_on_bed(0.5, 6.0, 5.0, dx=-0.3).union(_box_on_bed(0.5, 6.0, 5.0, dx=0.3))
    res_twin = DC.check_wall_thickness(twin, e=e, h=h)
    assert res_twin["ok"] is False
    assert res_twin["min_by_kind"]["wall"] == pytest.approx(0.5, abs=0.02)


# --------------------------------------------------------------------------
# C3b — Small holes
# --------------------------------------------------------------------------

def test_c3b_small_holes():
    small = _box_on_bed(10, 10, 5).cut(_cyl_on_bed(0.5, 5.0))
    res_bad = DC.check_small_holes(small, nozzle=0.4)
    assert res_bad["ok"] is False
    assert res_bad["flagged_count"] == 1

    good = _box_on_bed(10, 10, 5).cut(_cyl_on_bed(1.0, 5.0))
    res_good = DC.check_small_holes(good, nozzle=0.4)
    assert res_good["ok"] is True


# --------------------------------------------------------------------------
# C4 — Layer grid
# --------------------------------------------------------------------------

def test_c4_layer_grid():
    off_step = _box_on_bed(10, 10, 1.1)
    res_bad = DC.check_layer_grid(off_step, h=0.2)
    assert res_bad["ok"] is False
    assert 1.1 in res_bad["off_grid_heights_mm"]

    on_step = _box_on_bed(10, 10, 1.2)
    res_good = DC.check_layer_grid(on_step, h=0.2)
    assert res_good["ok"] is True


# --------------------------------------------------------------------------
# C5 — Floating islands
# --------------------------------------------------------------------------

def test_c5_floating_islands():
    base = _box_on_bed(10, 10, 5)
    hovering_low = _box_on_bed(3, 3, 2, dx=12, dz=0.1)
    hovering_high = _box_on_bed(3, 3, 2, dx=12, dz=3.0)

    assert DC.check_floating_islands(base, h=0.2)["ok"] is True
    res_low = DC.check_floating_islands(Solid.compound((base, hovering_low)), h=0.2)
    assert res_low["ok"] is False
    assert len(res_low["islands_z"]) >= 1

    res_high = DC.check_floating_islands(Solid.compound((base, hovering_high)), h=0.2)
    assert res_high["ok"] is False

    # Legal bridge deck on two piers has no floating islands
    deck = _box_on_bed(14, 5, 2, dz=3.0)
    p1 = _box_on_bed(2, 5, 3, dx=-6.0)
    p2 = _box_on_bed(2, 5, 3, dx=6.0)
    assert DC.check_floating_islands(deck.union(p1).union(p2), h=0.2)["ok"] is True


# --------------------------------------------------------------------------
# CLI (--help speed, --json pass/fail exit codes)
# --------------------------------------------------------------------------

def test_cli_help_is_fast():
    t0 = time.monotonic()
    proc = subprocess.run(
        [sys.executable, "vibe_cading/tools/dfam_check.py", "--help"],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
    )
    elapsed = time.monotonic() - t0
    assert proc.returncode == 0
    assert "--max-overhang" in proc.stdout
    assert elapsed < 3.0


def test_cli_json_pass_and_fail(tmp_path):
    # Clean box STEP -> exit 0
    ok_step = tmp_path / "ok.step"
    _box_on_bed(10, 10, 10).export_step(ok_step)
    proc_ok = subprocess.run(
        [sys.executable, "vibe_cading/tools/dfam_check.py", str(ok_step), "--json"],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert proc_ok.returncode == 0
    payload_ok = json.loads(proc_ok.stdout)
    assert payload_ok["ok"] is True

    # Cantilever STEP -> exit 1
    bad = _box_on_bed(4, 10, 8, dx=-2.0).union(_box_on_bed(12, 10, 2, dx=6.0, dz=6.0))
    bad_step = tmp_path / "bad.step"
    bad.export_step(bad_step)
    proc_bad = subprocess.run(
        [sys.executable, "vibe_cading/tools/dfam_check.py", str(bad_step), "--json"],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert proc_bad.returncode == 1
    payload_bad = json.loads(proc_bad.stdout)
    assert payload_bad["ok"] is False
    assert payload_bad["checks"]["c2"]["ok"] is False


# --------------------------------------------------------------------------
# Pure-OCP hole_finder, bridges, C3/C4/C5, and CLI error positive controls
# --------------------------------------------------------------------------

def test_c3b_hole_finder_pure_ocp_controls():
    # 1. Protruding Ø1.0 boss -> NOT classified as hole (negative control)
    boss_part = _box_on_bed(10, 10, 2).union(_cyl_on_bed(0.5, 4.0, dz=2.0))
    res_boss = DC.check_small_holes(boss_part, nozzle=0.4)
    assert res_boss["ok"] is True
    assert res_boss["hole_count"] == 0

    # 2. Concave 90-degree r=0.5 (Ø1.0) internal vertical fillet -> skipped by min_arc_deg=175
    l_block = _poly_prism_xy(
        [(0.0, 0.0), (10.0, 0.0), (10.0, 4.0), (4.0, 4.0), (4.0, 10.0), (0.0, 10.0)],
        5.0,
    )
    inner_only = _fillet_edges(
        l_block,
        0.5,
        lambda b: abs(b[0] - 4.0) < 1e-4
        and abs(b[3] - 4.0) < 1e-4
        and abs(b[1] - 4.0) < 1e-4
        and abs(b[4] - 4.0) < 1e-4,
    )
    assert DC.check_small_holes(inner_only, nozzle=0.4)["ok"] is True
    assert DC.check_small_holes(inner_only, nozzle=0.4)["hole_count"] == 0

    # 3. Split 180+180 deg cylinder halves combined in a compound -> kept by min_arc_deg=175
    plate_with_hole = _box_on_bed(10, 10, 5).cut(_cyl_on_bed(0.5, 5.0))
    half_l = plate_with_hole.intersect(_box_on_bed(5, 10, 5, dx=-2.5))
    half_r = plate_with_hole.intersect(_box_on_bed(5, 10, 5, dx=2.5))
    split_compound = Solid.compound((half_l, half_r))
    split_feats = find_cylindrical_features_from_solid(
        split_compound, min_area=0.1, min_arc_deg=175.0
    )
    split_holes = [f for f in split_feats if f["feature_type"] == "hole"]
    assert len(split_holes) == 1
    assert split_holes[0]["diameter"] == pytest.approx(1.0, abs=0.05)


def test_c1_bed_fillet_pure_ocp():
    # Bed fillet violates C1 whereas bed chamfer passed above
    filleted_box = _fillet_edges(
        _box_on_bed(10, 10, 8),
        1.0,
        lambda b: abs(b[2]) < 1e-6 and abs(b[5]) < 1e-6,
    )
    res_fillet = DC.check_overhangs(filleted_box, max_overhang_deg=45.0)
    assert res_fillet["ok"] is False
    assert res_fillet["non_bridge_area_mm2"] > 0.0


def test_c2_enclosed_corbel_balcony_and_alcove():
    # 1. Enclosed 9x4 roof (max_bridge=10): full sweep picks true 4.0 mm minimum span
    roof_pass = _box_on_bed(15, 10, 8).cut(_box_on_bed(9, 4, 6))
    res_roof_pass = DC.check_bridges(roof_pass, max_bridge_mm=10.0)
    assert res_roof_pass["ok"] is True
    assert res_roof_pass["ceilings"][0]["span_mm"] == pytest.approx(4.0, abs=0.25)

    # 2. Enclosed 20x15 roof (max_bridge=10): fails with minimum crossing span ~15.0 mm
    roof_fail = _box_on_bed(26, 21, 8).cut(_box_on_bed(20, 15, 6))
    res_roof_fail = DC.check_bridges(roof_fail, max_bridge_mm=10.0)
    assert res_roof_fail["ok"] is False
    assert res_roof_fail["ceilings"][0]["reason"] == "span_exceeds_limit"
    assert res_roof_fail["ceilings"][0]["span_mm"] == pytest.approx(15.0, abs=0.25)

    # 3. 45-degree corbel-supported bridge (corbel narrows cavity from ±3 at z=4 to ±2 at z=5)
    arch_profile = [
        (-5.0, 0.0), (5.0, 0.0), (5.0, 7.0), (-5.0, 7.0),
    ]
    cut_profile = [
        (-3.0, 0.0), (3.0, 0.0), (3.0, 4.0), (2.0, 5.0), (-2.0, 5.0), (-3.0, 4.0),
    ]
    corbel_bridge = _poly_prism_xz(arch_profile, 12.0).cut(_poly_prism_xz(cut_profile, 12.0))
    res_corbel = DC.check_bridges(corbel_bridge, max_bridge_mm=10.0)
    assert res_corbel["ok"] is True
    assert res_corbel["ceilings"][0]["span_mm"] == pytest.approx(4.0, abs=0.1)

    # 4. Corner balcony (2 orthogonal free edges) -> free_edge_blocks_strands
    l_walls = _box_on_bed(2, 8, 5, dx=-3.0).union(_box_on_bed(8, 2, 5, dy=-3.0))
    balcony = l_walls.union(_box_on_bed(8, 8, 2, dz=5.0))
    res_balcony = DC.check_bridges(balcony, max_bridge_mm=10.0)
    assert res_balcony["ok"] is False
    assert res_balcony["ceilings"][0]["reason"] == "free_edge_blocks_strands"

    # 5. Open-front 3-wall alcove (1 free edge, supported left & right 6 mm apart) -> passes
    alcove = _box_on_bed(10, 8, 7).cut(_box_on_bed(6, 7, 5, dy=0.5))
    res_alcove = DC.check_bridges(alcove, max_bridge_mm=10.0)
    assert res_alcove["ok"] is True
    assert res_alcove["ceilings"][0]["span_mm"] == pytest.approx(6.0, abs=0.1)


def test_c3_round_pin_and_c4_c5_topo_rotate_and_validation():
    # C3 round Ø1.0 pin (< 3*0.45 = 1.35)
    round_pin = _box_on_bed(10, 10, 2).union(_cyl_on_bed(0.5, 5.0, dz=2.0))
    res_pin = DC.check_wall_thickness(round_pin, e=0.45, h=0.2)
    assert res_pin["ok"] is False
    assert any(v["kind"] == "pin" for v in res_pin["violations"])

    # C4 first_layer_height=0.3 + strict_grid gating
    assert DC.check_layer_grid(_box_on_bed(10, 10, 0.5), h=0.2, h0=0.3)["ok"] is True
    off_04 = _box_on_bed(10, 10, 0.4)
    assert DC.check_layer_grid(off_04, h=0.2, h0=0.3)["ok"] is False
    strict_res = DC.run_dfam_check(
        off_04, layer_height=0.2, first_layer_height=0.3, checks=["c4"], strict_grid=True
    )
    assert strict_res["ok"] is False

    # C5 empty-slab vertical gap
    stacked_gap = Solid.compound((_box_on_bed(10, 10, 2), _box_on_bed(6, 6, 2, dz=2.5)))
    assert DC.check_floating_islands(stacked_gap, h=0.2)["ok"] is False

    # Topology expected_solids
    two_boxes = Solid.compound((_box_on_bed(5, 5, 5, dx=-6), _box_on_bed(5, 5, 5, dx=6)))
    assert DC.run_dfam_check(two_boxes, checks=["topology"], expected_solids=2)["ok"] is True
    assert DC.run_dfam_check(two_boxes, checks=["topology"], expected_solids=1)["ok"] is False

    # rotate_xyz + bed_shift_z_mm exact calculation (Y in [5, 13] -> +90 around X gives zmin=5 -> shift=-5)
    shifted = _box_on_bed(10, 8, 6, dy=9.0, dz=10.0)
    rot_res = DC.run_dfam_check(shifted, checks=["topology"], rotate_xyz=(90.0, 0.0, 0.0))
    assert rot_res["bbox_print_frame"]["zmin"] == pytest.approx(0.0, abs=1e-4)
    assert rot_res["parameters"]["bed_shift_z_mm"] == pytest.approx(-5.0, abs=1e-4)

    # Positive / range validation errors
    box = _box_on_bed(10, 10, 10)
    for bad_kwargs in (
        {"nozzle": 0.0},
        {"max_overhang_deg": 90.0},
        {"max_overhang_deg": 0.0},
        {"max_bridge_mm": -1.0},
        {"layer_height": 0.0},
        {"expected_solids": 0},
        {"expected_solids": True},
    ):
        with pytest.raises(ValueError):
            DC.run_dfam_check(box, checks=["topology"], **bad_kwargs)


def test_c5_cone_tip_and_cli_error(tmp_path):
    # C5 cone/pyramid tip slivers above a layer boundary must not report false islands
    for h_cone in (2.000001, 2.0005):
        cone = _cone_on_bed(2.0, 0.0, h_cone)
        res_cone = DC.check_floating_islands(cone, h=0.2)
        assert res_cone["ok"] is True
        assert res_cone["islands_z"] == []

    # CLI missing STEP prints error message to stderr and exits 1 without traceback
    proc_err = subprocess.run(
        [sys.executable, "vibe_cading/tools/dfam_check.py", str(tmp_path / "missing.step")],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert proc_err.returncode == 1
    assert "error:" in proc_err.stderr
    assert "Traceback" not in proc_err.stderr


def test_dfam_cadquery_models():
    cq = pytest.importorskip("cadquery")
    from vibe_cading.lego.technic_beam import LegoTechnicBeam
    from vibe_cading.mechanical.holes import ClearanceHole, TeardropHole

    # Direct CadQuery tessellation parity on curved cylinders (including regimes
    # where isRelative=True differs from isRelative=False).
    for tol, ang_tol in ((0.05, 0.1), (0.05, 0.5), (0.001, 0.1)):
        _, t_solid = Solid.from_native(BRepPrimAPI_MakeCylinder(10.0, 20.0).Shape()).tessellate(
            tol, angular_tolerance=ang_tol
        )
        _, t_cq = cq.Shape(BRepPrimAPI_MakeCylinder(10.0, 20.0).Shape()).tessellate(
            tol, angularTolerance=ang_tol
        )
        assert len(t_solid) == len(t_cq)

    block = _box_on_bed(20, 20, 20)
    td_cutter = TeardropHole(diameter=6.0, depth=20.0).to_cutter().rotate("X", 90).translate((0, 0, 10))
    rd_cutter = ClearanceHole(diameter=6.0, depth=20.0).to_cutter().rotate("X", 90).translate((0, 0, 10))
    assert DC.check_overhangs(block.cut(td_cutter), max_overhang_deg=45.0)["non_bridge_area_mm2"] == pytest.approx(0.0, abs=1e-4)
    assert DC.check_overhangs(block.cut(rd_cutter), max_overhang_deg=45.0)["non_bridge_area_mm2"] > 10.0

    # TeardropHole(angle=30 vs 60)
    td_pass = TeardropHole(diameter=6.0, depth=20.0, angle=30.0).to_cutter().rotate("X", 90).translate((0, 0, 10))
    td_fail = TeardropHole(diameter=6.0, depth=20.0, angle=60.0).to_cutter().rotate("X", 90).translate((0, 0, 10))
    assert DC.check_overhangs(block.cut(td_pass), max_overhang_deg=45.0)["non_bridge_area_mm2"] == pytest.approx(0.0, abs=1e-4)
    res_fail = DC.check_overhangs(block.cut(td_fail), max_overhang_deg=45.0)
    assert res_fail["ok"] is False
    assert res_fail["non_bridge_area_mm2"] > 5.0

    # TeardropHole rejects boolean angle
    with pytest.raises(ValueError):
        TeardropHole(diameter=5.0, depth=10.0, angle=True)

    # LegoTechnicBeam(3): 3 pin bores + 3 coaxial counterbore pairs = 6 hole groups
    beam = LegoTechnicBeam(length_in_studs=3).solid
    assert isinstance(beam, Solid)
    res_beam = DC.check_small_holes(beam, nozzle=0.4)
    assert res_beam["ok"] is True
    assert res_beam["flagged_count"] == 0
    assert res_beam["hole_count"] == 6
    features_beam = find_cylindrical_features_from_solid(beam)
    end_caps = [f for f in features_beam if abs(f["diameter"] - 7.8) < 0.3]
    assert len(end_caps) == 2
    assert all(f["feature_type"] == "boss" for f in end_caps)

    # ClearanceHole(Ø0.8) cut -> flagged by C3b
    cut_hole = _box_on_bed(10, 10, 5).cut(
        ClearanceHole(diameter=0.8, depth=5.0).to_cutter().translate((0, 0, 5))
    )
    assert DC.check_small_holes(cut_hole, nozzle=0.4)["ok"] is False

    # Sketch.extrude() left-handed Ø1.0 hole
    sk_hole = Solid.from_native(
        cq.Workplane("XY").sketch().rect(10.0, 10.0).circle(0.5, mode="s").finalize().extrude(5.0)
    )
    res_sk = DC.check_small_holes(sk_hole, nozzle=0.4)
    assert res_sk["ok"] is False
    assert res_sk["flagged_count"] == 1
