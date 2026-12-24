# SPDX-License-Identifier: Apache-2.0

"""Positive-control and falsifier tests for :mod:`vibe_cading.tools.structural_check`.

Covers every positive control and falsifier specified in
``vibe/skills/structural-integrity/references/verification.md`` (SC1–SC5)
using pure-OCP geometry (zero ``cadquery`` dependency).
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
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
from OCP.BRepPrimAPI import (
    BRepPrimAPI_MakeBox,
    BRepPrimAPI_MakeCylinder,
    BRepPrimAPI_MakePrism,
)
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec
from OCP.TopAbs import TopAbs_EDGE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS

from vibe_cading.design.intent import (
    LoadCase,
    ManufacturingIntent,
    PartIdentity,
    StructuralIntent,
    ToleranceContract,
)
from vibe_cading.geometry import Solid
from vibe_cading.tools import structural_check as SC

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _box(
    lx: float, ly: float, lz: float, x0: float = 0.0, y0: float = 0.0, z0: float = 0.0
) -> Solid:
    return Solid(BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), lx, ly, lz).Shape())


def _cyl_z(radius: float, height: float, x: float = 0.0, y: float = 0.0, z0: float = 0.0) -> Solid:
    ax = gp_Ax2(gp_Pnt(x, y, z0), gp_Dir(0.0, 0.0, 1.0))
    return Solid(BRepPrimAPI_MakeCylinder(ax, radius, height).Shape())


def _poly_prism_xy(pts_xy: list[tuple[float, float]], height: float, z0: float = 0.0) -> Solid:
    poly = BRepBuilderAPI_MakePolygon()
    for x, y in pts_xy:
        poly.Add(gp_Pnt(x, y, z0))
    poly.Close()
    face = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
    return Solid(BRepPrimAPI_MakePrism(face, gp_Vec(0.0, 0.0, height)).Shape())


def _poly_prism_xz(pts_xz: list[tuple[float, float]], y0: float, width_y: float) -> Solid:
    poly = BRepBuilderAPI_MakePolygon()
    for x, z in pts_xz:
        poly.Add(gp_Pnt(x, y0, z))
    poly.Close()
    face = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
    return Solid(BRepPrimAPI_MakePrism(face, gp_Vec(0.0, width_y, 0.0)).Shape())


def _fillet_edges(solid: Solid, radius: float, predicate) -> Solid:
    occ = solid.to_ocp()
    maker = BRepFilletAPI_MakeFillet(occ)
    exp = TopExp_Explorer(occ, TopAbs_EDGE)
    added = False
    while exp.More():
        edge = TopoDS.Edge_s(exp.Current())
        bb = Bnd_Box()
        BRepBndLib.AddOptimal_s(edge, bb, False)
        if predicate(bb.Get()):
            maker.Add(radius, edge)
            added = True
        exp.Next()
    assert added, "No matching edges for fillet predicate"
    maker.Build()
    return Solid(maker.Shape())


# --------------------------------------------------------------------------
# SC1 — Cross-section sweep, section modulus, ligament, torsion & anisotropy
# --------------------------------------------------------------------------

def test_sc1_grooved_bar_positive_control_and_bending_stress():
    # 10x10x30 solid bar along X
    bar = _box(30.0, 10.0, 10.0, x0=0.0, y0=-5.0, z0=0.0)
    res_clean = SC.check_cross_sections(
        bar, axis="X", step=2.0, moment_nmm=3000.0, sigma_xy=45.0, safety_factor=2.0
    )
    assert res_clean["ok"] is True
    assert res_clean["worst_area"]["area_mm2"] == pytest.approx(100.0, rel=1e-3)
    assert res_clean["worst_z_min"]["z_min_mm3"] == pytest.approx(166.6667, rel=1e-2)
    assert res_clean["worst_ligament"]["min_ligament_mm"] == pytest.approx(10.0, abs=0.05)

    # Off-center 2 mm deep x 1 mm wide transverse groove at X in [6.0, 7.0]
    groove = _box(1.0, 12.0, 2.5, x0=6.0, y0=-6.0, z0=8.0)
    grooved_bar = bar.cut(groove)
    res_grooved = SC.check_cross_sections(
        grooved_bar, axis="X", step=2.0, moment_nmm=3000.0, sigma_xy=45.0, safety_factor=2.0
    )
    assert res_grooved["ok"] is False
    assert res_grooved["worst_area"]["area_mm2"] == pytest.approx(80.0, rel=1e-3)
    assert res_grooved["worst_ligament"]["min_ligament_mm"] == pytest.approx(8.0, abs=0.05)
    # 10 * 8^2 / 6 = 106.6667 mm^3 = 0.64x nominal 166.6667 mm^3
    assert res_grooved["worst_z_min"]["z_min_mm3"] == pytest.approx(106.6667, rel=1e-2)
    assert res_grooved["worst_z_min"]["z_min_mm3"] / res_clean["worst_z_min"]["z_min_mm3"] == pytest.approx(
        0.64, rel=1e-2
    )
    assert res_grooved["max_nominal_stress_mpa"] == pytest.approx(3000.0 / 106.6667, rel=2e-2)

    # Regression: off-grid transverse D-hole (cylinder r=1.5 centered at X=7.3, flat cut at X=6.3)
    # must inject an automatic station at the true cylinder axis X=7.3 (not face centroid ~7.79)
    # so worst_area hits the exact minimum 10*10 - 3*10 = 70.0 mm^2.
    d_cutter = _cyl_z(1.5, 12.0, x=7.3, y=0.0, z0=-1.0).cut(
        _box(2.0, 4.0, 14.0, x0=4.3, y0=-2.0, z0=-2.0)
    )
    d_bar = bar.cut(d_cutter)
    res_d = SC.check_cross_sections(d_bar, axis="X", step=2.0)
    assert res_d["worst_area"]["s_mm"] == pytest.approx(7.3, abs=0.02)
    assert res_d["worst_area"]["area_mm2"] == pytest.approx(70.0, rel=1e-3)

    # Regression: narrow off-grid 1.0 mm wide x 2.0 mm deep transverse V-groove centered at
    # X = 6.5 (no perpendicular end planes) must be caught automatically via vertex station
    # injection under default step=2.0 -> area=80.0 mm^2, Z=106.67 mm^3, ok=False.
    v_cutter = _poly_prism_xz([(6.0, 10.5), (6.5, 8.0), (7.0, 10.5)], y0=-6.0, width_y=12.0)
    v_bar = bar.cut(v_cutter)
    res_v = SC.check_cross_sections(
        v_bar, axis="X", step=2.0, moment_nmm=3000.0, sigma_xy=45.0, safety_factor=2.0
    )
    assert res_v["ok"] is False
    assert res_v["worst_area"]["s_mm"] == pytest.approx(6.5, abs=0.02)
    assert res_v["worst_area"]["area_mm2"] == pytest.approx(80.0, rel=1e-3)
    assert res_v["worst_z_min"]["z_min_mm3"] == pytest.approx(106.6667, rel=1e-2)


def test_sc1_closed_vs_slit_tube_torsion_classification():
    # Thin-walled hollow tube R=10, r=8, H=20
    tube = _cyl_z(10.0, 20.0).cut(_cyl_z(8.0, 22.0, z0=-1.0))
    # Same tube with a 0.5 mm longitudinal slit along +X
    slit_tube = tube.cut(_box(15.0, 0.5, 22.0, x0=0.0, y0=-0.25, z0=-1.0))

    res_closed = SC.check_cross_sections(
        tube, axis="Z", stations=[10.0], torque_nmm=5000.0, sigma_xy=45.0, sigma_z=15.0, safety_factor=2.0, process="cnc"
    )
    assert res_closed["ok"] is True
    assert res_closed["has_open_slit_sections"] is False
    st_c = res_closed["stations"][0]
    assert st_c["torsion_kind"] == "closed"
    assert st_c["min_loop_wall_mm"] == pytest.approx(2.0, abs=0.05)
    expected_am = math.pi * (9.0 ** 2)
    assert st_c["enclosed_mean_area_mm2"] == pytest.approx(expected_am, rel=0.02)
    assert st_c["torsion_2_am_t_mm3"] == pytest.approx(2.0 * expected_am * 2.0, rel=0.02)

    res_open = SC.check_cross_sections(
        slit_tube, axis="Z", stations=[10.0], torque_nmm=5000.0, sigma_xy=45.0, sigma_z=15.0, safety_factor=2.0, process="cnc"
    )
    assert res_open["has_open_slit_sections"] is True
    st_o = res_open["stations"][0]
    assert st_o["torsion_kind"] == "open"
    assert st_o["torsion_j_mm4"] < st_c["torsion_j_mm4"] / 30.0
    # 5000 N*mm torque passes closed tube (tau ~ 4.91 MPa <= 11.25) but fails slit tube (tau ~ 67 MPa)
    assert res_open["ok"] is False
    assert st_o["torsion_shear_mpa"] > 40.0

    # Regression: an open slit tube with a small longitudinal relief/bolt hole inside its wall
    # has n_wires >= 2, yet its outer contour is still an open C-slit — must stay "open"
    # (never promoted to "closed_thick") and report the thinned 0.6 mm wall ligament.
    slit_with_wall_hole = slit_tube.cut(_cyl_z(0.4, 22.0, x=-9.0, y=0.0, z0=-1.0))
    res_swh = SC.check_cross_sections(
        slit_with_wall_hole, axis="Z", stations=[10.0], torque_nmm=5000.0, process="cnc"
    )
    assert res_swh["has_open_slit_sections"] is True
    st_swh = res_swh["stations"][0]
    assert st_swh["torsion_kind"] == "open"
    assert st_swh["min_ligament_mm"] == pytest.approx(0.6, abs=0.05)
    assert st_swh["torsion_j_mm4"] <= st_o["torsion_j_mm4"] * 1.05

    # Thick-walled tube (R=10, r=2) and small-hole rod (R=10, r=1.5): exact J ~ 15683/15700,
    # exact tau ~ 3.19/3.18 MPa at T=5000. Must NOT apply thin-walled Bredt-Batho (~40% non-conservative).
    for r_in, exact_j, exact_tau in (
        (2.0, 0.5 * math.pi * (10.0 ** 4 - 2.0 ** 4), 5000.0 * 10.0 / (0.5 * math.pi * (10.0 ** 4 - 2.0 ** 4))),
        (1.5, 0.5 * math.pi * (10.0 ** 4 - 1.5 ** 4), 5000.0 * 10.0 / (0.5 * math.pi * (10.0 ** 4 - 1.5 ** 4))),
    ):
        thick = _cyl_z(10.0, 20.0).cut(_cyl_z(r_in, 22.0, z0=-1.0))
        st_th = SC.check_cross_sections(
            thick, axis="Z", stations=[10.0], torque_nmm=5000.0, process="cnc"
        )["stations"][0]
        assert st_th["torsion_kind"] == "closed_thick"
        assert st_th["torsion_j_mm4"] <= exact_j * 1.01
        assert st_th["torsion_shear_mpa"] >= exact_tau * 0.99

    # Regression: medium-thick hollow circular (R=10, r=7.4 / 6.0) & hollow square (20x20 / 14x14)
    # tubes must transition smoothly across t/R = 0.25 without solid-formula J collapse.
    for r_med in (7.50, 7.45, 6.00):
        med = _cyl_z(10.0, 20.0).cut(_cyl_z(r_med, 22.0, z0=-1.0))
        exact_j_m = 0.5 * math.pi * (10.0 ** 4 - r_med ** 4)
        exact_tau_m = 5000.0 * 10.0 / exact_j_m
        st_m = SC.check_cross_sections(
            med, axis="Z", stations=[10.0], torque_nmm=5000.0, process="cnc"
        )["stations"][0]
        assert 0.90 * exact_j_m <= st_m["torsion_j_mm4"] <= 1.01 * exact_j_m
        assert st_m["torsion_shear_mpa"] <= 1.15 * exact_tau_m

    sq_tube = _box(20.0, 20.0, 20.0, x0=-10.0, y0=-10.0).cut(
        _box(14.0, 14.0, 22.0, x0=-7.0, y0=-7.0, z0=-1.0)
    )
    st_sqt = SC.check_cross_sections(
        sq_tube, axis="Z", stations=[10.0], torque_nmm=5000.0, process="cnc"
    )["stations"][0]
    assert st_sqt["torsion_kind"] == "closed_thick"
    assert st_sqt["torsion_j_mm4"] == pytest.approx(14739.0, rel=0.03)
    assert st_sqt["torsion_shear_mpa"] < 6.0

    # Multi-hole 20x20 box with two r=4 holes -> closed_thick (conservative bound, no summed inner perimeters)
    multi = (
        _box(20.0, 20.0, 10.0, x0=-10.0, y0=-10.0)
        .cut(_cyl_z(4.0, 12.0, x=-5.0, y=0.0, z0=-1.0))
        .cut(_cyl_z(4.0, 12.0, x=5.0, y=0.0, z0=-1.0))
    )
    st_multi = SC.check_cross_sections(
        multi, axis="Z", stations=[5.0], torque_nmm=5000.0, process="cnc"
    )["stations"][0]
    assert st_multi["torsion_kind"] == "closed_thick"
    assert st_multi["torsion_j_mm4"] <= 2500.0

    # Mixed multi-face torsion (compatible twist sharing): adding a tiny disconnected
    # open L-tab next to a closed thin tube or pairing a slit tube with a solid rod
    # must NOT collapse peak torsion shear to the tiny open tab's stress.
    l_tab = _poly_prism_xy(
        [(20.0, 0.0), (23.0, 0.0), (23.0, 0.6), (20.6, 0.6), (20.6, 3.0), (20.0, 3.0)],
        20.0,
    )
    mixed_tube_tab = Solid.compound((tube, l_tab))
    st_mt = SC.check_cross_sections(
        mixed_tube_tab, axis="Z", stations=[10.0], torque_nmm=5000.0, process="cnc"
    )["stations"][0]
    assert st_mt["torsion_kind"] == "open"
    assert st_mt["torsion_shear_mpa"] == pytest.approx(st_c["torsion_shear_mpa"], rel=0.05)

    solid_rod = _cyl_z(10.0, 20.0, x=25.0)
    st_rod = SC.check_cross_sections(
        solid_rod, axis="Z", stations=[10.0], torque_nmm=5000.0, process="cnc"
    )["stations"][0]
    st_mixed_rod = SC.check_cross_sections(
        Solid.compound((slit_tube, solid_rod)),
        axis="Z",
        stations=[10.0],
        torque_nmm=5000.0,
        process="cnc",
    )["stations"][0]
    assert st_mixed_rod["torsion_shear_mpa"] == pytest.approx(
        st_rod["torsion_shear_mpa"], rel=0.05
    )

    # Solid 10x10 square torsion shear stays close to exact elasticity (24.04 MPa at T=5000)
    sq_bar = _box(10.0, 10.0, 20.0)
    st_sq = SC.check_cross_sections(
        sq_bar, axis="Z", stations=[10.0], torque_nmm=5000.0, process="cnc"
    )["stations"][0]
    assert st_sq["torsion_shear_mpa"] >= 22.0


def test_sc1_asymmetric_l_inertia_sign_and_translation_invariance():
    # Translated 10x10 bar shifted far from origin -> centroidal moments invariant
    bar_shifted = _box(20.0, 10.0, 10.0, x0=50.0, y0=100.0, z0=75.0)
    res_shift = SC.check_cross_sections(bar_shifted, axis="X", stations=[60.0])
    st_s = res_shift["stations"][0]
    assert st_s["area_mm2"] == pytest.approx(100.0, rel=1e-4)
    assert st_s["i_uu_mm4"] == pytest.approx(833.3333, rel=1e-3)
    assert st_s["i_vv_mm4"] == pytest.approx(833.3333, rel=1e-3)
    assert st_s["z_min_mm3"] == pytest.approx(166.6667, rel=1e-2)

    # Asymmetric L-section [0,10]x[0,2] U [0,2]x[2,10]: I_uu=I_vv=314.222, I_uv=-177.778
    l_bar = _poly_prism_xy([(0, 0), (10, 0), (10, 2), (2, 2), (2, 10), (0, 10)], 10.0)
    res_l = SC.check_cross_sections(l_bar, axis="Z", stations=[5.0])
    st_l = res_l["stations"][0]
    assert st_l["area_mm2"] == pytest.approx(36.0, rel=1e-4)
    assert st_l["i_uu_mm4"] == pytest.approx(314.2222, rel=1e-3)
    assert st_l["i_vv_mm4"] == pytest.approx(314.2222, rel=1e-3)
    assert st_l["i_uv_mm4"] == pytest.approx(-177.7778, rel=1e-3)
    assert st_l["i_max_mm4"] == pytest.approx(492.0, rel=1e-3)
    assert st_l["i_min_mm4"] == pytest.approx(136.4444, rel=1e-3)
    # Extreme fiber distance perpendicular to min-inertia neutral axis is 6.4444/sqrt(2)=4.5569
    assert st_l["z_min_mm3"] == pytest.approx(136.4444 / 4.5569, rel=1e-2)

    # Mirror-reflected L-section across X=0 flips I_uv sign while preserving principal moments
    l_mirror = _poly_prism_xy([(0, 0), (-10, 0), (-10, 2), (-2, 2), (-2, 10), (0, 10)], 10.0)
    st_m = SC.check_cross_sections(l_mirror, axis="Z", stations=[5.0])["stations"][0]
    assert st_m["i_uv_mm4"] == pytest.approx(177.7778, rel=1e-3)
    assert st_m["i_max_mm4"] == pytest.approx(492.0, rel=1e-3)
    assert st_m["i_min_mm4"] == pytest.approx(136.4444, rel=1e-3)


def test_sc1_anisotropic_z_plane_fdm_vs_cnc_and_thin_ligament():
    post = _box(10.0, 10.0, 20.0)
    # 1000 N tension across Z -> 10 MPa: fails FDM (sigma_z/SF = 7.5 MPa), passes CNC (22.5 MPa)
    res_fdm = SC.check_cross_sections(
        post, axis="Z", stations=[10.0], force_n=1000.0, sigma_xy=45.0, sigma_z=15.0, safety_factor=2.0, process="fdm"
    )
    assert res_fdm["ok"] is False
    assert res_fdm["sigma_dir_mpa"] == pytest.approx(15.0)

    res_cnc = SC.check_cross_sections(
        post, axis="Z", stations=[10.0], force_n=1000.0, sigma_xy=45.0, sigma_z=15.0, safety_factor=2.0, process="cnc"
    )
    assert res_cnc["ok"] is True
    assert res_cnc["sigma_dir_mpa"] == pytest.approx(45.0)

    # Thin 0.6 mm blade fails min_ligament_mm=0.9
    thin = _box(20.0, 0.6, 10.0)
    res_thin = SC.check_cross_sections(thin, axis="X", min_ligament_mm=0.9)
    assert res_thin["ok"] is False
    assert res_thin["worst_ligament"]["min_ligament_mm"] == pytest.approx(0.6, abs=0.02)


# --------------------------------------------------------------------------
# SC2 — Concave sharp edges & fillet r/t audit
# --------------------------------------------------------------------------

def test_sc2_l_bracket_sharp_undersized_and_passing_fillets():
    t = 3.0
    l_sharp = _poly_prism_xy([(0, 0), (20, 0), (20, t), (t, t), (t, 20), (0, 20)], 10.0)

    res_sharp = SC.check_concave_edges(l_sharp, min_r_over_t=0.25)
    assert res_sharp["ok"] is False
    assert res_sharp["sharp_concave_count"] == 1
    assert res_sharp["worst_r_over_t"] == pytest.approx(0.0)
    assert res_sharp["flagged"][0]["local_thickness_mm"] == pytest.approx(3.0, abs=0.05)

    def _root_edge(bb):
        return (
            abs(bb[0] - t) < 0.05 and abs(bb[3] - t) < 0.05
            and abs(bb[1] - t) < 0.05 and abs(bb[4] - t) < 0.05
        )

    # Undersized fillet r=0.5 -> r/t = 0.1667 < 0.25 -> FAIL
    l_small = _fillet_edges(l_sharp, 0.5, _root_edge)
    res_small = SC.check_concave_edges(l_small, min_r_over_t=0.25)
    assert res_small["ok"] is False
    assert res_small["sharp_concave_count"] == 0
    assert res_small["worst_r_over_t"] == pytest.approx(0.5 / 3.0, rel=0.05)

    # Passing fillet r=1.5 -> r/t = 0.50 >= 0.25 -> PASS
    l_good = _fillet_edges(l_sharp, 1.5, _root_edge)
    res_good = SC.check_concave_edges(l_good, min_r_over_t=0.25)
    assert res_good["ok"] is True
    assert res_good["sharp_concave_count"] == 0
    assert res_good["worst_r_over_t"] == pytest.approx(0.5, rel=0.05)

    # Regression: ultra-sharp 2 deg re-entrant V-notch crack (sin(2 deg) ~ 0.035 < 0.05)
    # MUST be flagged as a sharp concave edge, while a 2 deg convex knife edge MUST NOT.
    dx = 10.0 * math.tan(math.radians(1.0))
    v_crack = _poly_prism_xy(
        [(0, 0), (20, 0), (20, 20), (10 + dx, 20), (10, 10), (10 - dx, 20), (0, 20)],
        10.0,
    )
    res_crack = SC.check_concave_edges(v_crack, min_r_over_t=0.25)
    assert res_crack["ok"] is False
    assert res_crack["sharp_concave_count"] == 1

    convex_knife = _poly_prism_xy([(0, 0), (10, -dx), (10, dx)], 10.0)
    res_knife = SC.check_concave_edges(convex_knife, min_r_over_t=0.25)
    assert res_knife["ok"] is True
    assert res_knife["sharp_concave_count"] == 0

    # Regression: a round M3 hole split into 4 x 90 deg seam arcs (e.g. from quadrant unions
    # or STEP round-trips) must be recognized as a full hole (360 deg merged) and NOT flagged
    # as 4 concave cylindrical fillets.
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse

    q_cyl = _cyl_z(1.75, 12.0, z0=-1.0)
    q1 = _box(10.0, 10.0, 10.0, x0=0.0, y0=0.0).cut(q_cyl)
    q2 = _box(10.0, 10.0, 10.0, x0=-10.0, y0=0.0).cut(q_cyl)
    q3 = _box(10.0, 10.0, 10.0, x0=-10.0, y0=-10.0).cut(q_cyl)
    q4 = _box(10.0, 10.0, 10.0, x0=0.0, y0=-10.0).cut(q_cyl)
    # Fuse without UnifySameDomain so the 4 x 90 deg cylindrical faces remain split
    fused = q1.to_ocp()
    for part_q in (q2, q3, q4):
        op = BRepAlgoAPI_Fuse(fused, part_q.to_ocp())
        op.Build()
        fused = op.Shape()
    split_hole_plate = Solid(fused)
    res_split = SC.check_concave_edges(split_hole_plate, min_r_over_t=0.25)
    assert res_split["ok"] is True
    assert res_split["concave_count"] == 0


def test_sc2_keyway_hub_sharp_vs_filleted():
    # Hub OD=24 (R=12), bore ID=10 (r=5), rectangular keyway width=3, depth=1.5 into +X
    hub_sharp = (
        _cyl_z(12.0, 15.0)
        .cut(_cyl_z(5.0, 17.0, z0=-1.0))
        .cut(_box(2.5, 3.0, 17.0, x0=4.0, y0=-1.5, z0=-1.0))
    )
    res_sharp = SC.check_concave_edges(hub_sharp, min_r_over_t=0.25)
    assert res_sharp["ok"] is False
    assert res_sharp["sharp_concave_count"] == 2

    # Fillet both internal keyway corners at X=6.5, Y=±1.5 (local hub wall t=5.5 -> r=1.45 gives r/t>=0.26)
    hub_filleted = _fillet_edges(
        hub_sharp,
        1.45,
        lambda bb: abs(bb[0] - 6.5) < 0.1 and abs(bb[3] - 6.5) < 0.1 and abs(bb[1] - bb[4]) < 0.1,
    )
    res_ok = SC.check_concave_edges(hub_filleted, min_r_over_t=0.25)
    assert res_ok["ok"] is True
    assert res_ok["sharp_concave_count"] == 0


def test_sc2_downward_chamfer_exclusion_and_torus_fillet():
    # Inverted L-bracket (vertical wall + overhanging shelf) with 1.0 mm 45° downward chamfer
    inv_l_chamfer = _poly_prism_xz(
        [(0, 0), (4, 0), (4, 7), (5, 8), (12, 8), (12, 12), (0, 12)],
        y0=0.0,
        width_y=10.0,
    )
    res_excl = SC.check_concave_edges(inv_l_chamfer, exclude_downward_chamfers=True, bed_z=0.0)
    assert res_excl["ok"] is True
    assert res_excl["excluded_chamfer_count"] == 2
    assert len(res_excl["excluded_chamfers"]) == 2

    res_incl = SC.check_concave_edges(inv_l_chamfer, exclude_downward_chamfers=False, bed_z=0.0)
    assert res_incl["ok"] is False
    assert res_incl["sharp_concave_count"] == 2

    # Illegal 60-degree downward overhang bevel (nz = -0.866 < -sin(45)) must NOT be excluded
    run_60 = 1.0 * math.tan(math.radians(60.0))
    inv_l_60 = _poly_prism_xz(
        [(0, 0), (4, 0), (4, 7), (4 + run_60, 8), (12, 8), (12, 12), (0, 12)],
        y0=0.0,
        width_y=10.0,
    )
    res_60 = SC.check_concave_edges(inv_l_60, exclude_downward_chamfers=True, bed_z=0.0)
    assert res_60["ok"] is False
    assert res_60["excluded_chamfer_count"] == 0
    assert res_60["sharp_concave_count"] == 2

    # Regression: a sharp 90 deg downward V-groove formed by two 45 deg faces must NOT be
    # suppressed by exclude_downward_chamfers=True.
    down_v_groove = _poly_prism_xz(
        [(0, 0), (4, 0), (5, 1), (6, 0), (10, 0), (10, 6), (0, 6)],
        y0=0.0,
        width_y=10.0,
    )
    res_vg = SC.check_concave_edges(down_v_groove, exclude_downward_chamfers=True, bed_z=0.0)
    assert res_vg["ok"] is False
    assert res_vg["sharp_concave_count"] == 1
    assert res_vg["excluded_chamfer_count"] == 0

    # Boss on plate with concave toroidal fillet at base (Z=3.0)
    plate_boss = _box(24.0, 24.0, 3.0, x0=-12.0, y0=-12.0, z0=0.0).union(
        _cyl_z(4.0, 8.0, z0=3.0)
    )
    ring_pred = lambda bb: abs(bb[2] - 3.0) < 0.05 and abs(bb[5] - 3.0) < 0.05 and (bb[3] - bb[0]) < 10.0
    small_torus = _fillet_edges(plate_boss, 0.3, ring_pred)
    res_t_bad = SC.check_concave_edges(small_torus, min_r_over_t=0.25)
    assert res_t_bad["ok"] is False
    assert any(f["kind"] == "concave_toroidal_fillet" for f in res_t_bad["flagged"])

    good_torus = _fillet_edges(plate_boss, 1.2, ring_pred)
    res_t_ok = SC.check_concave_edges(good_torus, min_r_over_t=0.25)
    assert res_t_ok["ok"] is True
    assert any(f["kind"] == "concave_toroidal_fillet" for f in res_t_ok["all_concave"])


# --------------------------------------------------------------------------
# SC3 — Cantilever strain, profiles, orientation & measured root thickness
# --------------------------------------------------------------------------

def test_sc3_positive_controls_profiles_and_orientation():
    # Uniform PLA cantilever: L=10, t=2, y=1 -> eps=0.030 (FAIL)
    fail = SC.check_cantilever_strain(
        length_mm=10.0, thickness_mm=2.0, deflection_mm=1.0, eps_allow=0.015, safety_factor=2.0
    )
    assert fail["ok"] is False
    assert fail["eps_max"] == pytest.approx(0.030, rel=1e-4)
    assert fail["strain_ok"] is False

    # Increasing L to 20 -> eps=0.0075 (0.0075 * 2.0 == 0.015, PASS)
    ok_20 = SC.check_cantilever_strain(
        length_mm=20.0, thickness_mm=2.0, deflection_mm=1.0, eps_allow=0.015, safety_factor=2.0
    )
    assert ok_20["ok"] is True
    assert ok_20["eps_max"] == pytest.approx(0.0075, rel=1e-4)

    # Rotating arm_axis along +Z fails under FDM, passes under isotropic CNC
    z_fdm = SC.check_cantilever_strain(
        length_mm=20.0, thickness_mm=2.0, deflection_mm=1.0, arm_axis=(0.0, 0.0, 1.0), process="fdm"
    )
    assert z_fdm["ok"] is False
    assert z_fdm["strain_ok"] is True
    assert z_fdm["orientation_ok"] is False
    assert z_fdm["angle_from_z_deg"] == pytest.approx(0.0)

    z_cnc = SC.check_cantilever_strain(
        length_mm=20.0, thickness_mm=2.0, deflection_mm=1.0, arm_axis=(0.0, 0.0, 1.0), process="cnc"
    )
    assert z_cnc["ok"] is True

    # Profile comparison & nonlinear warning (y/L > 0.1)
    lin = SC.check_cantilever_strain(
        length_mm=15.0, thickness_mm=2.0, deflection_mm=1.6, profile="linear_taper", eps_allow=0.025, safety_factor=1.5
    )
    par = SC.check_cantilever_strain(
        length_mm=15.0, thickness_mm=2.0, deflection_mm=1.6, profile="parabolic", eps_allow=0.025, safety_factor=1.5
    )
    tri = SC.check_cantilever_strain(
        length_mm=15.0, thickness_mm=2.0, deflection_mm=1.6, profile="triangular_width", eps_allow=0.025, safety_factor=1.5
    )
    assert lin["nonlinear_warning"] is True
    assert par["eps_max"] < lin["eps_max"] < tri["eps_max"]


def test_sc3_measured_root_thickness_catches_silent_thinning():
    # Nominal 2.0 mm thick cantilever arm along +X, bending in Y
    arm_good = _box(20.0, 2.0, 8.0, x0=0.0, y0=-1.0, z0=0.0)
    res_good = SC.check_cantilever_strain(
        length_mm=20.0,
        thickness_mm=2.0,
        deflection_mm=1.0,
        shape_or_wp=arm_good,
        root_point=(1.0, 0.0, 4.0),
        bend_normal=(0.0, 1.0, 0.0),
    )
    assert res_good["ok"] is True
    assert res_good["root_thinned"] is False
    assert res_good["thickness_measured_mm"] == pytest.approx(2.0, abs=0.02)

    # Notched arm thinned to 1.4 mm at the root
    arm_thinned = arm_good.cut(_box(3.0, 0.6, 10.0, x0=0.0, y0=0.4, z0=-1.0))
    res_thin = SC.check_cantilever_strain(
        length_mm=20.0,
        thickness_mm=2.0,
        deflection_mm=1.0,
        shape_or_wp=arm_thinned,
        root_point=(1.0, 0.0, 4.0),
        bend_normal=(0.0, 1.0, 0.0),
    )
    assert res_thin["ok"] is False
    assert res_thin["root_thinned"] is True
    assert res_thin["thickness_measured_mm"] == pytest.approx(1.4, abs=0.05)

    # run_structural_check must rotate the default arm_axis=(1, 0, 0) when omitted under rotate_xyz
    rep_rot_default = SC.run_structural_check(
        arm_good,
        checks=["sc3"],
        cantilever={"length_mm": 20.0, "thickness_mm": 2.0, "deflection_mm": 1.0},
        rotate_xyz=(0.0, 90.0, 0.0),
        process="fdm",
    )
    assert rep_rot_default["ok"] is False
    assert rep_rot_default["checks"]["sc3"]["orientation_ok"] is False
    assert rep_rot_default["checks"]["sc3"]["angle_from_z_deg"] == pytest.approx(0.0, abs=1e-3)

    # Explicit root_point=None, bend_normal=None must not crash run_structural_check
    rep_none_root = SC.run_structural_check(
        arm_good,
        checks=["sc3"],
        cantilever={
            "length_mm": 20.0,
            "thickness_mm": 2.0,
            "deflection_mm": 1.0,
            "root_point": None,
            "bend_normal": None,
        },
    )
    assert rep_none_root["checks"]["sc3"]["ok"] is True
    assert rep_none_root["checks"]["sc3"]["thickness_measured_mm"] is None

    with pytest.raises(ValueError, match="root_point, and bend_normal"):
        SC.run_structural_check(
            arm_good,
            checks=["sc3"],
            cantilever={
                "length_mm": 20.0,
                "thickness_mm": 2.0,
                "deflection_mm": 1.0,
                "root_point": (1.0, 0.0, 4.0),
                "bend_normal": None,
            },
        )


# --------------------------------------------------------------------------
# SC4 — Fastener edge distance, bosses, pitch, teardrop apex & hex pocket
# --------------------------------------------------------------------------

def test_sc4_m3_edge_distance_fail_and_pass():
    # M3 clearance hole d_h=3.50 mm (r=1.75)
    plate = _box(30.0, 30.0, 4.0)
    # Centered 4.0 mm from X=0 free edge -> L_s = 2.25 mm (0.64 * d_h < 1.5 -> FAIL)
    bad = plate.cut(_cyl_z(1.75, 6.0, x=4.0, y=15.0, z0=-1.0))
    res_bad = SC.check_fastener_margins(bad)
    assert res_bad["ok"] is False
    assert len(res_bad["edge_violations"]) == 1
    assert len(res_bad["hard_edge_violations"]) == 1
    assert res_bad["holes"][0]["min_ligament_mm"] == pytest.approx(2.25, abs=0.05)
    assert res_bad["holes"][0]["ls_over_dh"] == pytest.approx(2.25 / 3.50, rel=0.03)

    # Relocated to 7.5 mm from X=0 free edge -> L_s = 5.75 mm (1.64 * d_h >= 1.5 -> PASS)
    good = plate.cut(_cyl_z(1.75, 6.0, x=7.5, y=15.0, z0=-1.0))
    res_good = SC.check_fastener_margins(good)
    assert res_good["ok"] is True
    assert res_good["holes"][0]["min_ligament_mm"] == pytest.approx(5.75, abs=0.05)
    assert res_good["holes"][0]["ls_over_dh"] == pytest.approx(5.75 / 3.50, rel=0.03)

    # Regression: hard_edge_violations (L_s < hard_min_ligament_factor * d_h = 1.0 * d_h)
    # must fail ok even when a caller relaxes min_ligament_factor below 1.0.
    plate_hard = plate.cut(_cyl_z(1.75, 6.0, x=4.9, y=15.0, z0=-1.0))  # L_s = 3.15 = 0.90 * d_h
    res_hard = SC.check_fastener_margins(plate_hard, min_ligament_factor=0.8)
    assert res_hard["ok"] is False
    assert len(res_hard["hard_edge_violations"]) == 1
    assert res_hard["holes"][0]["ok"] is False


def test_sc4_insert_boss_wall_and_hole_pitch_and_stepped_counterbore():
    # M3 heat-set insert bore (4.4 mm) in 6.0 mm OD boss -> w_boss=0.80 mm (FAIL)
    boss_bad = _box(24.0, 24.0, 2.0, x0=-12.0, y0=-12.0).union(
        _cyl_z(3.0, 8.0, z0=2.0)
    ).cut(_cyl_z(2.2, 7.0, z0=3.0))
    res_b_bad = SC.check_fastener_margins(boss_bad)
    assert res_b_bad["ok"] is False
    assert len(res_b_bad["boss_violations"]) == 1
    assert res_b_bad["boss_pairs"][0]["w_boss_mm"] == pytest.approx(0.80, abs=0.03)

    # Pure-B-Rep SC4 gates w_boss >= max(3*e, min_boss_wall_ratio * ID_bore) = 2.20 mm for a
    # 4.4 mm insert pocket (raise min_boss_wall_ratio when enforcing 0.5 * OD_insert = 2.50 mm).
    # Grown to 9.4 mm OD boss -> w_boss=2.50 mm >= 2.20 mm -> PASS
    boss_good = _box(24.0, 24.0, 2.0, x0=-12.0, y0=-12.0).union(
        _cyl_z(4.7, 8.0, z0=2.0)
    ).cut(_cyl_z(2.2, 7.0, z0=3.0))
    res_b_good = SC.check_fastener_margins(boss_good)
    assert res_b_good["ok"] is True
    assert res_b_good["boss_pairs"][0]["w_boss_mm"] == pytest.approx(2.50, abs=0.03)

    # Hole-to-hole pitch: two Ø3.5 holes at 8.0 mm pitch (< 10.5 mm -> FAIL) vs 12.0 mm (PASS)
    plate = _box(40.0, 30.0, 4.0)
    close_holes = plate.cut(_cyl_z(1.75, 6.0, x=14.0, y=15.0, z0=-1.0)).cut(
        _cyl_z(1.75, 6.0, x=22.0, y=15.0, z0=-1.0)
    )
    res_p_bad = SC.check_fastener_margins(close_holes)
    assert res_p_bad["ok"] is False
    assert len(res_p_bad["pitch_violations"]) == 1
    assert res_p_bad["pitch_violations"][0]["pitch_mm"] == pytest.approx(8.0, abs=0.05)

    spaced_holes = plate.cut(_cyl_z(1.75, 6.0, x=14.0, y=15.0, z0=-1.0)).cut(
        _cyl_z(1.75, 6.0, x=26.0, y=15.0, z0=-1.0)
    )
    assert SC.check_fastener_margins(spaced_holes)["ok"] is True

    # Coaxial stepped counterbore must NOT trigger a zero-pitch false positive
    cbore = _box(40.0, 40.0, 8.0).cut(_cyl_z(1.75, 10.0, x=20.0, y=20.0, z0=-1.0)).cut(
        _cyl_z(3.25, 3.0, x=20.0, y=20.0, z0=5.0)
    )
    res_cb = SC.check_fastener_margins(cbore)
    assert res_cb["ok"] is True
    assert len(res_cb["pitch_violations"]) == 0

    # Regression: rotated bossed plate must use exact OCCT cylinder axis (not 4-decimal rounded
    # hole_finder axis) so rays near the plate/boss step plane don't graze the step face.
    bossed_plate = (
        _box(30.0, 30.0, 2.0, x0=-15.0, y0=-15.0, z0=0.0)
        .union(_cyl_z(4.7, 8.0, x=0.0, y=0.0, z0=2.0))
        .cut(_cyl_z(2.2, 12.0, x=0.0, y=0.0, z0=-1.0))
    )
    bossed_rot = bossed_plate.rotate("X", 35.0).rotate("Z", 50.0)
    res_rot = SC.check_fastener_margins(bossed_rot)
    assert res_rot["ok"] is True
    assert res_rot["holes"][0]["min_ligament_mm"] == pytest.approx(12.8, abs=0.1)

    # Regression: thin (0.2 mm <= 0.25 mm) bottom AND top base flanges beneath/above a tall
    # coaxial boss must still be probed so near-edge violations (L_s = 2.5 < 6.0 mm) fail.
    thin_bot = (
        _box(30.0, 30.0, 0.2, x0=0.0, y0=0.0, z0=0.0)
        .union(_cyl_z(4.0, 9.8, x=4.5, y=15.0, z0=0.2))
        .cut(_cyl_z(2.0, 12.0, x=4.5, y=15.0, z0=-1.0))
    )
    res_tb = SC.check_fastener_margins(thin_bot)
    assert res_tb["ok"] is False
    assert res_tb["holes"][0]["min_ligament_mm"] == pytest.approx(2.5, abs=0.05)

    thin_top = (
        _box(30.0, 30.0, 0.2, x0=0.0, y0=0.0, z0=9.8)
        .union(_cyl_z(4.0, 9.8, x=4.5, y=15.0, z0=0.0))
        .cut(_cyl_z(2.0, 12.0, x=4.5, y=15.0, z0=-1.0))
    )
    res_tt = SC.check_fastener_margins(thin_top)
    assert res_tt["ok"] is False
    assert res_tt["holes"][0]["min_ligament_mm"] == pytest.approx(2.5, abs=0.05)


def test_sc4_horizontal_teardrop_apex_thinning_and_hex_pocket():
    pytest.importorskip("build123d")
    from vibe_cading.mechanical.holes import TeardropHole

    # Horizontal teardrop along Y: nominal d=3.7 -> with fdm_standard free.radial=0.15 -> r=2.0, d_h=4.0
    # Circular crown at z_c + 2.0; 45° apex at z_c + 2*sqrt(2) = z_c + 2.8284
    # Place center at z_c = 10.0 in block of height 18.5:
    # - Distance from circle crown to top (Z=18.5) = 6.50 mm >= 1.5 * 4.0 = 6.00 mm (would PASS!)
    # - Distance from teardrop apex to top (Z=18.5) = 18.5 - 12.8284 = 5.6716 mm < 6.00 mm (FAILS!)
    block = _box(30.0, 10.0, 18.5, x0=-15.0, y0=-5.0, z0=0.0)
    td_cutter = (
        TeardropHole(diameter=3.7, depth=12.0, profile="fdm_standard")
        .to_cutter()
        .rotate("X", 90.0)
        .translate((0.0, 6.0, 10.0))
    )
    td_part = block.cut(td_cutter)
    res_td = SC.check_fastener_margins(td_part)
    assert res_td["ok"] is False
    assert len(res_td["holes"]) == 1
    h_td = res_td["holes"][0]
    assert h_td["is_teardrop"] is True
    assert h_td["apex_radius_mm"] == pytest.approx(2.0 * math.sqrt(2.0), rel=0.02)
    assert h_td["apex_ligament_mm"] == pytest.approx(18.5 - (10.0 + 2.0 * math.sqrt(2.0)), abs=0.08)
    assert h_td["min_ligament_mm"] < 6.0

    # Regression: horizontal teardrop inside a coaxial round boss (OD=8.0, R=4.0) has circular
    # crown wall 2.0 mm (would pass 0.5*4.0), but +Z apex wall is only 4.0 - 2*sqrt(2) = 1.17 mm
    # (< 2.0 mm AND < 3*line_width=1.35 mm) -> MUST fail boss_violations and report apex_ligament_mm!
    td_boss = (
        _cyl_z(4.0, 10.0, z0=-5.0)
        .rotate("X", 90.0)
        .cut(TeardropHole(diameter=3.7, depth=12.0, profile="fdm_standard").to_cutter().rotate("X", 90.0).translate((0.0, 6.0, 0.0)))
    )
    res_td_boss = SC.check_fastener_margins(td_boss)
    assert res_td_boss["ok"] is False
    assert len(res_td_boss["boss_violations"]) == 1
    assert res_td_boss["boss_pairs"][0]["w_boss_mm"] == pytest.approx(
        4.0 - 2.0 * math.sqrt(2.0), abs=0.06
    )
    assert res_td_boss["holes"][0]["apex_ligament_mm"] == pytest.approx(
        4.0 - 2.0 * math.sqrt(2.0), abs=0.06
    )

    # Regular hex-nut pocket (af=6.0 -> circumradius=6/sqrt(3)=3.464, d_circum=6.928)
    r_hex = 6.0 / math.sqrt(3.0)
    hex_pts = [
        (5.5 + r_hex * math.cos(k * math.pi / 3.0), 15.0 + r_hex * math.sin(k * math.pi / 3.0))
        for k in range(6)
    ]
    hex_cutter = _poly_prism_xy(hex_pts, 6.0, z0=-1.0)
    hex_plate = _box(30.0, 30.0, 4.0).cut(hex_cutter)
    res_hex = SC.check_fastener_margins(hex_plate)
    assert res_hex["ok"] is False
    assert any(h["kind"] == "hex_pocket" for h in res_hex["holes"])
    h_hex = next(h for h in res_hex["holes"] if h["kind"] == "hex_pocket")
    # Outermost vertex at x = 5.5 - 3.464 = 2.036 mm from X=0 free edge
    assert h_hex["min_ligament_mm"] == pytest.approx(5.5 - r_hex, abs=0.1)


def test_sc4_rotated_hex_diagonal_cyl_irregular_6gon_and_obround_slot():
    # 1. Rotated regular hex pockets at 0, 30, 45, -45, 60 deg must never drop or distort depth
    r_hex = 6.0 / math.sqrt(3.0)
    hex_pts = [
        (r_hex * math.cos(k * math.pi / 3.0), r_hex * math.sin(k * math.pi / 3.0))
        for k in range(6)
    ]
    base_hex_block = _box(30.0, 30.0, 10.0, x0=-15.0, y0=-15.0, z0=-5.0).cut(
        _poly_prism_xy(hex_pts, 12.0, z0=-6.0)
    )
    for rz in (0.0, 30.0, 45.0, -45.0, 60.0):
        rotated = base_hex_block.rotate("X", 90.0).rotate("Z", rz)
        res_rot = SC.check_fastener_margins(rotated)
        hexes = [h for h in res_rot["holes"] if h["kind"] == "hex_pocket"]
        assert len(hexes) == 1, f"Hex pocket dropped at rz={rz}"
        assert hexes[0]["depth_mm"] == pytest.approx(10.0, abs=0.05)

    # 2. Diagonal 10 mm deep cylinder (X=90, Z=-45) reports true 10.0 mm depth (not 14.0 mm AABB)
    diag_cyl = (
        _box(30.0, 30.0, 10.0, x0=-15.0, y0=-15.0, z0=-5.0)
        .cut(_cyl_z(2.0, 12.0, z0=-6.0))
        .rotate("X", 90.0)
        .rotate("Z", -45.0)
    )
    res_dc = SC.check_fastener_margins(diag_cyl)
    assert len(res_dc["holes"]) == 1
    assert res_dc["holes"][0]["depth_mm"] == pytest.approx(10.0, abs=0.05)

    # 3. Irregular 6-gon (symmetric chamfered square) must NOT be misclassified as a hex_pocket
    chamf_sq = _poly_prism_xy(
        [(10.0, 10.0), (13.5, 10.0), (16.0, 12.5), (16.0, 16.0), (12.5, 16.0), (10.0, 13.5)],
        6.0,
        z0=-1.0,
    )
    res_irreg = SC.check_fastener_margins(_box(30.0, 30.0, 4.0).cut(chamf_sq))
    assert not any(h["kind"] == "hex_pocket" for h in res_irreg["holes"])

    # 4. Obround slot (12x4 mm, R=2.0 ends at x=9 and x=21) + nearby cutout at x=[24, 26]:
    #    must NOT classify slot ends as teardrop_hole or fabricate cross-slot ligaments.
    slot = (
        _box(12.0, 4.0, 6.0, x0=9.0, y0=13.0, z0=-1.0)
        .union(_cyl_z(2.0, 6.0, x=9.0, y=15.0, z0=-1.0))
        .union(_cyl_z(2.0, 6.0, x=21.0, y=15.0, z0=-1.0))
    )
    cutout = _box(2.0, 8.0, 6.0, x0=24.0, y0=11.0, z0=-1.0)
    slotted_plate = _box(30.0, 30.0, 4.0).cut(slot).cut(cutout)
    res_slot = SC.check_fastener_margins(slotted_plate)
    assert not any(h["is_teardrop"] for h in res_slot["holes"])
    left_end = min(res_slot["holes"], key=lambda h: h["center"]["x"])
    # True nearest wall from x=9 end (R=2.0) is X=0 free edge -> L_s = 7.0 mm
    assert left_end["min_ligament_mm"] == pytest.approx(7.0, abs=0.1)

    # 5. Through-hole spanning a thin 1.5 mm base flange near an edge + tall OD=8 boss:
    #    boss wall passes (2.0 mm), but thin base flange edge ligament (2.5 mm < 6.0 mm) MUST fail.
    flange_boss = (
        _box(30.0, 30.0, 1.5, x0=0.0, y0=0.0, z0=0.0)
        .union(_cyl_z(4.0, 8.5, x=4.5, y=15.0, z0=1.5))
        .cut(_cyl_z(2.0, 12.0, x=4.5, y=15.0, z0=-1.0))
    )
    res_fb = SC.check_fastener_margins(flange_boss)
    assert res_fb["ok"] is False
    assert len(res_fb["edge_violations"]) == 1
    assert res_fb["holes"][0]["min_ligament_mm"] == pytest.approx(2.5, abs=0.05)

    # 6. Disconnected coaxial top/bottom counterbores (merged by hole_finder) MUST still measure L_s
    two_cbore = (
        _box(30.0, 30.0, 10.0, x0=0.0, y0=0.0, z0=0.0)
        .cut(_cyl_z(1.75, 12.0, x=6.0, y=15.0, z0=-1.0))
        .cut(_cyl_z(3.1, 1.0, x=6.0, y=15.0, z0=0.0))
        .cut(_cyl_z(3.1, 1.0, x=6.0, y=15.0, z0=9.0))
    )
    res_tcb = SC.check_fastener_margins(two_cbore)
    cb_holes = [h for h in res_tcb["holes"] if abs(h["diameter_mm"] - 6.2) < 0.2]
    assert len(cb_holes) == 1
    # Center x=6.0, radius=3.1 -> L_s = 2.9 mm (< 1.5 * 6.2 = 9.3 mm -> FAIL)
    assert cb_holes[0]["min_ligament_mm"] == pytest.approx(2.9, abs=0.08)
    assert res_tcb["ok"] is False


# --------------------------------------------------------------------------
# SC5 — Load-axis orientation, ManufacturingIntent integration & interlocks
# --------------------------------------------------------------------------

def test_sc5_load_axis_and_manufacturing_intent():
    # Vertical hook along +Z -> alpha=0 deg (FAIL under FDM), rotated into XY -> 90 deg (PASS)
    bad = SC.check_load_axis([("hook_bend", (0.0, 0.0, 1.0))], process="fdm")
    assert bad["ok"] is False
    assert bad["cases"][0]["angle_from_z_deg"] == pytest.approx(0.0)

    good_rot = SC.check_load_axis(
        [("hook_bend", (0.0, 0.0, 1.0))], process="fdm", rotate_xyz=(90.0, 0.0, 0.0)
    )
    assert good_rot["ok"] is True
    assert good_rot["cases"][0]["angle_from_z_deg"] == pytest.approx(90.0)

    good_cnc = SC.check_load_axis([("hook_bend", (0.0, 0.0, 1.0))], process="cnc")
    assert good_cnc["ok"] is True

    # ManufacturingIntent auto-extracts process and load_cases into run_structural_check
    box = _box(12.0, 12.0, 12.0)
    intent_fdm = ManufacturingIntent(
        part=PartIdentity(name="z_bracket"),
        tolerances=ToleranceContract(baked_in=True, process="fdm"),
        structural=StructuralIntent(
            load_cases=(
                LoadCase(
                    label="primary_tension",
                    kind="tension",
                    axis=(0.0, 0.0, 1.0),
                    reason="pull test",
                ),
                LoadCase(
                    label="bolt_clamp",
                    kind="compression",
                    axis=(0.0, 0.0, 1.0),
                    reason="benign compression",
                ),
            )
        ),
    )
    rep_fdm = SC.run_structural_check(box, manufacturing_intent=intent_fdm)
    assert "sc5" in rep_fdm["checks"]
    assert rep_fdm["checks"]["sc5"]["load_axis"]["cases"][1]["ok"] is True  # compression benign
    assert rep_fdm["checks"]["sc5"]["ok"] is False  # tension along +Z fails
    assert rep_fdm["ok"] is False

    # Same intent with process="cnc" passes automatically
    intent_cnc = ManufacturingIntent(
        part=PartIdentity(name="cnc_bracket"),
        tolerances=ToleranceContract(baked_in=True, process="cnc"),
        structural=intent_fdm.structural,
    )
    rep_cnc = SC.run_structural_check(box, manufacturing_intent=intent_cnc)
    assert rep_cnc["parameters"]["process"] == "cnc"
    assert rep_cnc["checks"]["sc5"]["ok"] is True
    assert rep_cnc["ok"] is True


def test_sc5_kinematic_interlock_seated_short_and_wedged():
    # Male hook barb: arm in X=[0, 10], barb protruding +Z at X=[8, 10], Z=[2, 4]
    male = _box(10.0, 4.0, 2.0, x0=0.0, y0=-2.0, z0=0.0).union(
        _box(2.0, 4.0, 2.0, x0=8.0, y0=-2.0, z0=2.0)
    )

    # 1. Properly overlapping keeper: ledge at X=[5.5, 7.5], Z=[2.2, 4.2] (0.5 mm seated gap from barb)
    # Pulling male in -X moves barb X=[8,10] right through keeper X=[5.5,7.5] -> peak_release > 0!
    keeper_good = _box(2.0, 4.0, 2.0, x0=5.5, y0=-2.0, z0=2.2)
    res_good = SC.check_interlock(
        male, keeper_good, release_axis=(-1.0, 0.0, 0.0), max_travel_mm=5.0, step_mm=0.25
    )
    assert res_good["ok"] is True
    assert res_good["seated_ok"] is True
    assert res_good["interlock_ok"] is True
    assert res_good["seated_volume_mm3"] == pytest.approx(0.0, abs=1e-4)
    assert res_good["peak_release_volume_mm3"] > 5.0

    # 2. Keeper 0.5 mm short of barb (Z=[4.5, 6.5], barb ends at Z=4.0) -> peak_release == 0 (FAIL)
    keeper_short = _box(2.0, 4.0, 2.0, x0=5.5, y0=-2.0, z0=4.5)
    res_short = SC.check_interlock(
        male, keeper_short, release_axis=(-1.0, 0.0, 0.0), max_travel_mm=5.0, step_mm=0.25
    )
    assert res_short["ok"] is False
    assert res_short["seated_ok"] is True
    assert res_short["interlock_ok"] is False
    assert res_short["peak_release_volume_mm3"] == pytest.approx(0.0, abs=1e-4)

    # 3. Wedged seated keeper overlapping the barb at rest (X=[7.5, 9.5], Z=[2.2, 4.2]) -> FAIL
    keeper_wedged = _box(2.0, 4.0, 2.0, x0=7.5, y0=-2.0, z0=2.2)
    res_wedged = SC.check_interlock(
        male, keeper_wedged, release_axis=(-1.0, 0.0, 0.0), max_travel_mm=5.0, step_mm=0.25
    )
    assert res_wedged["ok"] is False
    assert res_wedged["seated_ok"] is False
    assert res_wedged["seated_volume_mm3"] > 1.0


# --------------------------------------------------------------------------
# Real-part smoke tests, validation errors & CLI subprocess tests
# --------------------------------------------------------------------------

def test_real_parts_smoke_and_validation_errors():
    pytest.importorskip("build123d")
    from vibe_cading.lego.technic_beam import LegoTechnicBeam
    from vibe_cading.mechanical.enclosures.cable_clip import CableClip

    clip = CableClip().solid
    rep_clip = SC.run_structural_check(clip, axes=["X", "Y"])
    assert set(rep_clip["checks"]) == {"sc1", "sc2", "sc4"}
    assert "axes" in rep_clip["checks"]["sc1"]
    assert rep_clip["bbox_print_frame"]["zmin"] == pytest.approx(0.0, abs=1e-4)

    beam = LegoTechnicBeam(length_in_studs=3).solid
    rep_beam = SC.run_structural_check(beam, axis="X")
    assert rep_beam["checks"]["sc1"]["station_count"] >= 5
    assert rep_beam["checks"]["sc4"]["hole_count"] >= 3

    box = _box(10.0, 10.0, 10.0)
    for bad_kw in (
        {"step": 0.0},
        {"min_r_over_t": -0.1},
        {"safety_factor": 0.0},
        {"process": "laser"},
        {"checks": ["bogus"]},
        {"checks": ["sc3"]},
        {"checks": ["sc5"]},
        {"force_n": -5.0},
        {"step": True},
    ):
        with pytest.raises(ValueError):
            SC.run_structural_check(box, **bad_kw)


def test_cli_help_fast_and_json_pass_fail(tmp_path):
    t0 = time.monotonic()
    proc_help = subprocess.run(
        [sys.executable, "vibe_cading/tools/structural_check.py", "--help"],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert proc_help.returncode == 0
    assert "--min-r-over-t" in proc_help.stdout
    assert (time.monotonic() - t0) < 3.0

    # Clean box STEP -> exit 0
    ok_step = tmp_path / "box.step"
    _box(12.0, 12.0, 12.0).export_step(ok_step)
    proc_ok = subprocess.run(
        [sys.executable, "vibe_cading/tools/structural_check.py", str(ok_step), "--json"],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert proc_ok.returncode == 0
    payload_ok = json.loads(proc_ok.stdout)
    assert payload_ok["ok"] is True
    assert set(payload_ok["checks"]) == {"sc1", "sc2", "sc4"}

    # Clean box with --load-axis 0 0 1 fails under FDM (exit 1), passes with --rotate 90 0 0 (exit 0)
    proc_z_fail = subprocess.run(
        [
            sys.executable, "vibe_cading/tools/structural_check.py", str(ok_step),
            "--load-axis", "0", "0", "1", "--json",
        ],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert proc_z_fail.returncode == 1
    assert json.loads(proc_z_fail.stdout)["checks"]["sc5"]["ok"] is False

    proc_z_rot = subprocess.run(
        [
            sys.executable, "vibe_cading/tools/structural_check.py", str(ok_step),
            "--load-axis", "0", "0", "1", "--rotate", "90", "0", "0", "--json",
        ],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert proc_z_rot.returncode == 0
    assert json.loads(proc_z_rot.stdout)["checks"]["sc5"]["ok"] is True

    # Sharp L-bracket STEP -> exit 1
    bad_step = tmp_path / "sharp_l.step"
    _poly_prism_xy([(0, 0), (20, 0), (20, 3), (3, 3), (3, 20), (0, 20)], 10.0).export_step(bad_step)
    proc_bad = subprocess.run(
        [sys.executable, "vibe_cading/tools/structural_check.py", str(bad_step), "--json"],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert proc_bad.returncode == 1
    assert json.loads(proc_bad.stdout)["checks"]["sc2"]["ok"] is False

    # Missing STEP prints clean error without traceback
    proc_err = subprocess.run(
        [sys.executable, "vibe_cading/tools/structural_check.py", str(tmp_path / "missing.step")],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert proc_err.returncode == 1
    assert "error:" in proc_err.stderr
    assert "Traceback" not in proc_err.stderr
