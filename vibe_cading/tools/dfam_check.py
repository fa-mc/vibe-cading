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

#!/usr/bin/env python3
"""DfAM-FDM geometric verification CLI and library for vibe-cading / STEP parts.

Implements the tool-neutral FDM verification suite defined in
``vibe/skills/dfam-fdm/references/verification.md`` against exact B-Rep
geometry (with per-face tessellation only where analytic checks do not apply):

* **topology** — contiguous solid count check (``solids == expected_solids``)
* **C1** — overhang map (exact analytic planes + Z-cones; tessellated curves)
* **C2** — bridge spans (inner-wire rejection, tagged-edge support & strand sweep)
* **C3** — minimum wall / pin / floor thickness (exact B-Rep ray-casting)
* **C3b** — small cylindrical holes (via ``hole_finder``)
* **C4** — layer-grid alignment (advisory by default; ``--strict-grid`` to gate)
* **C5** — floating islands (layer-by-layer exact-bbox slab check)

Note: This module deliberately defines **no public classes** so AST crawlers
(``engine_api.json``) never catalog CLI internals as CAD model classes.

Usage::

    python3 vibe_cading/tools/dfam_check.py vibe_cading.lego.technic_beam.LegoTechnicBeam
    python3 vibe_cading/tools/dfam_check.py part.step --rotate 90 0 0 --json
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from vibe_cading.tools.model_loader import (  # noqa: E402
    load_target_solid,
    parse_params,
)

ALL_CHECKS: tuple[str, ...] = ("topology", "c1", "c2", "c3", "c3b", "c4", "c5")


def _require_positive(name: str, value: float | int) -> None:
    if isinstance(value, bool) or value <= 0:
        raise ValueError(f"{name} must be > 0, got {value!r}")


def exact_bbox(shape_or_wp: Any) -> tuple[float, float, float, float, float, float]:
    """Return exact B-Rep bounds ``(xmin, ymin, zmin, xmax, ymax, zmax)``.

    Delegates to :meth:`Solid.bounding_box` (exact ``BRepBndLib.AddOptimal_s``).
    """
    from vibe_cading.tools.step_primitives import as_solid

    bb = as_solid(shape_or_wp, label="shape").bounding_box()
    return (bb.xmin, bb.ymin, bb.zmin, bb.xmax, bb.ymax, bb.zmax)


def _occ_bbox(occ_shape: Any) -> tuple[float, float, float, float, float, float]:
    """Exact OCCT bounding box for an individual ``TopoDS_Shape`` / ``TopoDS_Face``."""
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib

    bb = Bnd_Box()
    BRepBndLib.AddOptimal_s(occ_shape, bb, False)
    if bb.IsVoid():
        raise ValueError("empty shape")
    return bb.Get()


def _orient_with_shift(
    shape_or_wp: Any,
    rotate_xyz: tuple[float, float, float] | None = None,
    bed_z: float = 0.0,
) -> tuple[Any, float]:
    """Rotate by optional ``(rx, ry, rz)``, shift minimum Z to ``bed_z``, and return ``(solid, shift_z)``."""
    from vibe_cading.tools.step_primitives import (
        as_solid,
        rotate_xyz as _apply_rotate_xyz,
    )

    solid = as_solid(shape_or_wp, label="shape")
    if rotate_xyz is not None:
        solid = _apply_rotate_xyz(solid, rotate_xyz)

    zmin = exact_bbox(solid)[2]
    shift_z = bed_z - zmin
    if abs(shift_z) > 1e-9:
        solid = solid.translate((0.0, 0.0, shift_z))
    else:
        shift_z = 0.0
    return solid, shift_z


def orient_to_print_frame(
    shape_or_wp: Any,
    rotate_xyz: tuple[float, float, float] | None = None,
    bed_z: float = 0.0,
):
    """Rotate by optional ``(rx, ry, rz)`` degrees and shift minimum Z to ``bed_z``."""
    return _orient_with_shift(shape_or_wp, rotate_xyz=rotate_xyz, bed_z=bed_z)[0]


def _pt_dict(vec: Any) -> dict[str, float]:
    if isinstance(vec, (tuple, list)):
        x, y, z = float(vec[0]), float(vec[1]), float(vec[2])
    elif hasattr(vec, "x"):
        x, y, z = float(vec.x), float(vec.y), float(vec.z)
    else:
        x, y, z = float(vec.X()), float(vec.Y()), float(vec.Z())
    return {"x": round(x, 3), "y": round(y, 3), "z": round(z, 3)}


def _assert_print_frame(solid: Any, bed_z: float) -> None:
    zmin = exact_bbox(solid)[2]
    if abs(zmin - bed_z) > 1e-6:
        raise ValueError(
            f"Shape not in print frame: zmin={zmin:.6f}, expected bed_z={bed_z:.6f}"
        )


def _iter_faces(occ_shape: Any) -> list[Any]:
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp
    from OCP.TopoDS import TopoDS
    from OCP.TopTools import TopTools_IndexedMapOfShape

    fmap = TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(occ_shape, TopAbs_FACE, fmap)
    return [TopoDS.Face_s(fmap.FindKey(i)) for i in range(1, fmap.Extent() + 1)]


def _face_geom_type(occ_face: Any) -> tuple[str, Any]:
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_SurfaceType as st

    names = {
        st.GeomAbs_Plane: "PLANE",
        st.GeomAbs_Cylinder: "CYLINDER",
        st.GeomAbs_Cone: "CONE",
        st.GeomAbs_Sphere: "SPHERE",
        st.GeomAbs_Torus: "TORUS",
        st.GeomAbs_BezierSurface: "BEZIER",
        st.GeomAbs_BSplineSurface: "BSPLINE",
        st.GeomAbs_SurfaceOfRevolution: "REVOLUTION",
        st.GeomAbs_SurfaceOfExtrusion: "EXTRUSION",
        st.GeomAbs_OffsetSurface: "OFFSET",
        st.GeomAbs_OtherSurface: "OTHER",
    }
    adaptor = BRepAdaptor_Surface(occ_face)
    return names.get(adaptor.GetType(), "OTHER"), adaptor


def _face_normal(occ_face: Any) -> tuple[float, float, float]:
    """Outward unit normal at face UV midpoint (respects ``TopAbs_REVERSED``)."""
    from OCP.BRepGProp import BRepGProp_Face
    from OCP.BRepTools import BRepTools
    from OCP.gp import gp_Pnt, gp_Vec

    u0, u1, v0, v1 = BRepTools.UVBounds_s(occ_face)
    pt = gp_Pnt()
    vn = gp_Vec()
    BRepGProp_Face(occ_face).Normal(0.5 * (u0 + u1), 0.5 * (v0 + v1), pt, vn)
    mag = math.sqrt(vn.X() ** 2 + vn.Y() ** 2 + vn.Z() ** 2)
    if mag == 0.0:
        return (0.0, 0.0, 0.0)
    return (vn.X() / mag, vn.Y() / mag, vn.Z() / mag)


def _face_area_and_center(occ_face: Any) -> tuple[float, tuple[float, float, float]]:
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    props = GProp_GProps()
    BRepGProp.SurfaceProperties_s(occ_face, props)
    com = props.CentreOfMass()
    return float(props.Mass()), (float(com.X()), float(com.Y()), float(com.Z()))


# --------------------------------------------------------------------------
# C1 — Overhang map
# --------------------------------------------------------------------------

def check_overhangs(
    shape_or_wp: Any,
    *,
    max_overhang_deg: float = 45.0,
    bed_z: float = 0.0,
    tol: float = 0.05,
    eps: float = 1e-6,
) -> dict[str, Any]:
    """C1 overhang check: exact for planes and Z-cones, tessellated for curves."""
    from vibe_cading.geometry.solid import _tessellate_occ_shape
    from vibe_cading.tools.step_primitives import as_solid

    if isinstance(max_overhang_deg, bool) or not (0.0 < max_overhang_deg < 90.0):
        raise ValueError(f"max_overhang_deg must be in (0, 90), got {max_overhang_deg!r}")
    _require_positive("tol", tol)
    if eps < 0:
        raise ValueError(f"eps must be >= 0, got {eps!r}")

    solid = as_solid(shape_or_wp, label="shape")
    _assert_print_frame(solid, bed_z)

    limit = -math.sin(math.radians(max_overhang_deg)) - eps
    non_bridge_area = 0.0
    horizontal_ceiling_area = 0.0
    regions: list[dict[str, Any]] = []

    for f in _iter_faces(solid.to_ocp()):
        gt, adaptor = _face_geom_type(f)
        if gt == "PLANE":
            nz = _face_normal(f)[2]
            cz = _occ_bbox(f)[2]
            if nz < limit:
                if nz < -0.999 and cz <= bed_z + 1e-6:
                    continue
                area, center = _face_area_and_center(f)
                if nz < -0.999:
                    horizontal_ceiling_area += area
                    rtype = "horizontal_ceiling"
                else:
                    non_bridge_area += area
                    rtype = "PLANE"
                regions.append({
                    "type": rtype,
                    "area_mm2": round(area, 4),
                    "z": round(cz, 4),
                    "center": _pt_dict(center),
                    "normal_z": round(float(nz), 4),
                })
            continue

        if gt == "CONE" and abs(adaptor.Cone().Axis().Direction().Z()) > 1.0 - 1e-6:
            nz = _face_normal(f)[2]
            if nz < limit:
                area, center = _face_area_and_center(f)
                non_bridge_area += area
                regions.append({
                    "type": "CONE",
                    "area_mm2": round(area, 4),
                    "z": round(center[2], 4),
                    "center": _pt_dict(center),
                    "normal_z": round(float(nz), 4),
                })
            continue

        verts, tris = _tessellate_occ_shape(f, tol)
        f_area = 0.0
        sum_x = sum_y = sum_z = sum_nz = 0.0
        for a, b, c in tris:
            ax, ay, az = verts[a]
            bx, by, bz = verts[b]
            cx, cy, cz = verts[c]
            abx, aby, abz = bx - ax, by - ay, bz - az
            acx, acy, acz = cx - ax, cy - ay, cz - az
            nx = aby * acz - abz * acy
            ny = abz * acx - abx * acz
            nz_raw = abx * acy - aby * acx
            twice = math.sqrt(nx * nx + ny * ny + nz_raw * nz_raw)
            if twice == 0.0:
                continue
            on_bed = max(az, bz, cz) <= bed_z + 1e-6
            nz = nz_raw / twice
            if nz < limit and not on_bed:
                tri_area = twice / 2.0
                f_area += tri_area
                sum_x += tri_area * (ax + bx + cx) / 3.0
                sum_y += tri_area * (ay + by + cy) / 3.0
                sum_z += tri_area * (az + bz + cz) / 3.0
                sum_nz += tri_area * nz
        if f_area > 1e-9:
            non_bridge_area += f_area
            regions.append({
                "type": gt,
                "area_mm2": round(f_area, 4),
                "z": round(sum_z / f_area, 4),
                "center": {
                    "x": round(sum_x / f_area, 3),
                    "y": round(sum_y / f_area, 3),
                    "z": round(sum_z / f_area, 3),
                },
                "normal_z": round(sum_nz / f_area, 4),
            })

    total_area = non_bridge_area + horizontal_ceiling_area
    return {
        "ok": non_bridge_area <= 1e-6,
        "max_overhang_deg": max_overhang_deg,
        "total_area_mm2": round(total_area, 4),
        "non_bridge_area_mm2": round(non_bridge_area, 4),
        "horizontal_ceiling_area_mm2": round(horizontal_ceiling_area, 4),
        "regions": regions,
    }


# --------------------------------------------------------------------------
# C2 — Bridge spans
# --------------------------------------------------------------------------

def _classify_edge_support(occ_edge, occ_face, solid_classifier, z_face: float) -> str:
    """Classify an outer edge of horizontal face *occ_face* as 'supported' or 'free'."""
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.BRepGProp import BRepGProp
    from OCP.gp import gp_Pnt, gp_Vec
    from OCP.GProp import GProp_GProps
    from OCP.TopAbs import TopAbs_IN, TopAbs_OUT

    adaptor = BRepAdaptor_Curve(occ_edge)
    t0 = adaptor.FirstParameter()
    t1 = adaptor.LastParameter()
    lprops = GProp_GProps()
    BRepGProp.LinearProperties_s(occ_edge, lprops)
    edge_len = float(lprops.Mass())
    if edge_len < 1e-9:
        return "free"

    delta = min(0.02, edge_len / 8.0)
    z_probe = z_face - delta * 0.5

    supported_hits = 0
    valid_samples = 0
    for frac in (0.05, 0.25, 0.5, 0.75, 0.95):
        t = t0 + (t1 - t0) * frac
        pt = gp_Pnt()
        tang = gp_Vec()
        adaptor.D1(t, pt, tang)
        mag = math.hypot(tang.X(), tang.Y())
        if mag < 1e-12:
            continue
        nx = -tang.Y() / mag
        ny = tang.X() / mag

        # Determine outward direction from the horizontal ceiling face in XY.
        u_out = None
        for probe_d in (delta, delta * 0.2):
            p_plus = gp_Pnt(pt.X() + nx * probe_d, pt.Y() + ny * probe_d, z_face)
            p_minus = gp_Pnt(pt.X() - nx * probe_d, pt.Y() - ny * probe_d, z_face)
            fc_plus = BRepClass_FaceClassifier(occ_face, p_plus, 1e-7)
            fc_minus = BRepClass_FaceClassifier(occ_face, p_minus, 1e-7)
            st_plus = fc_plus.State()
            st_minus = fc_minus.State()
            if st_plus == TopAbs_OUT and st_minus == TopAbs_IN:
                u_out = (nx, ny)
                break
            if st_minus == TopAbs_OUT and st_plus == TopAbs_IN:
                u_out = (-nx, -ny)
                break
        if u_out is None:
            continue

        valid_samples += 1
        test_pt = gp_Pnt(pt.X() + u_out[0] * delta, pt.Y() + u_out[1] * delta, z_probe)
        solid_classifier.Perform(test_pt, 1e-6)
        if solid_classifier.State() == TopAbs_IN:
            supported_hits += 1

    if valid_samples == 0:
        return "free"
    return "supported" if supported_hits == valid_samples else "free"


def _sample_edge_2d(occ_edge, tag: str) -> tuple[bool, tuple[float, float] | None, list[tuple[tuple[float, float], tuple[float, float], str]]]:
    """Return ``(is_line, unit_dir, tagged_2d_segments)`` for a horizontal wire edge."""
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.GeomAbs import GeomAbs_Line

    adaptor = BRepAdaptor_Curve(occ_edge)
    t0, t1 = adaptor.FirstParameter(), adaptor.LastParameter()
    ctype = adaptor.GetType()
    if ctype == GeomAbs_Line:
        p0 = adaptor.Value(t0)
        p1 = adaptor.Value(t1)
        dx, dy = p1.X() - p0.X(), p1.Y() - p0.Y()
        mag = math.hypot(dx, dy)
        if mag < 1e-12:
            return True, None, []
        return True, (dx / mag, dy / mag), [((p0.X(), p0.Y()), (p1.X(), p1.Y()), tag)]

    n_seg = 24
    pts: list[tuple[float, float]] = []
    for i in range(n_seg + 1):
        p = adaptor.Value(t0 + (t1 - t0) * i / n_seg)
        pts.append((p.X(), p.Y()))
    segs = [(pts[i], pts[i + 1], tag) for i in range(n_seg)]
    return False, None, segs


def _scanline_bridge_check(
    segments: list[tuple[tuple[float, float], tuple[float, float], str]],
    strand_dir: tuple[float, float],
    max_bridge_mm: float,
) -> tuple[bool, str, float]:
    """Sweep scanlines parallel to *strand_dir* across tagged 2D polygon segments."""
    dx, dy = strand_dir
    px, py = -dy, dx  # axis perpendicular to strands

    # Collect unique scanline coordinates at all vertices plus dense subdivisions
    # so we always test strictly between corners (no degenerate vertex hits).
    s_vals = set()
    for a, b, _tag in segments:
        s_vals.add(a[0] * px + a[1] * py)
        s_vals.add(b[0] * px + b[1] * py)
    sorted_s = sorted(s_vals)
    if len(sorted_s) < 2:
        return False, "degenerate_face", 0.0

    # Cluster nearly identical vertex s coordinates
    unique_s = [sorted_s[0]]
    for s in sorted_s[1:]:
        if s - unique_s[-1] > 1e-6:
            unique_s.append(s)

    probe_s: list[float] = []
    for i in range(len(unique_s) - 1):
        a_s, b_s = unique_s[i], unique_s[i + 1]
        n_sub = max(1, int(math.ceil((b_s - a_s) / 0.5)))
        for k in range(n_sub):
            probe_s.append(a_s + (b_s - a_s) * (k + 0.5) / n_sub)

    max_span = 0.0
    has_free_block = False
    has_span_exceed = False
    for s in probe_s:
        crossings: list[tuple[float, str]] = []
        for (ax, ay), (bx, by), tag in segments:
            sa = ax * px + ay * py
            sb = bx * px + by * py
            # Half-open interval test avoids double-counting shared vertices
            if (sa < s <= sb) or (sb < s <= sa):
                frac = (s - sa) / (sb - sa)
                cx = ax + frac * (bx - ax)
                cy = ay + frac * (by - ay)
                t_along = cx * dx + cy * dy
                crossings.append((t_along, tag))
        crossings.sort(key=lambda item: item[0])
        if len(crossings) < 2 or len(crossings) % 2 != 0:
            continue
        for i in range(0, len(crossings), 2):
            t0, tag0 = crossings[i]
            t1, tag1 = crossings[i + 1]
            span = t1 - t0
            if span > max_span:
                max_span = span
            if tag0 != "supported" or tag1 != "supported":
                has_free_block = True
            if span > max_bridge_mm + 1e-6:
                has_span_exceed = True

    if has_free_block:
        return False, "free_edge_blocks_strands", round(max_span, 4)
    if has_span_exceed:
        return False, "span_exceeds_limit", round(max_span, 4)
    return True, "ok", round(max_span, 4)


def check_bridges(
    shape_or_wp: Any,
    *,
    max_bridge_mm: float = 10.0,
    bed_z: float = 0.0,
) -> dict[str, Any]:
    """C2 bridge legality check on all horizontal downward ceilings above the bed."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.BRepTools import BRepTools
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_WIRE
    from OCP.TopExp import TopExp
    from OCP.TopoDS import TopoDS
    from OCP.TopTools import TopTools_IndexedMapOfShape
    from vibe_cading.tools.step_primitives import as_solid

    _require_positive("max_bridge_mm", max_bridge_mm)
    solid = as_solid(shape_or_wp, label="shape")
    _assert_print_frame(solid, bed_z)

    classifier = BRepClass3d_SolidClassifier(solid.to_ocp())
    ceilings: list[dict[str, Any]] = []
    failed_count = 0

    for f in _iter_faces(solid.to_ocp()):
        gt, _adaptor = _face_geom_type(f)
        if gt != "PLANE":
            continue
        if _face_normal(f)[2] >= -0.999:
            continue
        z_face = _occ_bbox(f)[2]
        if z_face <= bed_z + 1e-6:
            continue

        area, center_xyz = _face_area_and_center(f)
        center = _pt_dict(center_xyz)

        wire_map = TopTools_IndexedMapOfShape()
        TopExp.MapShapes_s(f, TopAbs_WIRE, wire_map)
        if wire_map.Extent() > 1:
            failed_count += 1
            ceilings.append({
                "z": round(z_face, 4),
                "area_mm2": round(area, 4),
                "center": center,
                "ok": False,
                "reason": "interior_free_edge",
                "span_mm": None,
            })
            continue

        outer_wire = BRepTools.OuterWire_s(f)
        edge_map = TopTools_IndexedMapOfShape()
        TopExp.MapShapes_s(outer_wire, TopAbs_EDGE, edge_map)
        outer_edges = [
            e
            for e in (TopoDS.Edge_s(edge_map.FindKey(k)) for k in range(1, edge_map.Extent() + 1))
            if not BRep_Tool.Degenerated_s(e)
        ]
        free_dirs: list[tuple[float, float]] = []
        non_straight_free = False
        supported_count = 0
        free_count = 0
        segments: list[tuple[tuple[float, float], tuple[float, float], str]] = []
        candidate_dirs: list[tuple[float, float]] = []

        for edge in outer_edges:
            tag = _classify_edge_support(edge, f, classifier, z_face)
            is_line, udir, edge_segs = _sample_edge_2d(edge, tag)
            segments.extend(edge_segs)
            if tag == "supported":
                supported_count += 1
            else:
                free_count += 1
                if not is_line or udir is None:
                    non_straight_free = True
                else:
                    free_dirs.append(udir)
            if is_line and udir is not None:
                candidate_dirs.append(udir)
                candidate_dirs.append((-udir[1], udir[0]))

        if free_count > 0 and supported_count <= 1:
            failed_count += 1
            ceilings.append({
                "z": round(z_face, 4),
                "area_mm2": round(area, 4),
                "center": center,
                "ok": False,
                "reason": "unsupported_cantilever",
                "span_mm": None,
            })
            continue

        if free_count > 0:
            if non_straight_free:
                failed_count += 1
                ceilings.append({
                    "z": round(z_face, 4),
                    "area_mm2": round(area, 4),
                    "center": center,
                    "ok": False,
                    "reason": "free_edge_blocks_strands",
                    "span_mm": None,
                })
                continue
            d0 = free_dirs[0]
            cos_tol = math.cos(math.radians(2.0))
            if any(abs(d0[0] * d[0] + d0[1] * d[1]) < cos_tol for d in free_dirs[1:]):
                failed_count += 1
                ceilings.append({
                    "z": round(z_face, 4),
                    "area_mm2": round(area, 4),
                    "center": center,
                    "ok": False,
                    "reason": "free_edge_blocks_strands",
                    "span_mm": None,
                })
                continue
            ok_face, reason, span_mm = _scanline_bridge_check(
                segments, d0, max_bridge_mm
            )
            if not ok_face:
                failed_count += 1
            ceilings.append({
                "z": round(z_face, 4),
                "area_mm2": round(area, 4),
                "center": center,
                "ok": ok_face,
                "reason": reason,
                "span_mm": span_mm,
            })
            continue

        # Zero free edges (enclosed ceiling / pocket / supported annulus):
        # evaluate every distinct direction to find the true minimum span.
        for k in range(36):
            ang = math.pi * k / 36.0
            candidate_dirs.append((math.cos(ang), math.sin(ang)))

        unique_dirs: list[tuple[float, float]] = []
        seen_angles: set[float] = set()
        for dx, dy in candidate_dirs:
            ang = math.atan2(dy, dx) % math.pi
            if ang > math.pi - 1e-6:
                ang = 0.0
            key = round(ang, 5)
            if key not in seen_angles:
                seen_angles.add(key)
                unique_dirs.append((dx, dy))

        best_pass: tuple[float, str] | None = None
        best_fail: tuple[float, str] | None = None
        for d in unique_dirs:
            ok_d, reason_d, span_d = _scanline_bridge_check(segments, d, max_bridge_mm)
            if ok_d:
                if best_pass is None or span_d < best_pass[0]:
                    best_pass = (span_d, reason_d)
            else:
                if best_fail is None or span_d < best_fail[0]:
                    best_fail = (span_d, reason_d)

        if best_pass is not None:
            best_ok = True
            best_span, best_reason = best_pass
        elif best_fail is not None:
            best_ok = False
            best_span, best_reason = best_fail
        else:
            best_ok = False
            best_span = float("inf")
            best_reason = "span_exceeds_limit"

        if not best_ok:
            failed_count += 1
        ceilings.append({
            "z": round(z_face, 4),
            "area_mm2": round(area, 4),
            "center": center,
            "ok": best_ok,
            "reason": best_reason,
            "span_mm": round(best_span, 4) if math.isfinite(best_span) else None,
        })

    return {
        "ok": failed_count == 0,
        "max_bridge_mm": max_bridge_mm,
        "ceilings": ceilings,
        "failed_count": failed_count,
    }


