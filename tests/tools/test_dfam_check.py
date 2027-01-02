# SPDX-License-Identifier: Apache-2.0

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


def test_dfam_build123d_models():
    pytest.importorskip("build123d")
    from vibe_cading.lego.technic_beam import LegoTechnicBeam
    from vibe_cading.mechanical.holes import ClearanceHole, TeardropHole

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


@pytest.mark.cadquery_vtk
def test_dfam_cadquery_interop_parity():
    cq = pytest.importorskip("cadquery")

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

    # Sketch.extrude() left-handed Ø1.0 hole
    sk_hole = Solid.from_native(
        cq.Workplane("XY").sketch().rect(10.0, 10.0).circle(0.5, mode="s").finalize().extrude(5.0)
    )
    res_sk = DC.check_small_holes(sk_hole, nozzle=0.4)
    assert res_sk["ok"] is False
    assert res_sk["flagged_count"] == 1


# --------------------------------------------------------------------------
# Acceleration equivalence, analytic/non-analytic surface & C5 edge controls
# --------------------------------------------------------------------------

def _brute_force_c3_oracle(
    solid: Solid,
    *,
    e: float = 0.45,
    h: float = 0.2,
    spacing: float | None = None,
    tol: float = 0.02,
) -> dict:
    """Reference single-ray IntCurvesFace_ShapeIntersector oracle for C3 equivalence."""
    from OCP.gp import gp_Dir, gp_Lin, gp_Pnt
    from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
    from OCP.IntCurveSurface import IntCurveSurface_In, IntCurveSurface_Out

    spacing = e if spacing is None else spacing
    threshold, pin_limit = max(3.0 * e, 4.0 * h), 3.0 * e
    ray = IntCurvesFace_ShapeIntersector()
    ray.Load(solid.to_ocp(), 1e-6)
    verts, tris = solid.tessellate(tol)
    min_by_kind: dict[str, float | None] = {"wall": None, "pin": None, "floor": None}
    fail_count = 0

    for a, b, c in tris:
        pa, pb, pc = verts[a], verts[b], verts[c]
        ab = (pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2])
        ac = (pc[0] - pa[0], pc[1] - pa[1], pc[2] - pa[2])
        n = (
            ab[1] * ac[2] - ab[2] * ac[1],
            ab[2] * ac[0] - ab[0] * ac[2],
            ab[0] * ac[1] - ab[1] * ac[0],
        )
        nlen = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2)
        if nlen == 0.0:
            continue
        n = (n[0] / nlen, n[1] / nlen, n[2] / nlen)
        pa, pb, pc = max(
            ((pa, pb, pc), (pb, pc, pa), (pc, pa, pb)),
            key=lambda t: math.sqrt(
                (t[1][0] - t[0][0]) ** 2
                + (t[1][1] - t[0][1]) ** 2
                + (t[1][2] - t[0][2]) ** 2
            ),
        )
        ab = (pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2])
        ac = (pc[0] - pa[0], pc[1] - pa[1], pc[2] - pa[2])
        seg_len = math.sqrt(ab[0] ** 2 + ab[1] ** 2 + ab[2] ** 2)
        e1 = (ab[0] / seg_len, ab[1] / seg_len, ab[2] / seg_len)
        e2 = (
            n[1] * e1[2] - n[2] * e1[1],
            n[2] * e1[0] - n[0] * e1[2],
            n[0] * e1[1] - n[1] * e1[0],
        )
        cx = ac[0] * e1[0] + ac[1] * e1[1] + ac[2] * e1[2]
        cy = ac[0] * e2[0] + ac[1] * e2[1] + ac[2] * e2[2]
        if cy <= 0:
            continue
        ny = max(1, math.ceil(cy / spacing))
        for j in range(ny):
            t_y = (j + 0.5) / ny
            x0, x1 = t_y * cx, seg_len + t_y * (cx - seg_len)
            nx = max(1, math.ceil((x1 - x0) / spacing))
            for i in range(nx):
                x = x0 + (x1 - x0) * (i + 0.5) / nx
                p = (
                    pa[0] + e1[0] * x + e2[0] * t_y * cy,
                    pa[1] + e1[1] * x + e2[1] * t_y * cy,
                    pa[2] + e1[2] * x + e2[2] * t_y * cy,
                )
                d = (-n[0], -n[1], -n[2])
                ray.Perform(
                    gp_Lin(gp_Pnt(*p), gp_Dir(*d)),
                    -tol - 1e-3,
                    threshold + tol + 1e-3,
                )
                pts = [
                    (ray.WParameter(k), ray.Transition(k))
                    for k in range(1, ray.NbPnt() + 1)
                ]
                ins = [w for w, tr in pts if tr == IntCurveSurface_In and abs(w) <= tol + 1e-3]
                if not ins:
                    continue
                t_in = min(ins, key=abs)
                outs = [w for w, tr in pts if tr == IntCurveSurface_Out and w > t_in + 1e-5]
                if not outs:
                    continue
                t_out = min(outs)
                t = t_out - t_in
                if t >= threshold:
                    continue
                if abs(n[2]) > 0.9:
                    kind = "floor"
                    limit_k = 4.0 * h - 1e-6
                else:
                    ax, ay = n[1], -n[0]
                    alen = math.hypot(ax, ay)
                    ax, ay = (ax / alen, ay / alen) if alen > 0 else (ax, ay)
                    mw = 0.5 * (t_in + t_out)
                    ray.Perform(
                        gp_Lin(gp_Pnt(p[0] + d[0] * mw, p[1] + d[1] * mw, p[2] + d[2] * mw), gp_Dir(ax, ay, 0.0)),
                        -pin_limit,
                        pin_limit,
                    )
                    w_pos, w_neg = pin_limit, -pin_limit
                    for k in range(1, ray.NbPnt() + 1):
                        w, tr = ray.WParameter(k), ray.Transition(k)
                        if w > 1e-5 and tr == IntCurveSurface_Out and w < w_pos:
                            w_pos = w
                        elif w < -1e-5 and tr == IntCurveSurface_In and w > w_neg:
                            w_neg = w
                    if (w_pos - w_neg) < pin_limit:
                        kind = "pin"
                        limit_k = 3.0 * e - 1e-6
                    else:
                        kind = "wall"
                        limit_k = 2.0 * e - 1e-6
                prev = min_by_kind[kind]
                if prev is None or t < prev:
                    min_by_kind[kind] = round(t, 4)
                if t < limit_k:
                    fail_count += 1
    return {"ok": fail_count == 0, "fail_count": fail_count, "min_by_kind": min_by_kind}


def test_plane_normal_fast_path_matches_brep_gprop():
    from OCP.BRepGProp import BRepGProp_Face
    from OCP.BRepTools import BRepTools

    shapes = [
        _box_on_bed(10, 8, 6),
        _box_on_bed(10, 8, 6).mirror("YZ"),
        _box_on_bed(10, 8, 6).mirror("XY"),
        _wedge_prism(35.0, width=8.0, height=6.0),
        _wedge_prism(60.0, width=8.0, height=6.0).mirror("XZ"),
    ]
    checked = 0
    for solid in shapes:
        for f in DC._iter_faces(solid.to_ocp()):
            gt, ad = DC._face_geom_type(f)
            if gt != "PLANE":
                continue
            for ff in (f, TopoDS.Face_s(f.Reversed())):
                u0, u1, v0, v1 = BRepTools.UVBounds_s(ff)
                pt = gp_Pnt()
                vn = gp_Vec()
                BRepGProp_Face(ff).Normal(0.5 * (u0 + u1), 0.5 * (v0 + v1), pt, vn)
                mag = math.sqrt(vn.X() ** 2 + vn.Y() ** 2 + vn.Z() ** 2)
                ref = (vn.X() / mag, vn.Y() / mag, vn.Z() / mag)
                fast = DC._face_normal(ff)
                assert fast == pytest.approx(ref, abs=1e-9)
                checked += 1
    assert checked >= 50


def test_c3_equivalence_across_analytic_and_non_analytic_surfaces():
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeSphere, BRepPrimAPI_MakeTorus
    from OCP.Geom import Geom_BSplineCurve
    from OCP.GeomAPI import GeomAPI_PointsToBSpline
    from OCP.TColgp import TColgp_Array1OfPnt
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire

    # 1. Cone (thin frustum wall) + Cylinder (pin & hole)
    cone_shell = _cone_on_bed(4.0, 2.5, 5.0).cut(_cone_on_bed(3.4, 1.9, 5.0))
    # 2. Sphere (small Ø1.0 sphere -> thin < 3e pin/wall)
    small_sphere = Solid(BRepPrimAPI_MakeSphere(gp_Pnt(0.0, 0.0, 0.5), 0.5).Shape())
    # 3. Torus (_SURF_OTHER path: thin tube radius 0.35 mm -> Ø0.70 < 2e)
    thin_torus = Solid(BRepPrimAPI_MakeTorus(gp_Ax2(gp_Pnt(0, 0, 1.0), gp_Dir(0, 0, 1)), 4.0, 0.35).Shape())
    # 4. BSpline extruded pin (_SURF_OTHER pin classification regression guard:
    #    ellipse-like closed B-spline cross-section ~1.1 x 1.0 mm < 3e=1.35 mm
    #    must be classified as 'pin', never short-circuited to 'wall'!)
    n_pts = 12
    arr = TColgp_Array1OfPnt(1, n_pts + 1)
    for k in range(n_pts + 1):
        ang = 2.0 * math.pi * (k % n_pts) / n_pts
        arr.SetValue(k + 1, gp_Pnt(0.55 * math.cos(ang), 0.50 * math.sin(ang), 2.0))
    bs_curve: Geom_BSplineCurve = GeomAPI_PointsToBSpline(arr).Curve()
    bs_edge = BRepBuilderAPI_MakeEdge(bs_curve).Edge()
    bs_wire = BRepBuilderAPI_MakeWire(bs_edge).Wire()
    bs_face = BRepBuilderAPI_MakeFace(bs_wire, True).Face()
    bs_pin = _box_on_bed(8.0, 8.0, 2.0).union(
        Solid(BRepPrimAPI_MakePrism(bs_face, gp_Vec(0.0, 0.0, 4.0)).Shape())
    )
    # 5. Thin tilted torus + sphere boolean (exercises _SURF_OTHER non-analytic faces & area health check)
    tilted_tor_sph = Solid(
        BRepPrimAPI_MakeTorus(gp_Ax2(gp_Pnt(0.0, 0.0, 3.0), gp_Dir(0.5, 0.2, 0.84)), 2.5, 0.4).Shape()
    ).union(Solid(BRepPrimAPI_MakeSphere(gp_Pnt(2.0, 0.3, 2.5), 1.2).Shape()))
    tilted_tor_sph = tilted_tor_sph.translate((0.0, 0.0, -DC.exact_bbox(tilted_tor_sph)[2]))

    # 6. High-face-count (> 256 planar faces) 150-gon prism with thin wall (exercises pl_bvh path)
    n_sides = 150
    outer_pts = [
        (6.0 * math.cos(2.0 * math.pi * k / n_sides), 6.0 * math.sin(2.0 * math.pi * k / n_sides))
        for k in range(n_sides)
    ]
    inner_pts = [
        (5.4 * math.cos(2.0 * math.pi * k / n_sides), 5.4 * math.sin(2.0 * math.pi * k / n_sides))
        for k in range(n_sides)
    ]
    many_plane_ring = _poly_prism_xy(outer_pts, 4.0).cut(_poly_prism_xy(inner_pts, 4.0))
    assert len(DC._iter_faces(many_plane_ring.to_ocp())) > 256

    for label, solid, sp, t_val in (
        ("cone_shell", cone_shell, 0.6, 0.02),
        ("small_sphere", small_sphere, 0.45, 0.02),
        ("thin_torus", thin_torus, 0.6, 0.02),
        ("bspline_pin", bs_pin, 0.45, 0.02),
        ("tilted_tor_sph", tilted_tor_sph, 1.5, 0.05),
        ("many_plane_ring", many_plane_ring, 0.6, 0.02),
    ):
        oracle = _brute_force_c3_oracle(solid, e=0.45, h=0.2, spacing=sp, tol=t_val)
        actual = DC.check_wall_thickness(solid, e=0.45, h=0.2, spacing=sp, tol=t_val)
        assert actual["ok"] == oracle["ok"], f"{label}: ok mismatch"
        assert actual["fail_count"] == oracle["fail_count"], (
            f"{label}: fail_count {actual['fail_count']} != {oracle['fail_count']}"
        )
        assert actual["min_by_kind"] == oracle["min_by_kind"], (
            f"{label}: min_by_kind {actual['min_by_kind']} != {oracle['min_by_kind']}"
        )

    # Positive assertion on BSpline pin classification
    bs_res = DC.check_wall_thickness(bs_pin, e=0.45, h=0.2)
    assert bs_res["ok"] is False
    assert any(v["kind"] == "pin" for v in bs_res["violations"])