# --------------------------------------------------------------------------
# C3 — Minimum wall / pin / floor thickness
# --------------------------------------------------------------------------

def check_wall_thickness(
    shape_or_wp: Any,
    *,
    e: float = 0.45,
    h: float = 0.2,
    spacing: float | None = None,
    tol: float = 0.02,
    max_reported: int = 25,
) -> dict[str, Any]:
    """C3 exact B-Rep ray-cast wall/pin/floor thickness check."""
    from OCP.gp import gp_Dir, gp_Lin, gp_Pnt
    from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
    from OCP.IntCurveSurface import IntCurveSurface_In, IntCurveSurface_Out
    from vibe_cading.tools.step_primitives import as_solid

    _require_positive("e", e)
    _require_positive("h", h)
    _require_positive("tol", tol)
    if spacing is not None:
        _require_positive("spacing", spacing)
    if max_reported < 0:
        raise ValueError(f"max_reported must be >= 0, got {max_reported!r}")

    solid = as_solid(shape_or_wp, label="shape")
    spacing = e if spacing is None else spacing
    threshold, pin_limit = max(3.0 * e, 4.0 * h), 3.0 * e
    thresholds = {
        "wall": round(2.0 * e, 4),
        "pin": round(3.0 * e, 4),
        "floor": round(4.0 * h, 4),
    }

    ray = IntCurvesFace_ShapeIntersector()
    ray.Load(solid.to_ocp(), 1e-6)
    verts, tris = solid.tessellate(tol)
    z_vec = (0.0, 0.0, 1.0)

    def _vsub(u: tuple[float, float, float], v: tuple[float, float, float]) -> tuple[float, float, float]:
        return (u[0] - v[0], u[1] - v[1], u[2] - v[2])

    def _vadd(u: tuple[float, float, float], v: tuple[float, float, float]) -> tuple[float, float, float]:
        return (u[0] + v[0], u[1] + v[1], u[2] + v[2])

    def _vscale(u: tuple[float, float, float], s: float) -> tuple[float, float, float]:
        return (u[0] * s, u[1] * s, u[2] * s)

    def _vcross(u: tuple[float, float, float], v: tuple[float, float, float]) -> tuple[float, float, float]:
        return (
            u[1] * v[2] - u[2] * v[1],
            u[2] * v[0] - u[0] * v[2],
            u[0] * v[1] - u[1] * v[0],
        )

    def _vdot(u: tuple[float, float, float], v: tuple[float, float, float]) -> float:
        return u[0] * v[0] + u[1] * v[1] + u[2] * v[2]

    def _vlen(u: tuple[float, float, float]) -> float:
        return math.sqrt(u[0] * u[0] + u[1] * u[1] + u[2] * u[2])

    min_by_kind: dict[str, float | None] = {"wall": None, "pin": None, "floor": None}
    violations: list[tuple[float, str, tuple[float, float, float]]] = []

    for a, b, c in tris:
        pa, pb, pc = verts[a], verts[b], verts[c]
        n = _vcross(_vsub(pb, pa), _vsub(pc, pa))
        nlen = _vlen(n)
        if nlen == 0.0:
            continue
        n = _vscale(n, 1.0 / nlen)
        pa, pb, pc = max(
            ((pa, pb, pc), (pb, pc, pa), (pc, pa, pb)),
            key=lambda t: _vlen(_vsub(t[1], t[0])),
        )
        ab, ac = _vsub(pb, pa), _vsub(pc, pa)
        seg_len = _vlen(ab)
        e1 = _vscale(ab, 1.0 / seg_len)
        e2 = _vcross(n, e1)
        cx, cy = _vdot(ac, e1), _vdot(ac, e2)
        if cy <= 0:
            continue
        ny = max(1, math.ceil(cy / spacing))
        for j in range(ny):
            t_y = (j + 0.5) / ny
            x0, x1 = t_y * cx, seg_len + t_y * (cx - seg_len)
            nx = max(1, math.ceil((x1 - x0) / spacing))
            for i in range(nx):
                x = x0 + (x1 - x0) * (i + 0.5) / nx
                p = _vadd(pa, _vadd(_vscale(e1, x), _vscale(e2, t_y * cy)))
                d = _vscale(n, -1.0)
                ray.Perform(
                    gp_Lin(gp_Pnt(p[0], p[1], p[2]), gp_Dir(d[0], d[1], d[2])),
                    -tol - 1e-3,
                    threshold + tol + 1e-3,
                )
                pts = [
                    (ray.WParameter(k), ray.Transition(k))
                    for k in range(1, ray.NbPnt() + 1)
                ]
                ins = [
                    w for w, tr in pts
                    if tr == IntCurveSurface_In and abs(w) <= tol + 1e-3
                ]
                if not ins:
                    continue
                t_in = min(ins, key=abs)
                outs = [
                    w for w, tr in pts
                    if tr == IntCurveSurface_Out and w > t_in + 1e-5
                ]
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
                    across_raw = _vcross(n, z_vec)
                    across_len = _vlen(across_raw)
                    across = _vscale(across_raw, 1.0 / across_len) if across_len > 0 else across_raw
                    mid = _vadd(p, _vscale(d, (t_in + t_out) / 2.0))
                    ray.Perform(
                        gp_Lin(
                            gp_Pnt(mid[0], mid[1], mid[2]),
                            gp_Dir(across[0], across[1], across[2]),
                        ),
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
                    violations.append((t, kind, p))

    violations.sort(key=lambda item: item[0])
    formatted_violations = [
        {
            "thickness_mm": round(t, 4),
            "kind": kind,
            "limit_mm": thresholds[kind],
            "point": _pt_dict(p),
        }
        for t, kind, p in violations[:max_reported]
    ]
    return {
        "ok": len(violations) == 0,
        "thresholds": thresholds,
        "fail_count": len(violations),
        "min_by_kind": min_by_kind,
        "violations": formatted_violations,
    }


# --------------------------------------------------------------------------
# C3b — Small holes
# --------------------------------------------------------------------------

def check_small_holes(
    wp_or_shape: Any,
    *,
    nozzle: float = 0.4,
    min_hole_factor: float = 3.0,
) -> dict[str, Any]:
    """C3b cylindrical small-hole check via ``hole_finder``."""
    from vibe_cading.tools.hole_finder import find_cylindrical_features_from_solid

    _require_positive("nozzle", nozzle)
    _require_positive("min_hole_factor", min_hole_factor)

    features = find_cylindrical_features_from_solid(
        wp_or_shape, min_area=0.1, min_arc_deg=175.0,
    )
    holes = [f for f in features if f["feature_type"] == "hole"]
    min_dia = min_hole_factor * nozzle
    flagged = [h for h in holes if h["diameter"] < min_dia - 1e-6]
    return {
        "ok": len(flagged) == 0,
        "min_diameter_mm": round(min_dia, 4),
        "hole_count": len(holes),
        "flagged_count": len(flagged),
        "holes": holes,
        "flagged": flagged,
    }


# --------------------------------------------------------------------------
# C4 — Layer grid
# --------------------------------------------------------------------------

def check_layer_grid(
    shape_or_wp: Any,
    *,
    h: float = 0.2,
    h0: float | None = None,
    bed_z: float = 0.0,
) -> dict[str, Any]:
    """C4 horizontal plane Z-height check against layer grid ``h0 + k*h``."""
    from vibe_cading.tools.step_primitives import as_solid

    _require_positive("h", h)
    if h0 is not None:
        _require_positive("h0", h0)

    solid = as_solid(shape_or_wp, label="shape")
    _assert_print_frame(solid, bed_z)

    base_z = bed_z + (h0 if h0 is not None else 0.0)
    z_heights: list[float] = []
    for f in _iter_faces(solid.to_ocp()):
        gt, _adaptor = _face_geom_type(f)
        if gt == "PLANE" and abs(_face_normal(f)[2]) > 0.999:
            z = float(_occ_bbox(f)[2])
            if z > bed_z + 1e-6:
                z_heights.append(round(z, 4))

    unique_z = sorted(set(z_heights))
    off_grid: list[float] = []
    for z in unique_z:
        k = (z - base_z) / h
        if k < -1e-3 or abs(k - round(k)) > 1e-3:
            off_grid.append(z)

    return {
        "ok": len(off_grid) == 0,
        "advisory": True,
        "layer_height_mm": h,
        "first_layer_height_mm": h0 if h0 is not None else h,
        "heights_mm": unique_z,
        "off_grid_heights_mm": off_grid,
    }


# --------------------------------------------------------------------------
# C5 — Floating islands
# --------------------------------------------------------------------------

def check_floating_islands(
    shape_or_wp: Any,
    *,
    h: float = 0.2,
    bed_z: float = 0.0,
) -> dict[str, Any]:
    """C5 layer-by-layer floating island check using exact B-Rep bounds."""
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from vibe_cading.geometry import Solid
    from vibe_cading.tools.step_primitives import as_solid

    _require_positive("h", h)
    solid = as_solid(shape_or_wp, label="shape")
    _assert_print_frame(solid, bed_z)

    xmin, ymin, zmin, xmax, ymax, zmax = exact_bbox(solid)
    cx, cy = (xmin + xmax) / 2.0, (ymin + ymax) / 2.0
    xlen, ylen = xmax - xmin, ymax - ymin

    def _slab(idx: int) -> Solid:
        sx = xlen + 2.0
        sy = ylen + 2.0
        box = Solid(BRepPrimAPI_MakeBox(sx, sy, h).Shape())
        return box.translate((cx - 0.5 * sx, cy - 0.5 * sy, zmin + idx * h))

    found: list[float] = []
    below = solid.intersect(_slab(0))
    for sol in below.solids():
        sol_zmin = exact_bbox(sol)[2]
        if sol_zmin > zmin + 1e-6:
            found.append(round(sol_zmin, 4))

    n_layers = int(math.ceil((zmax - zmin) / h))
    for i in range(1, n_layers):
        curr = solid.intersect(_slab(i))
        for sol in curr.solids():
            sol_vol = sol.volume
            if sol_vol <= 1e-12:
                continue
            inter_vol = sol.translate((0.0, 0.0, -h)).intersect(below).volume
            if inter_vol < min(1e-9, 0.5 * sol_vol):
                found.append(round(zmin + i * h, 4))
        below = curr

    return {
        "ok": len(found) == 0,
        "layer_height_mm": h,
        "islands_z": found,
    }


# --------------------------------------------------------------------------
# Composite runner & CLI
# --------------------------------------------------------------------------

def run_dfam_check(
    wp_or_shape: Any,
    *,
    nozzle: float = 0.4,
    line_width: float = 0.45,
    layer_height: float = 0.2,
    first_layer_height: float | None = None,
    max_overhang_deg: float = 45.0,
    max_bridge_mm: float = 10.0,
    checks: list[str] | tuple[str, ...] | None = None,
    rotate_xyz: tuple[float, float, float] | None = None,
    spacing: float | None = None,
    expected_solids: int = 1,
    strict_grid: bool = False,
) -> dict[str, Any]:
    """Run selected DfAM-FDM verification checks on an in-memory Solid or shape."""
    _require_positive("nozzle", nozzle)
    _require_positive("line_width", line_width)
    _require_positive("layer_height", layer_height)
    if first_layer_height is not None:
        _require_positive("first_layer_height", first_layer_height)
    if isinstance(max_overhang_deg, bool) or not (0.0 < max_overhang_deg < 90.0):
        raise ValueError(f"max_overhang_deg must be in (0, 90), got {max_overhang_deg!r}")
    _require_positive("max_bridge_mm", max_bridge_mm)
    if spacing is not None:
        _require_positive("spacing", spacing)
    if isinstance(expected_solids, bool) or not isinstance(expected_solids, int) or expected_solids < 1:
        raise ValueError(f"expected_solids must be an integer >= 1, got {expected_solids!r}")

    selected = [c.lower() for c in (checks or ALL_CHECKS)]
    unknown = [c for c in selected if c not in ALL_CHECKS]
    if unknown:
        raise ValueError(f"Unknown DfAM check(s): {unknown}. Valid: {list(ALL_CHECKS)}")

    solid, bed_shift_z = _orient_with_shift(
        wp_or_shape, rotate_xyz=rotate_xyz, bed_z=0.0,
    )
    bbox_vals = exact_bbox(solid)

    results: dict[str, Any] = {
        "parameters": {
            "nozzle": nozzle,
            "line_width": line_width,
            "layer_height": layer_height,
            "first_layer_height": first_layer_height,
            "max_overhang_deg": max_overhang_deg,
            "max_bridge_mm": max_bridge_mm,
            "rotate_xyz": list(rotate_xyz) if rotate_xyz is not None else None,
            "bed_shift_z_mm": round(bed_shift_z, 4),
            "expected_solids": expected_solids,
            "strict_grid": strict_grid,
        },
        "bbox_print_frame": {
            "xmin": round(bbox_vals[0], 4),
            "ymin": round(bbox_vals[1], 4),
            "zmin": round(bbox_vals[2], 4),
            "xmax": round(bbox_vals[3], 4),
            "ymax": round(bbox_vals[4], 4),
            "zmax": round(bbox_vals[5], 4),
        },
        "checks": {},
    }

    overall_ok = True

    if "topology" in selected:
        n_solids = solid.solid_count
        topo_ok = n_solids == expected_solids and n_solids > 0
        results["checks"]["topology"] = {
            "ok": topo_ok,
            "solids": n_solids,
            "expected_solids": expected_solids,
        }
        if not topo_ok:
            overall_ok = False

    if "c1" in selected:
        c1 = check_overhangs(solid, max_overhang_deg=max_overhang_deg, bed_z=0.0)
        results["checks"]["c1"] = c1
        if not c1["ok"]:
            overall_ok = False

    if "c2" in selected:
        c2 = check_bridges(solid, max_bridge_mm=max_bridge_mm, bed_z=0.0)
        results["checks"]["c2"] = c2
        if not c2["ok"]:
            overall_ok = False

    if "c3" in selected:
        c3 = check_wall_thickness(
            solid, e=line_width, h=layer_height, spacing=spacing,
        )
        results["checks"]["c3"] = c3
        if not c3["ok"]:
            overall_ok = False

    if "c3b" in selected:
        c3b = check_small_holes(solid, nozzle=nozzle)
        results["checks"]["c3b"] = c3b
        if not c3b["ok"]:
            overall_ok = False

    if "c4" in selected:
        c4 = check_layer_grid(
            solid, h=layer_height, h0=first_layer_height, bed_z=0.0,
        )
        results["checks"]["c4"] = c4
        if strict_grid and not c4["ok"]:
            overall_ok = False

    if "c5" in selected:
        c5 = check_floating_islands(solid, h=layer_height, bed_z=0.0)
        results["checks"]["c5"] = c5
        if not c5["ok"]:
            overall_ok = False

    results["ok"] = overall_ok
    return results


def _format_report(target: str, report: dict[str, Any]) -> str:
    p = report["parameters"]
    lines = [
        f"DfAM-FDM check: {target}",
        f"Params: n={p['nozzle']}mm, e={p['line_width']}mm, h={p['layer_height']}mm, "
        f"theta_max={p['max_overhang_deg']}deg, L_bridge={p['max_bridge_mm']}mm",
        f"Verdict: {'PASS' if report['ok'] else 'FAIL'}",
        "",
    ]
    checks = report["checks"]
    if "topology" in checks:
        t = checks["topology"]
        lines.append(
            f"  [topology] {'PASS' if t['ok'] else 'FAIL'}  "
            f"solids={t['solids']} (expected {t['expected_solids']})"
        )
    if "c1" in checks:
        c1 = checks["c1"]
        lines.append(
            f"  [C1 overhangs] {'PASS' if c1['ok'] else 'FAIL'}  "
            f"non_bridge={c1['non_bridge_area_mm2']} mm2  "
            f"ceilings={c1['horizontal_ceiling_area_mm2']} mm2"
        )
    if "c2" in checks:
        c2 = checks["c2"]
        lines.append(
            f"  [C2 bridges] {'PASS' if c2['ok'] else 'FAIL'}  "
            f"ceilings={len(c2['ceilings'])} failed={c2['failed_count']}"
        )
    if "c3" in checks:
        c3 = checks["c3"]
        lines.append(
            f"  [C3 thickness] {'PASS' if c3['ok'] else 'FAIL'}  "
            f"fails={c3['fail_count']} min={c3['min_by_kind']}"
        )
    if "c3b" in checks:
        c3b = checks["c3b"]
        lines.append(
            f"  [C3b holes] {'PASS' if c3b['ok'] else 'FAIL'}  "
            f"holes={c3b['hole_count']} flagged={c3b['flagged_count']}"
        )
    if "c4" in checks:
        c4 = checks["c4"]
        note = "advisory" if not p["strict_grid"] else ("PASS" if c4["ok"] else "FAIL")
        lines.append(
            f"  [C4 layer grid] {note}  off_grid={c4['off_grid_heights_mm']}"
        )
    if "c5" in checks:
        c5 = checks["c5"]
        lines.append(
            f"  [C5 islands] {'PASS' if c5['ok'] else 'FAIL'}  "
            f"islands_z={c5['islands_z']}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run DfAM-FDM printability verification checks on a model or STEP file.",
    )
    parser.add_argument("target", help="Dotted module.ClassName, assembly module, or .step file")
    parser.add_argument("--params", nargs="*", default=[], metavar="key=value",
                        help="Constructor kwargs when target is a model class")
    parser.add_argument("--assembly", action="store_true",
                        help="Treat target as an assembly module exposing assemble()")
    parser.add_argument("--checks", nargs="+", choices=list(ALL_CHECKS), default=None,
                        help="Subset of checks to run (default: all)")
    parser.add_argument("--nozzle", type=float, default=0.4, help="Nozzle diameter mm (default: 0.4)")
    parser.add_argument("--line-width", type=float, default=0.45, help="Line width e mm (default: 0.45)")
    parser.add_argument("--layer-height", type=float, default=0.2, help="Layer height h mm (default: 0.2)")
    parser.add_argument("--first-layer-height", type=float, default=None,
                        help="Optional first layer height h0 mm")
    parser.add_argument("--max-overhang", type=float, default=45.0,
                        help="Max overhang angle from vertical in deg (default: 45)")
    parser.add_argument("--max-bridge", type=float, default=10.0,
                        help="Max unsupported bridge span mm (default: 10)")
    parser.add_argument("--rotate", nargs=3, type=float, default=None, metavar=("RX", "RY", "RZ"),
                        help="Rotate target (deg around X Y Z) into print frame before checking")
    parser.add_argument("--expected-solids", type=int, default=1,
                        help="Expected solid body count for topology check (default: 1)")
    parser.add_argument("--spacing", type=float, default=None,
                        help="Override C3 surface sample spacing mm (default: line-width)")
    parser.add_argument("--strict-grid", action="store_true",
                        help="Fail overall check when C4 reports off-grid Z heights")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    try:
        params = parse_params(args.params) if args.params else {}
        label, solid = load_target_solid(
            args.target, params, assembly=args.assembly,
        )
        report = run_dfam_check(
            solid,
            nozzle=args.nozzle,
            line_width=args.line_width,
            layer_height=args.layer_height,
            first_layer_height=args.first_layer_height,
            max_overhang_deg=args.max_overhang,
            max_bridge_mm=args.max_bridge,
            checks=args.checks,
            rotate_xyz=tuple(args.rotate) if args.rotate else None,
            spacing=args.spacing,
            expected_solids=args.expected_solids,
            strict_grid=args.strict_grid,
        )
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps({"target": label, **report}, indent=2))
    else:
        print(_format_report(label, report))

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