def test_c5_accelerated_edge_cases_and_positive_controls():
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeSphere

    base = _box_on_bed(10, 10, 5)

    # 1. Monolithic hanging lug (stalactite below overhang) at on-grid z=3.0 and mid-layer z=3.15
    lug_on_grid = (
        _box_on_bed(4, 4, 8)
        .union(_box_on_bed(10, 4, 2, dx=3.0, dz=6.0))
        .union(_box_on_bed(3, 4, 3.0, dx=6.5, dz=3.0))
    )
    assert lug_on_grid.solid_count == 1
    res_lug = DC.check_floating_islands(lug_on_grid, h=0.2)
    assert res_lug["ok"] is False
    assert 3.0 in res_lug["islands_z"]

    lug_mid_layer = (
        _box_on_bed(4, 4, 8)
        .union(_box_on_bed(10, 4, 2, dx=3.0, dz=6.0))
        .union(_box_on_bed(3, 4, 2.85, dx=6.5, dz=3.15))
    )
    assert lug_mid_layer.solid_count == 1
    res_lug_mid = DC.check_floating_islands(lug_mid_layer, h=0.2)
    assert res_lug_mid["ok"] is False
    assert 3.0 in res_lug_mid["islands_z"]

    # 2. Thin floating planar wafer strictly inside one layer (z=3.05..3.10 < h=0.2)
    wafer = Solid.compound((base, _box_on_bed(3, 3, 0.05, dx=12.0, dz=3.05)))
    res_wafer = DC.check_floating_islands(wafer, h=0.2)
    assert res_wafer["ok"] is False
    assert 3.0 in res_wafer["islands_z"]

    # 3. Thin floating curved sphere strictly inside one layer (z=3.01..3.09)
    tiny_sphere = Solid(BRepPrimAPI_MakeSphere(gp_Pnt(12.0, 0.0, 3.05), 0.04).Shape())
    res_sph = DC.check_floating_islands(Solid.compound((base, tiny_sphere)), h=0.2)
    assert res_sph["ok"] is False
    assert 3.0 in res_sph["islands_z"]

    # 4. Floating pin strictly inside a hollow cylinder bore (nested outer/hole/inner loops)
    hollow = _box_on_bed(10, 10, 6).cut(_cyl_on_bed(3.0, 6.0))
    inner_pin = _cyl_on_bed(1.0, 3.0, dz=2.0)
    res_nested = DC.check_floating_islands(Solid.compound((hollow, inner_pin)), h=0.2)
    assert res_nested["ok"] is False
    assert 2.0 in res_nested["islands_z"]

    # 5. Steep thin diagonal strut whose consecutive layers do not overlap in XY
    rod = _poly_prism_xz([(0.0, 0.0), (0.15, 0.0), (6.15, 1.0), (6.0, 1.0)], 2.0)
    res_rod = DC.check_floating_islands(rod, h=0.2)
    assert res_rod["ok"] is False
    assert len(res_rod["islands_z"]) >= 1

    # 6. Pure vertical extrusion (Theorem 1A zero-downward-normal early exit)
    n_sides = 64
    pts = [
        (8.0 * math.cos(2.0 * math.pi * k / n_sides), 8.0 * math.sin(2.0 * math.pi * k / n_sides))
        for k in range(n_sides)
    ]
    prism = _poly_prism_xy(pts, 10.0).cut(_cyl_on_bed(3.0, 10.0))
    assert DC.check_floating_islands(prism, h=0.2) == {
        "ok": True,
        "layer_height_mm": 0.2,
        "islands_z": [],
    }

    # 7. Ultra-small layer height triggering exact B-Rep fallback (cert_tol ball < 2e-9)
    micro_part = Solid.compound((_box_on_bed(2, 2, 0.02), _box_on_bed(1, 1, 0.01, dx=4.0, dz=0.01)))
    res_micro = DC.check_floating_islands(micro_part, h=0.004)
    assert res_micro["ok"] is False


def test_c5_skirt_ring_and_u_around_supported_post():
    """Hanging outer skirts/rings around a supported central post must never be
    falsely certified by the supported post's material (region isolation)."""
    # 1. Round cap with hanging cylindrical skirt around supported central post (1 solid)
    post = _cyl_on_bed(2.0, 10.0)
    cap = _cyl_on_bed(10.0, 2.0, dz=8.0)
    ring_skirt = _cyl_on_bed(10.0, 5.0, dz=3.0).cut(_cyl_on_bed(7.0, 7.0, dz=2.0))
    round_skirt = post.union(cap).union(ring_skirt)
    assert round_skirt.solid_count == 1
    res_round = DC.check_floating_islands(round_skirt, h=0.2)
    assert res_round["ok"] is False
    assert 3.0 in res_round["islands_z"]

    # 2. Square cap with hanging square skirt around supported central post (1 solid)
    sq_post = _box_on_bed(4.0, 4.0, 10.0)
    sq_cap = _box_on_bed(20.0, 20.0, 2.0, dz=8.0)
    sq_skirt = _box_on_bed(20.0, 20.0, 5.0, dz=3.0).cut(_box_on_bed(14.0, 14.0, 7.0, dz=2.0))
    square_part = sq_post.union(sq_cap).union(sq_skirt)
    assert square_part.solid_count == 1
    res_sq = DC.check_floating_islands(square_part, h=0.2)
    assert res_sq["ok"] is False
    assert 3.0 in res_sq["islands_z"]

    # 3. U-shaped hanging skirt wrapping around a supported central post (1 solid)
    u_cut = _box_on_bed(10.0, 12.0, 7.0, dx=6.0, dz=2.0)
    u_part = sq_post.union(sq_cap).union(sq_skirt.cut(u_cut))
    assert u_part.solid_count == 1
    res_u = DC.check_floating_islands(u_part, h=0.2)
    assert res_u["ok"] is False
    assert 3.0 in res_u["islands_z"]

    # 4. Loose floating ring around a supported central post (2 solids)
    loose_ring = Solid.compound((post, ring_skirt))
    res_loose = DC.check_floating_islands(loose_ring, h=0.2)
    assert res_loose["ok"] is False
    assert 3.0 in res_loose["islands_z"]

    # 5. Tight-clearance (0.01 mm radial gap) concave floating ring around supported post
    tight_post = _cyl_on_bed(5.0, 10.0)
    tight_cap = _cyl_on_bed(8.0, 2.0, dz=8.0)
    tight_skirt = _cyl_on_bed(8.0, 5.0, dz=3.0).cut(_cyl_on_bed(5.01, 7.0, dz=2.0))
    res_tight = DC.check_floating_islands(tight_post.union(tight_cap).union(tight_skirt), h=0.2)
    assert res_tight["ok"] is False
    assert 3.0 in res_tight["islands_z"]

    # 6. Concentric outer (z=3) + inner (z=4) floating rings around a grounded middle ring
    r_mid = _cyl_on_bed(6.0, 10.0).cut(_cyl_on_bed(4.0, 10.0))
    r_out = _cyl_on_bed(10.0, 7.0, dz=3.0).cut(_cyl_on_bed(8.0, 7.0, dz=3.0))
    r_in = _cyl_on_bed(2.0, 6.0, dz=4.0)
    res_conc = DC.check_floating_islands(Solid.compound((r_mid, r_out, r_in)), h=0.2)
    assert res_conc["ok"] is False
    assert 3.0 in res_conc["islands_z"]
    assert 4.0 in res_conc["islands_z"]

    # 7. Negative control: grounded skirt reaching Z=0 around central post passes cleanly
    grounded_ring = _cyl_on_bed(10.0, 8.0).cut(_cyl_on_bed(7.0, 8.0))
    grounded_part = post.union(cap).union(grounded_ring)
    assert DC.check_floating_islands(grounded_part, h=0.2) == {
        "ok": True,
        "layer_height_mm": 0.2,
        "islands_z": [],
    }


def test_c5_multi_minimum_bspline_and_curved_trim_edges():
    """Faces and trim edges with multiple local Z-minima (or conic vertices) must
    not miss sub-layer or higher-layer floating tips."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeSphere
    from OCP.GeomAPI import GeomAPI_PointsToBSpline
    from OCP.TColgp import TColgp_Array1OfPnt

    def _double_dip_block(tip2_z: float) -> Solid:
        pts_xz = [
            (0.0, 0.0),
            (2.0, 0.0),
            (4.0, 0.5),
            (6.0, 0.8),
            (8.0, 0.5),
            (10.0, tip2_z),
            (12.0, 0.5),
            (14.0, 0.8),
        ]
        arr = TColgp_Array1OfPnt(1, len(pts_xz))
        for idx, (x, z) in enumerate(pts_xz, start=1):
            arr.SetValue(idx, gp_Pnt(x, -2.0, z))
        bs = GeomAPI_PointsToBSpline(arr).Curve()
        e_bot = BRepBuilderAPI_MakeEdge(bs).Edge()
        e_r = BRepBuilderAPI_MakeEdge(gp_Pnt(14.0, -2.0, 0.8), gp_Pnt(14.0, -2.0, 1.2)).Edge()
        e_t = BRepBuilderAPI_MakeEdge(gp_Pnt(14.0, -2.0, 1.2), gp_Pnt(0.0, -2.0, 1.2)).Edge()
        e_l = BRepBuilderAPI_MakeEdge(gp_Pnt(0.0, -2.0, 1.2), gp_Pnt(0.0, -2.0, 0.0)).Edge()
        w = BRepBuilderAPI_MakeWire(e_bot, e_r, e_t, e_l).Wire()
        face = BRepBuilderAPI_MakeFace(w, True).Face()
        raw = Solid(BRepPrimAPI_MakePrism(face, gp_Vec(0.0, 4.0, 0.0)).Shape())
        return raw.translate((0.0, 0.0, -DC.exact_bbox(raw)[2]))

    # Sweep the second B-spline dip across 10 heights spanning Layer 0 (0..0.2),
    # the layer boundary (0.20), and Layer 1 (0.2..0.4). Every non-bed dip must fail.
    for tz in (0.02, 0.06, 0.10, 0.14, 0.18, 0.20, 0.24, 0.28, 0.34, 0.38):
        blk = _double_dip_block(tz)
        res = DC.check_floating_islands(blk, h=0.2)
        assert res["ok"] is False, f"Missed double-dip spline island at tip2_z={tz}"
        assert len(res["islands_z"]) >= 1

    # Hyperbola-bottomed hanging stalactite (inverted cone trimmed off-center by a plane)
    base = _box_on_bed(20.0, 20.0, 1.0)
    pillar = _box_on_bed(4.0, 6.0, 10.0, dx=-7.0)
    bridge = _box_on_bed(18.0, 6.0, 2.0, dz=8.0)
    inv_cone = _cone_on_bed(0.2, 3.5, 5.5).translate((5.0, 0.0, 3.0))
    clip = _box_on_bed(10.0, 10.0, 8.0, dx=11.2, dz=2.0)  # x in [6.2, 16.2]
    hyp_stal = base.union(pillar).union(bridge).union(inv_cone.intersect(clip))
    res_hyp = DC.check_floating_islands(hyp_stal, h=0.2)
    assert res_hyp["ok"] is False
    assert 4.6 in res_hyp["islands_z"]

    # Horizontal cylinder trimmed by a sphere leaving two tips on one cylindrical face
    cyl_ax = gp_Ax2(gp_Pnt(-8.0, 0.0, 4.0), gp_Dir(1.0, 0.0, 0.0))
    cyl_h = Solid(BRepPrimAPI_MakeCylinder(cyl_ax, 2.5, 16.0).Shape())
    post_l = _cyl_on_bed(2.0, 4.0, dx=-6.0)
    notch = Solid(BRepPrimAPI_MakeSphere(gp_Pnt(0.0, 0.0, 1.5), 2.5).Shape())
    notched = cyl_h.union(post_l).cut(notch)
    res_notched = DC.check_floating_islands(notched, h=0.2)
    assert res_notched["ok"] is False
    assert 1.4 in res_notched["islands_z"]


def test_near_flat_bed_face_tilt_regression():
    """Near-flat bed faces (small tilts of either sign on X/Y, or wedges laid flat
    with rounded rotation angles) must use exact face bbox Z and never register
    as unsupported ceilings or false off-grid heights."""
    # 1. 20x20x10 box with +/- small tilts on both X and Y axes
    for rx, ry in (
        (1e-5, 0.0),
        (-1e-5, 0.0),
        (0.0, 1e-5),
        (0.0, -1e-5),
        (1e-3, 0.0),
        (-1e-3, 0.0),
        (0.0, 1e-3),
        (0.0, -1e-3),
    ):
        box = _box_on_bed(20.0, 20.0, 10.0)
        rep = DC.run_dfam_check(box, rotate_xyz=(rx, ry, 0.0))
        c1 = rep["checks"]["c1"]
        c2 = rep["checks"]["c2"]
        c4 = rep["checks"]["c4"]
        c5 = rep["checks"]["c5"]
        assert c1["ok"] is True, f"tilt ({rx}, {ry}): false C1 failure {c1}"
        assert c1["horizontal_ceiling_area_mm2"] == 0.0
        assert c2["ok"] is True, f"tilt ({rx}, {ry}): false C2 ceiling {c2}"
        assert c2["ceilings"] == []
        assert all(z > 0.01 for z in c4["heights_mm"]), (
            f"tilt ({rx}, {ry}): false near-zero C4 height {c4['heights_mm']}"
        )
        assert c5["ok"] is True

    # 2. Sloped wedges laid onto the bed with 3-decimal rounded angles
    for rise, run, deg_round in (
        (1.5, 10.0, 8.531),
        (4.5, 10.0, 24.228),
        (5.5, 10.0, 28.811),
    ):
        wedge = _poly_prism_xz([(0.0, 0.0), (run, rise), (run, rise + 8.0), (0.0, 8.0)], 10.0)
        rep = DC.run_dfam_check(wedge, rotate_xyz=(0.0, deg_round, 0.0))
        assert rep["checks"]["c2"]["ok"] is True, (
            f"rounded wedge ({rise}/{run}, {deg_round} deg): false C2 failure {rep['checks']['c2']}"
        )
        assert rep["checks"]["c5"]["ok"] is True


def test_c5_boolean_failure_raises_geometry_error(monkeypatch):
    """A failed OCCT boolean in C5 fallback must raise GeometryError, never pass silently."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.TopoDS import TopoDS_Shape
    from vibe_cading.geometry import GeometryError

    # Hanging lug at z=3.0 ensures layer 15 cannot be certified and hits exact B-Rep fallback
    part = (
        _box_on_bed(4, 4, 8)
        .union(_box_on_bed(10, 4, 2, dx=3.0, dz=6.0))
        .union(_box_on_bed(3, 4, 3.0, dx=6.5, dz=3.0))
    )
    monkeypatch.setattr(BRepAlgoAPI_Common, "IsDone", lambda self: False)
    with pytest.raises(GeometryError, match="boolean operation failed"):
        DC.check_floating_islands(part, h=0.2)

    monkeypatch.undo()
    monkeypatch.setattr(BRepAlgoAPI_Common, "Shape", lambda self: TopoDS_Shape())
    with pytest.raises(GeometryError, match="null shape"):
        DC.check_floating_islands(part, h=0.2)


def test_c5_layer0_slotted_plate_and_silent_occt_drop_guards(monkeypatch):
    """Layer-0 floating tips on a bed-touching downward face (via trim vertices)
    and silent OCCT component drops in B-Rep fallback slabs must both be caught."""
    # 1. 45-deg plate rising from bed beside a grounded foot, slotted into two teeth,
    #    with right tooth trimmed at x=t (t strictly inside Layer 0 and above).
    for h in (0.1, 0.2, 0.28):
        for t in (0.03, 0.05, 0.10, 0.15, 0.19, 0.25, 0.5):
            if abs(t - h) < 1e-3:
                continue
            plate = _poly_prism_xz([(0.0, 0.0), (4.0, 4.0), (4.0, 5.0), (0.0, 1.0)], 10.0)
            foot = _box_on_bed(2.0, 10.0, 5.0, dx=-1.0)
            slot = _box_on_bed(6.0, 2.0, 3.0, dx=2.0)
            trim = _box_on_bed(t + 1.0, 5.0, 5.0, dx=0.5 * (t - 1.0), dy=3.5)
            part = foot.union(plate).cut(slot).cut(trim).union(foot)
            res = DC.check_floating_islands(part, h=h)
            assert res["ok"] is False, f"Missed slotted-plate floating tooth at h={h}, t={t}"
            assert len(res["islands_z"]) >= 1

    # 2. Silent OCCT drop guard: simulate OCCT omitting a floating component on
    #    single layer, two consecutive layers, and top layer.
    base = _box_on_bed(6.0, 6.0, 6.0, dx=-5.0)
    floating = _box_on_bed(3.0, 3.0, 2.0, dx=5.0, dz=2.25)
    comp = Solid.compound((base, floating))
    orig_common = DC._occ_common_no_clean

    def _drop_layer11(a, b):
        if a.IsSame(comp.to_ocp()):
            bb = DC._occ_bbox(b)
            if abs(bb[2] - 2.2) < 1e-3 and abs(bb[5] - 2.4) < 1e-3:
                return orig_common(base.to_ocp(), b)
        return orig_common(a, b)

    monkeypatch.setattr(DC, "_occ_common_no_clean", _drop_layer11)
    r_single = DC.check_floating_islands(comp, h=0.2)
    assert r_single["ok"] is False
    assert 2.4 in r_single["islands_z"]

    def _drop_layers_11_12(a, b):
        if a.IsSame(comp.to_ocp()):
            bb = DC._occ_bbox(b)
            if abs(bb[2] - 2.2) < 1e-3 or abs(bb[2] - 2.4) < 1e-3:
                return orig_common(base.to_ocp(), b)
        return orig_common(a, b)

    monkeypatch.setattr(DC, "_occ_common_no_clean", _drop_layers_11_12)
    r_double = DC.check_floating_islands(comp, h=0.2)
    assert r_double["ok"] is False
    assert 2.6 in r_double["islands_z"]

    top_float = _box_on_bed(3.0, 3.0, 0.15, dx=5.0, dz=5.85)
    comp_top = Solid.compound((base, top_float))

    def _drop_top(a, b):
        if a.IsSame(comp_top.to_ocp()):
            bb = DC._occ_bbox(b)
            if abs(bb[2] - 5.8) < 1e-3:
                return orig_common(base.to_ocp(), b)
        return orig_common(a, b)

    monkeypatch.setattr(DC, "_occ_common_no_clean", _drop_top)
    r_top = DC.check_floating_islands(comp_top, h=0.2)
    assert r_top["ok"] is False
    assert 5.8 in r_top["islands_z"]


def test_c3_shared_face_compsolid_order_independent():
    """Shared internal faces with opposite orientations (BOPAlgo_Builder compsolid)
    must match exact C3 oracle regardless of builder argument order."""
    from OCP.BOPAlgo import BOPAlgo_Builder

    plate = BRepPrimAPI_MakeBox(10.0, 10.0, 0.5).Shape()
    block = Solid(BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape()).translate((0.0, 0.0, 0.5)).to_ocp()

    for shapes in ((plate, block), (block, plate)):
        builder = BOPAlgo_Builder()
        for sh in shapes:
            builder.AddArgument(sh)
        builder.Perform()
        comp = Solid(builder.Shape())
        oracle = _brute_force_c3_oracle(comp, e=0.45, h=0.2, spacing=0.9)
        actual = DC.check_wall_thickness(comp, e=0.45, h=0.2, spacing=0.9)
        assert actual["ok"] is False
        assert actual["ok"] == oracle["ok"]
        assert actual["fail_count"] == oracle["fail_count"]
        assert actual["min_by_kind"] == oracle["min_by_kind"]


def test_c5_curved_sliver_near_layer_top_and_tilted_pegs():
    """Curved downward faces and tilted circular rims whose exact Z-min lies near
    a layer top (within mesh chord sag) must not be missed by sub-interval slices."""
    def _horiz_cyl_lug(radius: float, bottom_z: float, seam_deg: float) -> Solid:
        wall = _box_on_bed(4.0, 20.0, bottom_z + 10.0, dx=-2.0)
        ang = math.radians(seam_deg)
        ax = gp_Ax2(
            gp_Pnt(4.0, -5.0, bottom_z + radius),
            gp_Dir(0.0, 1.0, 0.0),
            gp_Dir(math.cos(ang), 0.0, math.sin(ang)),
        )
        cyl = Solid(BRepPrimAPI_MakeCylinder(ax, radius, 10.0).Shape())
        clip = _box_on_bed(10.0, 10.0, 8.0, dx=5.0, dz=bottom_z - 1.0)
        bridge = _box_on_bed(12.0, 10.0, 2.0, dx=4.0, dz=bottom_z + 6.0)
        return wall.union(bridge).union(cyl.intersect(clip))

    def _tilted_45deg_peg(radius: float, tip_z: float, seam_deg: float) -> Solid:
        s45 = math.sqrt(0.5)
        wall_h = tip_z + 2.0 * radius * s45 + 15.0
        wall = _box_on_bed(4.0, 2.0 * radius + 10.0, wall_h, dx=-2.0)
        x_c = 6.0 + radius * s45
        z_c = tip_z + radius * s45
        ang = math.radians(seam_deg)
        vx = gp_Dir(s45 * math.cos(ang), math.sin(ang), s45 * math.cos(ang))
        ax = gp_Ax2(gp_Pnt(x_c, 0.0, z_c), gp_Dir(-s45, 0.0, s45), vx)
        peg_len = (x_c + radius * s45 + 2.0) / s45
        peg = Solid(BRepPrimAPI_MakeCylinder(ax, radius, peg_len).Shape())
        clip = _box_on_bed(
            x_c + radius + 10.0,
            2.0 * radius + 6.0,
            wall_h,
            dx=0.5 * (x_c + radius + 6.0),
        )
        return wall.union(peg.intersect(clip))

    for label, solid, exp_z in (
        ("horiz_cyl R=40 z=1.195", _horiz_cyl_lug(40.0, 1.195, 17.0), 1.0),
        ("horiz_cyl R=40 z=1.7927", _horiz_cyl_lug(40.0, 1.7927, 23.0), 1.6),
        ("horiz_cyl R=20 z=1.9895", _horiz_cyl_lug(20.0, 1.9895, 11.0), 1.8),
        ("45deg_peg R=30 z=2.195", _tilted_45deg_peg(30.0, 2.195, 17.0), 2.0),
    ):
        assert solid.solid_count == 1
        res = DC.check_floating_islands(solid, h=0.2)
        assert res["ok"] is False, f"{label}: false pass {res}"
        assert exp_z in res["islands_z"], f"{label}: expected {exp_z} in {res['islands_z']}"

    # Verify full run_dfam_check fails on the 45-deg peg even when overhang angle is relaxed
    peg_rep = DC.run_dfam_check(
        _tilted_45deg_peg(30.0, 2.195, 17.0),
        max_overhang_deg=50.0,
        checks=["topology", "c1", "c2", "c5"],
    )
    assert peg_rep["ok"] is False
    assert peg_rep["checks"]["c5"]["ok"] is False


def test_c5_seeded_differential_against_full_brep_slabs():
    """Seeded differential comparison of accelerated C5 against brute-force
    layer-by-layer B-Rep slab intersection on mixed geometric primitives,
    including horizontal and tilted cylinders with varied seam angles and
    curved minima in the top 10% of layers."""
    import random
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeSphere

    def _full_brep_c5(solid: Solid, h: float) -> list[float]:
        occ = solid.to_ocp()
        x0, y0, z0, x1, y1, z1 = DC.exact_bbox(solid)
        cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        sx, sy = (x1 - x0) + 2.0, (y1 - y0) + 2.0

        def _sl(k: int):
            return (
                Solid(BRepPrimAPI_MakeBox(sx, sy, h).Shape())
                .translate((cx - 0.5 * sx, cy - 0.5 * sy, z0 + k * h))
                .to_ocp()
            )

        out: list[float] = []
        b0 = DC._occ_common_no_clean(occ, _sl(0))
        for sol in b0.solids():
            sz = DC.exact_bbox(sol)[2]
            if sz > z0 + 1e-6:
                out.append(round(sz, 4))
        prev = b0
        for k in range(1, int(math.ceil((z1 - z0) / h))):
            cur = DC._occ_common_no_clean(occ, _sl(k))
            for sol in cur.solids():
                sv = sol.volume
                if sv <= 1e-12:
                    continue
                iv = (
                    0.0
                    if prev.is_empty
                    else DC._occ_common_no_clean(
                        sol.translate((0.0, 0.0, -h)).to_ocp(), prev.to_ocp()
                    ).volume
                )
                if iv < min(1e-9, 0.5 * sv):
                    out.append(round(z0 + k * h, 4))
            prev = cur
        return out

    rng = random.Random(20270102)
    checked = 0
    for trial in range(12):
        acc = _box_on_bed(rng.uniform(8.0, 12.0), rng.uniform(8.0, 12.0), rng.uniform(1.0, 3.0))
        for _ in range(3):
            kind = rng.choice(["box", "cyl", "hcyl", "tcyl", "sphere"])
            dx, dy = rng.uniform(-4.0, 4.0), rng.uniform(-4.0, 4.0)
            # Half the curved primitives deliberately place their minimum in the top 10% of a layer
            if trial % 2 == 1 and kind in ("hcyl", "tcyl", "sphere"):
                layer_k = rng.randint(2, 7)
                dz = (layer_k + 1) * 0.4 - rng.uniform(0.004, 0.04)
            else:
                dz = rng.uniform(0.0, 4.0)
            seam = rng.uniform(0.0, 2.0 * math.pi)
            if kind == "box":
                prim = _box_on_bed(
                    rng.uniform(2.0, 5.0),
                    rng.uniform(2.0, 5.0),
                    rng.uniform(1.0, 3.0),
                    dx=dx,
                    dy=dy,
                    dz=dz,
                )
            elif kind == "cyl":
                prim = _cyl_on_bed(rng.uniform(1.0, 2.5), rng.uniform(1.5, 4.0), dx=dx, dy=dy, dz=dz)
            elif kind == "hcyl":
                r = rng.uniform(2.0, 8.0)
                ax = gp_Ax2(
                    gp_Pnt(dx, dy - 2.0, dz + r),
                    gp_Dir(0.0, 1.0, 0.0),
                    gp_Dir(math.cos(seam), 0.0, math.sin(seam)),
                )
                prim = Solid(BRepPrimAPI_MakeCylinder(ax, r, 4.0).Shape()).intersect(
                    _box_on_bed(6.0, 4.0, 3.0, dx=dx, dy=dy, dz=dz - 0.5)
                )
            elif kind == "tcyl":
                r = rng.uniform(1.2, 3.0)
                tilt = math.radians(rng.uniform(25.0, 65.0))
                ax_dir = gp_Dir(math.sin(tilt), 0.0, math.cos(tilt))
                u_x, u_z = math.cos(tilt), -math.sin(tilt)
                vx = gp_Dir(u_x * math.cos(seam), math.sin(seam), u_z * math.cos(seam))
                ax = gp_Ax2(gp_Pnt(dx, dy, dz + r * math.sin(tilt)), ax_dir, vx)
                prim = Solid(BRepPrimAPI_MakeCylinder(ax, r, 3.5).Shape())
            else:
                r = rng.uniform(1.0, 2.2)
                prim = Solid(BRepPrimAPI_MakeSphere(gp_Pnt(dx, dy, dz + r), r).Shape())
            if prim.is_empty:
                continue
            if rng.random() < 0.75:
                acc = acc.union(prim)
            else:
                cand = acc.cut(prim)
                if not cand.is_empty and cand.volume > 1.0:
                    acc = cand
        s = acc.translate((0.0, 0.0, -DC.exact_bbox(acc)[2]))
        expected = _full_brep_c5(s, h=0.4)
        actual = DC.check_floating_islands(s, h=0.4)
        assert actual["islands_z"] == expected
        assert actual["ok"] == (len(expected) == 0)
        checked += 1
    assert checked == 12


def test_run_dfam_check_shared_context_matches_standalone():
    # Composite part exercising C1, C2, C3, C3b, C4, and C5 together using
    # freshly built Solid copies so OCCT triangulation caches stay isolated.
    def _make_part() -> Solid:
        return (
            _box_on_bed(16, 12, 8)
            .cut(_box_on_bed(8, 8, 5))
            .cut(_cyl_on_bed(0.5, 8.0, dx=6.0))
        )

    rep = DC.run_dfam_check(_make_part())
    assert rep["checks"]["c1"] == DC.check_overhangs(_make_part())
    assert rep["checks"]["c2"] == DC.check_bridges(_make_part())
    assert rep["checks"]["c3"] == DC.check_wall_thickness(_make_part())
    assert rep["checks"]["c3b"] == DC.check_small_holes(_make_part())
    assert rep["checks"]["c4"] == DC.check_layer_grid(_make_part())
    assert rep["checks"]["c5"] == DC.check_floating_islands(_make_part())
