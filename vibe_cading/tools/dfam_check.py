#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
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
* **C5** — floating islands (downward-normal Z-pruning, region-isolated 2D slice certification with 3D B-Rep interior verification, and exact B-Rep slab fallback)

Note: This module deliberately defines **no public classes** so AST crawlers
(``engine_api.json``) never catalog CLI internals as CAD model classes.

Usage::

    python3 vibe_cading/tools/dfam_check.py vibe_cading.lego.technic_beam.LegoTechnicBeam --params length_in_studs=5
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

# Analytic surface kind tags used by the C3 BVH pre-filter.
_SURF_OTHER = 0
_SURF_PLANE = 1
_SURF_CYLINDER = 2
_SURF_CONE = 3
_SURF_SPHERE = 4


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


def _plane_normal_from_adaptor(occ_face: Any, adaptor: Any) -> tuple[float, float, float]:
    """Exact outward unit normal for a planar face without UV-bounds evaluation.

    ``gp_Pln.Position().Direct()`` encodes whether ``XDir × YDir == +ZDir``
    (right-handed) or ``-ZDir`` (left-handed, e.g. mirrored or sketch extrudes),
    matching ``BRepGProp_Face.Normal`` across all orientations.
    """
    from OCP.TopAbs import TopAbs_REVERSED

    ax3 = adaptor.Plane().Position()
    d = ax3.Direction()
    rev = occ_face.Orientation() == TopAbs_REVERSED
    sign = -1.0 if (rev ^ (not ax3.Direct())) else 1.0
    return (sign * d.X(), sign * d.Y(), sign * d.Z())


def _face_normal(occ_face: Any) -> tuple[float, float, float]:
    """Outward unit normal at face UV midpoint (respects ``TopAbs_REVERSED``)."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepGProp import BRepGProp_Face
    from OCP.BRepTools import BRepTools
    from OCP.GeomAbs import GeomAbs_Plane
    from OCP.gp import gp_Pnt, gp_Vec

    adaptor = BRepAdaptor_Surface(occ_face)
    if adaptor.GetType() == GeomAbs_Plane:
        return _plane_normal_from_adaptor(occ_face, adaptor)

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
# Shared per-run geometry cache & spatial acceleration helpers (zero classes)
# --------------------------------------------------------------------------

def _ctx_get_bbox(solid: Any, ctx: dict[str, Any] | None) -> tuple[float, float, float, float, float, float]:
    if ctx is not None and "bbox" in ctx:
        return ctx["bbox"]
    bb = exact_bbox(solid)
    if ctx is not None:
        ctx["bbox"] = bb
    return bb


def _ctx_get_face_info(
    occ_shape: Any, ctx: dict[str, Any] | None
) -> tuple[list[Any], list[tuple[str, Any]]]:
    """Return ``(faces, [(geom_type, adaptor), ...])``, cached when *ctx* is provided."""
    if ctx is not None and "faces" in ctx:
        return ctx["faces"], ctx["face_types"]
    faces = _iter_faces(occ_shape)
    face_types = [_face_geom_type(f) for f in faces]
    if ctx is not None:
        ctx["faces"] = faces
        ctx["face_types"] = face_types
    return faces, face_types


def _ctx_get_face_bbox(
    f_idx: int, occ_face: Any, ctx: dict[str, Any] | None
) -> tuple[float, float, float, float, float, float]:
    """Return exact OCCT face bbox ``(x0, y0, z0, x1, y1, z1)``, cached when *ctx* is provided."""
    if ctx is not None:
        cache = ctx.setdefault("face_bboxes", {})
        bb = cache.get(f_idx)
        if bb is not None:
            return bb
        bb = _occ_bbox(occ_face)
        cache[f_idx] = bb
        return bb
    return _occ_bbox(occ_face)


def _ctx_get_classifier(occ_shape: Any, ctx: dict[str, Any] | None) -> Any:
    """Return a lazily-built ``BRepClass3d_SolidClassifier`` for *occ_shape*."""
    if ctx is not None and "classifier" in ctx:
        return ctx["classifier"]
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier

    clf = BRepClass3d_SolidClassifier(occ_shape)
    if ctx is not None:
        ctx["classifier"] = clf
    return clf


def _extract_face_mesh(
    occ_shape: Any,
    tol: float,
    ctx: dict[str, Any] | None = None,
    *,
    preserve_orientations: bool = False,
) -> tuple[list[Any], list[tuple[str, Any]], Any, Any, Any, Any]:
    """Triangulate *occ_shape* once into NumPy arrays with per-triangle face indices.

    Returns ``(faces, face_types, verts, tris, tri_face, face_defl)`` using the
    exact same ``BRepMesh_IncrementalMesh(..., isRelative=True, angular=0.1)``
    settings and ``TopExp_Explorer`` face traversal as :meth:`Solid.tessellate`.
    When *preserve_orientations* is ``True``, each oriented occurrence yielded by
    ``TopExp_Explorer`` gets its own entry (used by C3 on compsolids with shared
    internal faces visited in both ``FORWARD`` and ``REVERSED`` orientations).
    """
    import numpy as np
    from OCP.BRep import BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCP.TopExp import TopExp, TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS
    from OCP.TopTools import TopTools_IndexedMapOfShape

    mesh_key = round(float(tol), 9)
    if not preserve_orientations and ctx is not None:
        mesh_cache = ctx.setdefault("meshes", {})
        if mesh_key in mesh_cache:
            faces, face_types = _ctx_get_face_info(occ_shape, ctx)
            verts, tris, tri_face, face_defl = mesh_cache[mesh_key]
            return faces, face_types, verts, tris, tri_face, face_defl

    BRepMesh_IncrementalMesh(occ_shape, float(tol), True, 0.1, True)

    fmap = None
    if preserve_orientations:
        faces: list[Any] = []
        face_types: list[tuple[str, Any]] = []
        defl_list: list[float] = []
        face_defl: Any = None
    else:
        fmap = TopTools_IndexedMapOfShape()
        TopExp.MapShapes_s(occ_shape, TopAbs_FACE, fmap)
        if ctx is not None and "faces" in ctx:
            faces = ctx["faces"]
            face_types = ctx["face_types"]
        else:
            faces = [TopoDS.Face_s(fmap.FindKey(i)) for i in range(1, fmap.Extent() + 1)]
            face_types = [_face_geom_type(f) for f in faces]
            if ctx is not None:
                ctx["faces"] = faces
                ctx["face_types"] = face_types
        face_defl = np.zeros(len(faces), dtype=np.float64)
        defl_list = []

    verts_list: list[tuple[float, float, float]] = []
    tris_list: list[tuple[int, int, int]] = []
    tri_face_list: list[int] = []
    offset = 0

    explorer = TopExp_Explorer(occ_shape, TopAbs_FACE)
    while explorer.More():
        face = TopoDS.Face_s(explorer.Current())
        explorer.Next()
        if preserve_orientations:
            f_idx = len(faces)
            faces.append(face)
            face_types.append(_face_geom_type(face))
        else:
            assert fmap is not None
            f_idx = fmap.FindIndex(face) - 1
        loc = TopLoc_Location()
        poly = BRep_Tool.Triangulation_s(face, loc)
        if poly is None:
            if preserve_orientations:
                defl_list.append(0.0)
            continue
        d = float(poly.Deflection())
        if preserve_orientations:
            defl_list.append(d)
        elif 0 <= f_idx < len(faces) and d > face_defl[f_idx]:
            face_defl[f_idx] = d
        trsf = loc.Transformation()
        reverse = face.Orientation() == TopAbs_REVERSED
        nb_nodes = poly.NbNodes()
        for i in range(1, nb_nodes + 1):
            pt = poly.Node(i).Transformed(trsf)
            verts_list.append((float(pt.X()), float(pt.Y()), float(pt.Z())))
        nb_tris = poly.NbTriangles()
        if reverse:
            for i in range(1, nb_tris + 1):
                tri = poly.Triangle(i)
                tris_list.append(
                    (
                        tri.Value(1) - 1 + offset,
                        tri.Value(3) - 1 + offset,
                        tri.Value(2) - 1 + offset,
                    )
                )
        else:
            for i in range(1, nb_tris + 1):
                tri = poly.Triangle(i)
                tris_list.append(
                    (
                        tri.Value(1) - 1 + offset,
                        tri.Value(2) - 1 + offset,
                        tri.Value(3) - 1 + offset,
                    )
                )
        tri_face_list.extend([f_idx] * nb_tris)
        offset += nb_nodes

    verts = (
        np.asarray(verts_list, dtype=np.float64)
        if verts_list
        else np.empty((0, 3), dtype=np.float64)
    )
    tris = (
        np.asarray(tris_list, dtype=np.int32)
        if tris_list
        else np.empty((0, 3), dtype=np.int32)
    )
    tri_face = (
        np.asarray(tri_face_list, dtype=np.int32)
        if tri_face_list
        else np.empty((0,), dtype=np.int32)
    )
    if preserve_orientations:
        face_defl = np.asarray(defl_list, dtype=np.float64)
    elif ctx is not None:
        ctx["meshes"][mesh_key] = (verts, tris, tri_face, face_defl)
    return faces, face_types, verts, tris, tri_face, face_defl


def _build_bvh(box_min: Any, box_max: Any, leaf_size: int = 16) -> dict[str, Any]:
    """Build a flat median-split binary AABB BVH stored in plain NumPy arrays."""
    import numpy as np

    m = len(box_min)
    cent = 0.5 * (box_min + box_max)
    order = np.arange(m, dtype=np.int32)

    node_min: list[Any] = []
    node_max: list[Any] = []
    node_left: list[int] = []
    node_right: list[int] = []
    node_start: list[int] = []
    node_count: list[int] = []

    def _build(start: int, end: int) -> int:
        nid = len(node_min)
        idxs = order[start:end]
        node_min.append(box_min[idxs].min(axis=0))
        node_max.append(box_max[idxs].max(axis=0))
        node_left.append(-1)
        node_right.append(-1)
        node_start.append(start)
        node_count.append(end - start)

        count = end - start
        if count <= leaf_size:
            return nid

        c_sub = cent[idxs]
        c_ext = c_sub.max(axis=0) - c_sub.min(axis=0)
        axis = int(np.argmax(c_ext))
        if c_ext[axis] <= 1e-12:
            return nid

        mid = count // 2
        part = np.argpartition(c_sub[:, axis], mid)
        order[start:end] = idxs[part]

        node_count[nid] = 0
        left_id = _build(start, start + mid)
        right_id = _build(start + mid, end)
        node_left[nid] = left_id
        node_right[nid] = right_id
        return nid

    if m > 0:
        _build(0, m)

    # 1e-9 box slack avoids NaN/boundary clipping when an axis component of D is clamped.
    return {
        "node_min": (
            np.asarray(node_min, dtype=np.float64) - 1e-9
            if node_min
            else np.empty((0, 3), dtype=np.float64)
        ),
        "node_max": (
            np.asarray(node_max, dtype=np.float64) + 1e-9
            if node_max
            else np.empty((0, 3), dtype=np.float64)
        ),
        "node_left": np.asarray(node_left, dtype=np.int32),
        "node_right": np.asarray(node_right, dtype=np.int32),
        "node_start": np.asarray(node_start, dtype=np.int32),
        "node_count": np.asarray(node_count, dtype=np.int32),
        "order": order,
    }


def _ray_box_hits(P: Any, inv_D: Any, w_lo: float, w_hi: float, bmin: Any, bmax: Any) -> Any:
    """Vectorized slab intersection test for ray segments ``P + w*D``, ``w in [w_lo, w_hi]``."""
    import numpy as np

    t1 = (bmin - P) * inv_D
    t2 = (bmax - P) * inv_D
    tmin = np.minimum(t1, t2).max(axis=1)
    tmax = np.maximum(t1, t2).min(axis=1)
    return (tmax >= np.maximum(tmin, w_lo)) & (tmin <= w_hi)


# --------------------------------------------------------------------------
# C1 — Overhang map
# --------------------------------------------------------------------------

def _check_overhangs_impl(
    solid: Any,
    *,
    max_overhang_deg: float,
    bed_z: float,
    tol: float,
    eps: float,
    ctx: dict[str, Any] | None,
) -> dict[str, Any]:
    import numpy as np
    from vibe_cading.geometry.solid import _tessellate_occ_shape

    if ctx is None:
        _assert_print_frame(solid, bed_z)

    limit = -math.sin(math.radians(max_overhang_deg)) - eps
    non_bridge_area = 0.0
    horizontal_ceiling_area = 0.0
    regions: list[dict[str, Any]] = []

    faces, face_types = _ctx_get_face_info(solid.to_ocp(), ctx)
    for f_idx, (f, (gt, adaptor)) in enumerate(zip(faces, face_types)):
        if gt == "PLANE":
            nz = _plane_normal_from_adaptor(f, adaptor)[2]
            if nz < limit:
                cz = _ctx_get_face_bbox(f_idx, f, ctx)[2]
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

        # Vertical cylinders & Z-extrusions have n.z == 0 everywhere (< limit is impossible).
        if gt == "CYLINDER" and abs(adaptor.Cylinder().Axis().Direction().Z()) > 1.0 - 1e-6:
            continue
        if gt == "EXTRUSION" and abs(adaptor.Direction().Z()) > 1.0 - 1e-6:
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
        if not tris:
            continue
        v_arr = np.asarray(verts, dtype=np.float64)
        t_arr = np.asarray(tris, dtype=np.int32)
        va = v_arr[t_arr[:, 0]]
        vb = v_arr[t_arr[:, 1]]
        vc = v_arr[t_arr[:, 2]]
        cross = np.cross(vb - va, vc - va)
        twice = np.sqrt(
            cross[:, 0] ** 2 + cross[:, 1] ** 2 + cross[:, 2] ** 2
        )
        valid = twice > 0.0
        if not np.any(valid):
            continue
        va, vb, vc = va[valid], vb[valid], vc[valid]
        twice = twice[valid]
        nz_arr = cross[valid, 2] / twice
        on_bed = np.maximum(np.maximum(va[:, 2], vb[:, 2]), vc[:, 2]) <= bed_z + 1e-6
        flagged = (nz_arr < limit) & (~on_bed)
        if np.any(flagged):
            tri_areas = 0.5 * twice[flagged]
            f_area = float(tri_areas.sum())
            if f_area > 1e-9:
                cents = (va[flagged] + vb[flagged] + vc[flagged]) / 3.0
                sum_xyz = np.einsum("i,ij->j", tri_areas, cents)
                sum_nz = float(np.dot(tri_areas, nz_arr[flagged]))
                non_bridge_area += f_area
                regions.append({
                    "type": gt,
                    "area_mm2": round(f_area, 4),
                    "z": round(float(sum_xyz[2]) / f_area, 4),
                    "center": {
                        "x": round(float(sum_xyz[0]) / f_area, 3),
                        "y": round(float(sum_xyz[1]) / f_area, 3),
                        "z": round(float(sum_xyz[2]) / f_area, 3),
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


def check_overhangs(
    shape_or_wp: Any,
    *,
    max_overhang_deg: float = 45.0,
    bed_z: float = 0.0,
    tol: float = 0.05,
    eps: float = 1e-6,
) -> dict[str, Any]:
    """C1 overhang check: exact for planes and Z-cones, tessellated for curves."""
    from vibe_cading.tools.step_primitives import as_solid

    if isinstance(max_overhang_deg, bool) or not (0.0 < max_overhang_deg < 90.0):
        raise ValueError(f"max_overhang_deg must be in (0, 90), got {max_overhang_deg!r}")
    _require_positive("tol", tol)
    if eps < 0:
        raise ValueError(f"eps must be >= 0, got {eps!r}")

    solid = as_solid(shape_or_wp, label="shape")
    return _check_overhangs_impl(
        solid,
        max_overhang_deg=max_overhang_deg,
        bed_z=bed_z,
        tol=tol,
        eps=eps,
        ctx=None,
    )


# --------------------------------------------------------------------------
# C2 — Bridge spans
# --------------------------------------------------------------------------

def _classify_edge_support(occ_edge, occ_face, solid_classifier, z_face: float) -> str:
    """Classify an outer edge of horizontal face *occ_face* as 'supported' or 'free'."""
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.BRepGProp import BRepGProp
    from OCP.GeomAbs import GeomAbs_Circle, GeomAbs_Ellipse, GeomAbs_Line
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
    is_smooth_analytic = adaptor.GetType() in (
        GeomAbs_Line,
        GeomAbs_Circle,
        GeomAbs_Ellipse,
    )

    # Probe midpoint first: fast early-exit on free edges and caches outward sign
    # for smooth analytic curves whose outward side cannot flip along the edge.
    cached_sign: float | None = None
    valid_samples = 0
    for frac in (0.5, 0.05, 0.25, 0.75, 0.95):
        t = t0 + (t1 - t0) * frac
        pt = gp_Pnt()
        tang = gp_Vec()
        adaptor.D1(t, pt, tang)
        mag = math.hypot(tang.X(), tang.Y())
        if mag < 1e-12:
            continue
        nx = -tang.Y() / mag
        ny = tang.X() / mag

        u_out = None
        if cached_sign is not None and is_smooth_analytic:
            u_out = (nx * cached_sign, ny * cached_sign)
        else:
            for probe_d in (delta, delta * 0.2):
                p_plus = gp_Pnt(pt.X() + nx * probe_d, pt.Y() + ny * probe_d, z_face)
                p_minus = gp_Pnt(pt.X() - nx * probe_d, pt.Y() - ny * probe_d, z_face)
                fc_plus = BRepClass_FaceClassifier(occ_face, p_plus, 1e-7)
                fc_minus = BRepClass_FaceClassifier(occ_face, p_minus, 1e-7)
                st_plus = fc_plus.State()
                st_minus = fc_minus.State()
                if st_plus == TopAbs_OUT and st_minus == TopAbs_IN:
                    u_out = (nx, ny)
                    cached_sign = 1.0
                    break
                if st_minus == TopAbs_OUT and st_plus == TopAbs_IN:
                    u_out = (-nx, -ny)
                    cached_sign = -1.0
                    break
        if u_out is None:
            continue

        valid_samples += 1
        test_pt = gp_Pnt(pt.X() + u_out[0] * delta, pt.Y() + u_out[1] * delta, z_probe)
        solid_classifier.Perform(test_pt, 1e-6)
        if solid_classifier.State() != TopAbs_IN:
            # Supported requires supported_hits == valid_samples (all valid samples IN).
            return "free"

    return "supported" if valid_samples > 0 else "free"


def _sample_edge_2d(
    occ_edge, tag: str
) -> tuple[bool, tuple[float, float] | None, list[tuple[tuple[float, float], tuple[float, float], str]]]:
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


def _scanline_bridge_check_arrays(
    ax: Any,
    ay: Any,
    bx: Any,
    by: Any,
    is_sup: Any,
    strand_dir: tuple[float, float],
    max_bridge_mm: float,
) -> tuple[bool, str, float]:
    """Vectorized NumPy scanline bridge check over pre-packed segment arrays."""
    import numpy as np

    dx, dy = strand_dir
    px, py = -dy, dx

    sa = ax * px + ay * py
    sb = bx * px + by * py
    all_s = np.sort(np.concatenate([sa, sb]))
    if len(all_s) < 2:
        return False, "degenerate_face", 0.0

    unique_s = [float(all_s[0])]
    for s_val in all_s[1:].tolist():
        if s_val - unique_s[-1] > 1e-6:
            unique_s.append(s_val)
    if len(unique_s) < 2:
        return False, "degenerate_face", 0.0

    probe_s_list: list[float] = []
    for i in range(len(unique_s) - 1):
        a_s, b_s = unique_s[i], unique_s[i + 1]
        n_sub = max(1, int(math.ceil((b_s - a_s) / 0.5)))
        step = (b_s - a_s) / n_sub
        for k in range(n_sub):
            probe_s_list.append(a_s + step * (k + 0.5))

    probe_s = np.asarray(probe_s_list, dtype=np.float64)
    s_col = probe_s[:, None]
    sa_row = sa[None, :]
    sb_row = sb[None, :]
    hit = ((sa_row < s_col) & (s_col <= sb_row)) | ((sb_row < s_col) & (s_col <= sa_row))

    row_counts = hit.sum(axis=1)
    valid_rows = np.nonzero((row_counts >= 2) & ((row_counts & 1) == 0))[0]
    if len(valid_rows) == 0:
        return True, "ok", 0.0

    ta = ax * dx + ay * dy
    tb = bx * dx + by * dy
    ds_seg = sb - sa
    dt_seg = tb - ta

    max_span = 0.0
    has_free_block = False
    has_span_exceed = False

    # Fast vectorized path for simple 2-crossing scanlines.
    r2 = valid_rows[row_counts[valid_rows] == 2]
    if len(r2) > 0:
        _, seg_idx = np.nonzero(hit[r2])
        seg_pairs = seg_idx.reshape(-1, 2)
        s_vals = probe_s[r2][:, None]
        t_vals = ta[seg_pairs] + (s_vals - sa[seg_pairs]) / ds_seg[seg_pairs] * dt_seg[seg_pairs]
        spans = np.abs(t_vals[:, 1] - t_vals[:, 0])
        ms = float(spans.max())
        if ms > max_span:
            max_span = ms
        if ms > max_bridge_mm + 1e-6:
            has_span_exceed = True
        if not np.all(is_sup[seg_pairs]):
            has_free_block = True

    # General path for concave scanlines with 4+ crossings.
    r_more = valid_rows[row_counts[valid_rows] > 2]
    for r in r_more.tolist():
        s_val = float(probe_s[r])
        segs = np.nonzero(hit[r])[0]
        t_vals = ta[segs] + (s_val - sa[segs]) / ds_seg[segs] * dt_seg[segs]
        order = np.argsort(t_vals)
        t_sorted = t_vals[order]
        sup_sorted = is_sup[segs[order]]
        for i in range(0, len(t_sorted), 2):
            span = float(t_sorted[i + 1] - t_sorted[i])
            if span > max_span:
                max_span = span
            if not (sup_sorted[i] and sup_sorted[i + 1]):
                has_free_block = True
            if span > max_bridge_mm + 1e-6:
                has_span_exceed = True

    if has_free_block:
        return False, "free_edge_blocks_strands", round(max_span, 4)
    if has_span_exceed:
        return False, "span_exceeds_limit", round(max_span, 4)
    return True, "ok", round(max_span, 4)


def _scanline_bridge_check(
    segments: list[tuple[tuple[float, float], tuple[float, float], str]],
    strand_dir: tuple[float, float],
    max_bridge_mm: float,
) -> tuple[bool, str, float]:
    """Sweep scanlines parallel to *strand_dir* across tagged 2D polygon segments."""
    import numpy as np

    if not segments:
        return False, "degenerate_face", 0.0
    ax = np.array([s[0][0] for s in segments], dtype=np.float64)
    ay = np.array([s[0][1] for s in segments], dtype=np.float64)
    bx = np.array([s[1][0] for s in segments], dtype=np.float64)
    by = np.array([s[1][1] for s in segments], dtype=np.float64)
    is_sup = np.array([s[2] == "supported" for s in segments], dtype=bool)
    return _scanline_bridge_check_arrays(ax, ay, bx, by, is_sup, strand_dir, max_bridge_mm)


def _check_bridges_impl(
    solid: Any,
    *,
    max_bridge_mm: float,
    bed_z: float,
    ctx: dict[str, Any] | None,
) -> dict[str, Any]:
    import numpy as np
    from OCP.BRep import BRep_Tool
    from OCP.BRepTools import BRepTools
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_WIRE
    from OCP.TopExp import TopExp
    from OCP.TopoDS import TopoDS
    from OCP.TopTools import TopTools_IndexedMapOfShape

    if ctx is None:
        _assert_print_frame(solid, bed_z)

    occ = solid.to_ocp()
    classifier = None
    ceilings: list[dict[str, Any]] = []
    failed_count = 0

    faces, face_types = _ctx_get_face_info(occ, ctx)
    for f_idx, (f, (gt, adaptor)) in enumerate(zip(faces, face_types)):
        if gt != "PLANE":
            continue
        nz = _plane_normal_from_adaptor(f, adaptor)[2]
        if nz >= -0.999:
            continue
        z_face = _ctx_get_face_bbox(f_idx, f, ctx)[2]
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

        if classifier is None:
            classifier = _ctx_get_classifier(occ, ctx)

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

        if segments:
            seg_ax = np.array([s[0][0] for s in segments], dtype=np.float64)
            seg_ay = np.array([s[0][1] for s in segments], dtype=np.float64)
            seg_bx = np.array([s[1][0] for s in segments], dtype=np.float64)
            seg_by = np.array([s[1][1] for s in segments], dtype=np.float64)
            seg_sup = np.array([s[2] == "supported" for s in segments], dtype=bool)
        else:
            seg_ax = seg_ay = seg_bx = seg_by = np.empty((0,), dtype=np.float64)
            seg_sup = np.empty((0,), dtype=bool)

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
            ok_face, reason, span_mm = _scanline_bridge_check_arrays(
                seg_ax, seg_ay, seg_bx, seg_by, seg_sup, d0, max_bridge_mm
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
            ok_d, reason_d, span_d = _scanline_bridge_check_arrays(
                seg_ax, seg_ay, seg_bx, seg_by, seg_sup, d, max_bridge_mm
            )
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


def check_bridges(
    shape_or_wp: Any,
    *,
    max_bridge_mm: float = 10.0,
    bed_z: float = 0.0,
) -> dict[str, Any]:
    """C2 bridge legality check on all horizontal downward ceilings above the bed."""
    from vibe_cading.tools.step_primitives import as_solid

    _require_positive("max_bridge_mm", max_bridge_mm)
    solid = as_solid(shape_or_wp, label="shape")
    return _check_bridges_impl(
        solid, max_bridge_mm=max_bridge_mm, bed_z=bed_z, ctx=None
    )


# --------------------------------------------------------------------------
# C3 — Minimum wall / pin / floor thickness
# --------------------------------------------------------------------------

def _extract_face_analytics(
    faces: list[Any],
    face_types: list[tuple[str, Any]],
    ctx: dict[str, Any] | None = None,
) -> tuple[Any, Any, Any, Any, Any, Any, Any]:
    """Extract exact B-Rep face AABBs (``AddOptimal_s``) and analytic surface parameters.

    Non-analytic faces (BSpline, Torus, Revolution, etc.) and any degenerate
    analytic UV midpoint fall back to ``_SURF_OTHER`` for conservative handling.
    """
    import numpy as np
    from OCP.BRepGProp import BRepGProp_Face
    from OCP.BRepTools import BRepTools
    from OCP.gp import gp_Pnt, gp_Vec

    n_f = len(faces)
    f_min = np.empty((n_f, 3), dtype=np.float64)
    f_max = np.empty((n_f, 3), dtype=np.float64)
    f_kind = np.zeros(n_f, dtype=np.int8)
    f_p0 = np.zeros((n_f, 3), dtype=np.float64)
    f_dir = np.zeros((n_f, 3), dtype=np.float64)
    f_param = np.zeros(n_f, dtype=np.float64)
    f_sign = np.ones(n_f, dtype=np.float64)

    for idx, (f, (gt, ad)) in enumerate(zip(faces, face_types)):
        x0, y0, z0, x1, y1, z1 = _ctx_get_face_bbox(idx, f, ctx)
        f_min[idx] = (x0 - 1e-4, y0 - 1e-4, z0 - 1e-4)
        f_max[idx] = (x1 + 1e-4, y1 + 1e-4, z1 + 1e-4)

        if gt == "PLANE":
            f_kind[idx] = _SURF_PLANE
            loc = ad.Plane().Location()
            f_p0[idx] = (loc.X(), loc.Y(), loc.Z())
            f_dir[idx] = _plane_normal_from_adaptor(f, ad)
        elif gt == "CYLINDER":
            cyl = ad.Cylinder()
            loc = cyl.Location()
            ax = cyl.Axis().Direction()
            u0, u1, v0, v1 = BRepTools.UVBounds_s(f)
            pt = gp_Pnt()
            vn = gp_Vec()
            BRepGProp_Face(f).Normal(0.5 * (u0 + u1), 0.5 * (v0 + v1), pt, vn)
            dx, dy, dz = pt.X() - loc.X(), pt.Y() - loc.Y(), pt.Z() - loc.Z()
            proj = dx * ax.X() + dy * ax.Y() + dz * ax.Z()
            rx, ry, rz = dx - proj * ax.X(), dy - proj * ax.Y(), dz - proj * ax.Z()
            dot_nr = vn.X() * rx + vn.Y() * ry + vn.Z() * rz
            if abs(dot_nr) <= 1e-12:
                continue  # degenerate normal -> keep _SURF_OTHER
            f_kind[idx] = _SURF_CYLINDER
            f_p0[idx] = (loc.X(), loc.Y(), loc.Z())
            f_dir[idx] = (ax.X(), ax.Y(), ax.Z())
            f_param[idx] = float(cyl.Radius())
            f_sign[idx] = 1.0 if dot_nr > 0.0 else -1.0
        elif gt == "CONE":
            cone = ad.Cone()
            apex = cone.Apex()
            ax = cone.Axis().Direction()
            semi = abs(float(cone.SemiAngle()))
            cos2 = math.cos(semi) ** 2
            u0, u1, v0, v1 = BRepTools.UVBounds_s(f)
            pt = gp_Pnt()
            vn = gp_Vec()
            BRepGProp_Face(f).Normal(0.5 * (u0 + u1), 0.5 * (v0 + v1), pt, vn)
            vx, vy, vz = pt.X() - apex.X(), pt.Y() - apex.Y(), pt.Z() - apex.Z()
            vu = vx * ax.X() + vy * ax.Y() + vz * ax.Z()
            gx = cos2 * vx - vu * ax.X()
            gy = cos2 * vy - vu * ax.Y()
            gz = cos2 * vz - vu * ax.Z()
            dot_ng = vn.X() * gx + vn.Y() * gy + vn.Z() * gz
            if abs(dot_ng) <= 1e-12:
                continue  # degenerate normal -> keep _SURF_OTHER
            f_kind[idx] = _SURF_CONE
            f_p0[idx] = (apex.X(), apex.Y(), apex.Z())
            f_dir[idx] = (ax.X(), ax.Y(), ax.Z())
            f_param[idx] = cos2
            f_sign[idx] = 1.0 if dot_ng > 0.0 else -1.0
        elif gt == "SPHERE":
            sph = ad.Sphere()
            loc = sph.Location()
            u0, u1, v0, v1 = BRepTools.UVBounds_s(f)
            pt = gp_Pnt()
            vn = gp_Vec()
            BRepGProp_Face(f).Normal(0.5 * (u0 + u1), 0.5 * (v0 + v1), pt, vn)
            rx, ry, rz = pt.X() - loc.X(), pt.Y() - loc.Y(), pt.Z() - loc.Z()
            dot_nr = vn.X() * rx + vn.Y() * ry + vn.Z() * rz
            if abs(dot_nr) <= 1e-12:
                continue  # degenerate normal -> keep _SURF_OTHER
            f_kind[idx] = _SURF_SPHERE
            f_p0[idx] = (loc.X(), loc.Y(), loc.Z())
            f_param[idx] = float(sph.Radius())
            f_sign[idx] = 1.0 if dot_nr > 0.0 else -1.0

    return f_min, f_max, f_kind, f_p0, f_dir, f_param, f_sign


def _generate_c3_samples(
    verts: Any, tris: Any, tri_face: Any, spacing: float
) -> tuple[Any, Any, Any, Any]:
    """Vectorized uniform per-triangle surface sampling matching the C3 grid."""
    import numpy as np

    if len(tris) == 0:
        z3 = np.empty((0, 3), dtype=np.float64)
        zi = np.empty((0,), dtype=np.int32)
        return z3, z3, zi, zi

    v0 = verts[tris[:, 0]]
    v1 = verts[tris[:, 1]]
    v2 = verts[tris[:, 2]]

    n = np.cross(v1 - v0, v2 - v0)
    nlen = np.sqrt(n[:, 0] ** 2 + n[:, 1] ** 2 + n[:, 2] ** 2)
    valid = nlen > 0.0
    if not np.any(valid):
        z3 = np.empty((0, 3), dtype=np.float64)
        zi = np.empty((0,), dtype=np.int32)
        return z3, z3, zi, zi

    orig_tri_idx = np.nonzero(valid)[0].astype(np.int32)
    v0, v1, v2 = v0[valid], v1[valid], v2[valid]
    n = n[valid] / nlen[valid, None]
    tf = tri_face[valid]

    d0 = v1 - v0
    d1 = v2 - v1
    d2 = v0 - v2
    l0 = np.sqrt(d0[:, 0] ** 2 + d0[:, 1] ** 2 + d0[:, 2] ** 2)
    l1 = np.sqrt(d1[:, 0] ** 2 + d1[:, 1] ** 2 + d1[:, 2] ** 2)
    l2 = np.sqrt(d2[:, 0] ** 2 + d2[:, 1] ** 2 + d2[:, 2] ** 2)

    pa = v0.copy()
    pb = v1.copy()
    pc = v2.copy()
    m1 = (l1 > l0) & (l1 >= l2)
    m2 = (l2 > l0) & (l2 > l1)
    pa[m1], pb[m1], pc[m1] = v1[m1], v2[m1], v0[m1]
    pa[m2], pb[m2], pc[m2] = v2[m2], v0[m2], v1[m2]

    ab = pb - pa
    ac = pc - pa
    seg_len = np.sqrt(ab[:, 0] ** 2 + ab[:, 1] ** 2 + ab[:, 2] ** 2)
    e1 = ab / seg_len[:, None]
    e2 = np.cross(n, e1)
    cx = ac[:, 0] * e1[:, 0] + ac[:, 1] * e1[:, 1] + ac[:, 2] * e1[:, 2]
    cy = ac[:, 0] * e2[:, 0] + ac[:, 1] * e2[:, 1] + ac[:, 2] * e2[:, 2]

    pos = cy > 0.0
    if not np.any(pos):
        z3 = np.empty((0, 3), dtype=np.float64)
        zi = np.empty((0,), dtype=np.int32)
        return z3, z3, zi, zi

    pa, e1, e2, n = pa[pos], e1[pos], e2[pos], n[pos]
    seg_len, cx, cy = seg_len[pos], cx[pos], cy[pos]
    tf = tf[pos]
    orig_tri_idx = orig_tri_idx[pos]

    ny = np.maximum(1, np.ceil(cy / spacing).astype(np.int32))
    total_rows = int(ny.sum())
    tri_for_row = np.repeat(np.arange(len(ny), dtype=np.int32), ny)
    starts = np.empty(len(ny), dtype=np.int32)
    starts[0] = 0
    if len(ny) > 1:
        np.cumsum(ny[:-1], out=starts[1:])
    j_idx = np.arange(total_rows, dtype=np.int32) - np.repeat(starts, ny)

    t_y = (j_idx + 0.5) / ny[tri_for_row]
    r_cx = cx[tri_for_row]
    r_seg = seg_len[tri_for_row]
    x0 = t_y * r_cx
    x1 = r_seg + t_y * (r_cx - r_seg)
    nx = np.maximum(1, np.ceil((x1 - x0) / spacing).astype(np.int32))

    total_pts = int(nx.sum())
    row_for_pt = np.repeat(np.arange(total_rows, dtype=np.int32), nx)
    rstarts = np.empty(total_rows, dtype=np.int32)
    rstarts[0] = 0
    if total_rows > 1:
        np.cumsum(nx[:-1], out=rstarts[1:])
    i_idx = np.arange(total_pts, dtype=np.int32) - np.repeat(rstarts, nx)

    p_x0 = x0[row_for_pt]
    p_x1 = x1[row_for_pt]
    p_nx = nx[row_for_pt]
    x = p_x0 + (p_x1 - p_x0) * (i_idx + 0.5) / p_nx
    p_ty = t_y[row_for_pt]
    t_idx = tri_for_row[row_for_pt]

    P = pa[t_idx] + x[:, None] * e1[t_idx] + (p_ty * cy[t_idx])[:, None] * e2[t_idx]
    N = n[t_idx]
    return P, N, tf[t_idx], orig_tri_idx[t_idx]


def _analytic_pair_eval(
    P_sub: Any,
    D_sub: Any,
    f_idx_sub: Any,
    f_min: Any,
    f_max: Any,
    f_kind: Any,
    f_p0: Any,
    f_dir: Any,
    f_param: Any,
    f_sign: Any,
    *,
    out_range: tuple[float, float] | None,
    in_range: tuple[float, float] | None,
) -> tuple[Any, Any, Any]:
    """Exact untrimmed analytical ray-surface filter for ``(ray, face)`` pairs.

    Because every trimmed B-Rep face is a subset of its untrimmed surface,
    filtering by untrimmed hits within ``out_range`` (for ``Out`` transitions)
    and/or ``in_range`` (for ``In`` transitions) plus face AABB containment
    never drops a true B-Rep hit. Non-analytic and grazing pairs conservatively
    report ``w_out = out_range[0]`` and ``w_in = in_range[1]`` so they are
    always passed to OCCT for exact evaluation.
    """
    import numpy as np

    m = len(f_idx_sub)
    keep = np.zeros(m, dtype=bool)
    w_out = np.full(m, np.inf, dtype=np.float64)
    w_in = np.full(m, -np.inf, dtype=np.float64)
    kinds = f_kind[f_idx_sub]

    want_out = out_range is not None
    want_in = in_range is not None
    out_lo, out_hi = out_range if out_range is not None else (0.0, -1.0)
    in_lo, in_hi = in_range if in_range is not None else (1.0, 0.0)

    def _mark_conservative(gi: Any) -> None:
        keep[gi] = True
        if want_out:
            w_out[gi] = np.minimum(w_out[gi], out_lo)
        if want_in:
            w_in[gi] = np.maximum(w_in[gi], in_hi)

    # 0. Non-analytic surfaces -> conservatively keep
    m_oth = kinds == _SURF_OTHER
    if np.any(m_oth):
        _mark_conservative(np.nonzero(m_oth)[0])

    # 1. Plane
    m_pl = kinds == _SURF_PLANE
    if np.any(m_pl):
        idx = np.nonzero(m_pl)[0]
        fi = f_idx_sub[idx]
        Pi = P_sub[idx]
        Di = D_sub[idx]
        Ni = f_dir[fi]
        Oi = f_p0[fi]
        dn = np.einsum("ij,ij->i", Di, Ni)
        ok_dir = np.zeros(len(idx), dtype=bool)
        if want_out:
            ok_dir |= dn > 1e-12
        if want_in:
            ok_dir |= dn < -1e-12
        if np.any(ok_dir):
            sub = np.nonzero(ok_dir)[0]
            gi = idx[sub]
            fi_s = fi[sub]
            dn_s = dn[sub]
            w = np.einsum("ij,ij->i", Oi[sub] - Pi[sub], Ni[sub]) / dn_s
            in_rng = np.zeros(len(sub), dtype=bool)
            if want_out:
                in_rng |= (dn_s > 0.0) & (w >= out_lo) & (w <= out_hi)
            if want_in:
                in_rng |= (dn_s < 0.0) & (w >= in_lo) & (w <= in_hi)
            if np.any(in_rng):
                s2 = np.nonzero(in_rng)[0]
                gi2 = gi[s2]
                fi2 = fi_s[s2]
                w2 = w[s2]
                q = Pi[sub[s2]] + w2[:, None] * Di[sub[s2]]
                in_bb = np.all((q >= f_min[fi2]) & (q <= f_max[fi2]), axis=1)
                if np.any(in_bb):
                    gi3 = gi2[in_bb]
                    w3 = w2[in_bb]
                    dn3 = dn_s[s2][in_bb]
                    keep[gi3] = True
                    if want_out:
                        om = dn3 > 0.0
                        w_out[gi3[om]] = np.minimum(w_out[gi3[om]], w3[om])
                    if want_in:
                        im = dn3 < 0.0
                        w_in[gi3[im]] = np.maximum(w_in[gi3[im]], w3[im])

    def _accept_quad_roots(
        gi_d: Any,
        fi_d: Any,
        Pi_d: Any,
        Di_d: Any,
        w_cand: Any,
        tr_sign: Any,
        graz: Any,
    ) -> None:
        ok_out = (
            ((tr_sign > 0.0) | graz) & (w_cand >= out_lo) & (w_cand <= out_hi)
            if want_out
            else np.zeros(len(w_cand), dtype=bool)
        )
        ok_in = (
            ((tr_sign < 0.0) | graz) & (w_cand >= in_lo) & (w_cand <= in_hi)
            if want_in
            else np.zeros(len(w_cand), dtype=bool)
        )
        ok_w = ok_out | ok_in
        if not np.any(ok_w):
            return
        s2 = np.nonzero(ok_w)[0]
        q = Pi_d[s2] + w_cand[s2, None] * Di_d[s2]
        in_bb = np.all((q >= f_min[fi_d[s2]]) & (q <= f_max[fi_d[s2]]), axis=1)
        if not np.any(in_bb):
            return
        s3 = s2[in_bb]
        gi3 = gi_d[s3]
        w3 = w_cand[s3]
        keep[gi3] = True
        if want_out:
            om = ok_out[s3]
            if np.any(om):
                g_o = gi3[om]
                w_out[g_o] = np.minimum(w_out[g_o], w3[om])
        if want_in:
            im = ok_in[s3]
            if np.any(im):
                g_i = gi3[im]
                w_in[g_i] = np.maximum(w_in[g_i], w3[im])

    # 2. Cylinder
    m_cy = kinds == _SURF_CYLINDER
    if np.any(m_cy):
        idx = np.nonzero(m_cy)[0]
        fi = f_idx_sub[idx]
        Pi = P_sub[idx]
        Di = D_sub[idx]
        Ai = f_p0[fi]
        Ui = f_dir[fi]
        Ri = f_param[fi]
        si = f_sign[fi]

        dp = Pi - Ai
        dp_u = np.einsum("ij,ij->i", dp, Ui)
        d_u = np.einsum("ij,ij->i", Di, Ui)
        dp_p = dp - dp_u[:, None] * Ui
        d_p = Di - d_u[:, None] * Ui

        a = np.einsum("ij,ij->i", d_p, d_p)
        b = np.einsum("ij,ij->i", dp_p, d_p)
        c = np.einsum("ij,ij->i", dp_p, dp_p) - Ri * Ri

        par = a <= 1e-12
        if np.any(par):
            p_sub = np.nonzero(par)[0]
            near = (
                np.abs(np.sqrt(np.maximum(0.0, c[p_sub] + Ri[p_sub] ** 2)) - Ri[p_sub])
                <= 1e-2
            )
            if np.any(near):
                _mark_conservative(idx[p_sub[near]])

        npar = ~par
        if np.any(npar):
            np_sub = np.nonzero(npar)[0]
            a_s = a[np_sub]
            b_s = b[np_sub]
            c_s = c[np_sub]
            disc = b_s * b_s - a_s * c_s
            ok_d = disc >= -1e-9 * a_s
            if np.any(ok_d):
                d_sub = np_sub[ok_d]
                a2 = a[d_sub]
                b2 = b[d_sub]
                sq = np.sqrt(np.maximum(0.0, disc[ok_d]))
                graz = sq <= 1e-5 * a2
                w1 = (-b2 - sq) / a2
                w2 = (-b2 + sq) / a2
                gi_d = idx[d_sub]
                fi_d = fi[d_sub]
                si_d = si[d_sub]
                Pi_d = Pi[d_sub]
                Di_d = Di[d_sub]
                _accept_quad_roots(gi_d, fi_d, Pi_d, Di_d, w1, -si_d, graz)
                _accept_quad_roots(gi_d, fi_d, Pi_d, Di_d, w2, si_d, graz)

    # 3. Cone
    m_co = kinds == _SURF_CONE
    if np.any(m_co):
        idx = np.nonzero(m_co)[0]
        fi = f_idx_sub[idx]
        Pi = P_sub[idx]
        Di = D_sub[idx]
        Ai = f_p0[fi]
        Ui = f_dir[fi]
        cos2 = f_param[fi]
        si = f_sign[fi]

        v = Pi - Ai
        vu = np.einsum("ij,ij->i", v, Ui)
        du = np.einsum("ij,ij->i", Di, Ui)
        a = cos2 - du * du
        b = cos2 * np.einsum("ij,ij->i", v, Di) - vu * du
        c = cos2 * np.einsum("ij,ij->i", v, v) - vu * vu

        lin = np.abs(a) <= 1e-11
        if np.any(lin):
            _mark_conservative(idx[np.nonzero(lin)[0]])

        quad = ~lin
        if np.any(quad):
            q_sub = np.nonzero(quad)[0]
            a_s = a[q_sub]
            b_s = b[q_sub]
            c_s = c[q_sub]
            disc = b_s * b_s - a_s * c_s
            ok_d = disc >= -1e-9 * np.abs(a_s)
            if np.any(ok_d):
                d_sub = q_sub[ok_d]
                a2 = a[d_sub]
                b2 = b[d_sub]
                sq = np.sqrt(np.maximum(0.0, disc[ok_d]))
                graz = sq <= 1e-5 * np.abs(a2)
                w1 = (-b2 - sq) / a2
                w2 = (-b2 + sq) / a2
                gi_d = idx[d_sub]
                fi_d = fi[d_sub]
                si_d = si[d_sub]
                Pi_d = Pi[d_sub]
                Di_d = Di[d_sub]
                _accept_quad_roots(gi_d, fi_d, Pi_d, Di_d, w1, -si_d, graz)
                _accept_quad_roots(gi_d, fi_d, Pi_d, Di_d, w2, si_d, graz)

    # 4. Sphere
    m_sp = kinds == _SURF_SPHERE
    if np.any(m_sp):
        idx = np.nonzero(m_sp)[0]
        fi = f_idx_sub[idx]
        Pi = P_sub[idx]
        Di = D_sub[idx]
        Ci = f_p0[fi]
        Ri = f_param[fi]
        si = f_sign[fi]

        v = Pi - Ci
        b = np.einsum("ij,ij->i", v, Di)
        c = np.einsum("ij,ij->i", v, v) - Ri * Ri
        disc = b * b - c
        ok_d = disc >= -1e-9
        if np.any(ok_d):
            d_sub = np.nonzero(ok_d)[0]
            b2 = b[d_sub]
            sq = np.sqrt(np.maximum(0.0, disc[d_sub]))
            graz = sq <= 1e-5
            w1 = -b2 - sq
            w2 = -b2 + sq
            gi_d = idx[d_sub]
            fi_d = fi[d_sub]
            si_d = si[d_sub]
            Pi_d = Pi[d_sub]
            Di_d = Di[d_sub]
            _accept_quad_roots(gi_d, fi_d, Pi_d, Di_d, w1, -si_d, graz)
            _accept_quad_roots(gi_d, fi_d, Pi_d, Di_d, w2, si_d, graz)

    return keep, w_out, w_in


def _query_planes_direct(
    P: Any,
    D: Any,
    src_face: Any,
    pl_faces: Any,
    f_min: Any,
    f_max: Any,
    f_p0: Any,
    f_dir: Any,
    w_out_lo: float,
    w_hi: float,
    acc_r: list[Any],
    acc_f: list[Any],
    acc_w: list[Any],
) -> None:
    """BLAS-accelerated exact ray-plane candidate finder for ``<= 256`` planar faces."""
    import numpy as np

    n_pl = f_dir[pl_faces]
    o_dot_n = np.einsum("ij,ij->i", f_p0[pl_faces], n_pl)
    n_t = np.ascontiguousarray(n_pl.T)
    bmin_pl = f_min[pl_faces]
    bmax_pl = f_max[pl_faces]

    n_rays = len(P)
    chunk = 4096
    for s in range(0, n_rays, chunk):
        e = min(s + chunk, n_rays)
        pc = P[s:e]
        dc = D[s:e]
        dn = dc @ n_t
        pos = dn > 1e-12
        if not np.any(pos):
            continue
        p_dot_n = pc @ n_t
        w = (o_dot_n[None, :] - p_dot_n) / np.where(pos, dn, 1.0)
        cand = pos & (w >= w_out_lo) & (w <= w_hi)
        if not np.any(cand):
            continue
        ri, fi_l = np.nonzero(cand)
        rg = (s + ri).astype(np.int32)
        fo = pl_faces[fi_l]
        not_self = fo != src_face[rg]
        if not np.any(not_self):
            continue
        ri, fi_l, rg, fo = ri[not_self], fi_l[not_self], rg[not_self], fo[not_self]
        wv = w[ri, fi_l]
        q = pc[ri] + wv[:, None] * dc[ri]
        in_bb = np.all((q >= bmin_pl[fi_l]) & (q <= bmax_pl[fi_l]), axis=1)
        if np.any(in_bb):
            acc_r.append(rg[in_bb])
            acc_f.append(fo[in_bb])
            acc_w.append(wv[in_bb])


def _check_wall_thickness_impl(
    solid: Any,
    *,
    e: float,
    h: float,
    spacing: float | None,
    tol: float,
    max_reported: int,
    ctx: dict[str, Any] | None,
) -> dict[str, Any]:
    import numpy as np
    from OCP.gp import gp_Dir, gp_Lin, gp_Pnt
    from OCP.IntCurvesFace import IntCurvesFace_Intersector
    from OCP.IntCurveSurface import IntCurveSurface_In, IntCurveSurface_Out
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer

    occ = solid.to_ocp()
    spacing = e if spacing is None else spacing
    threshold, pin_limit = max(3.0 * e, 4.0 * h), 3.0 * e
    thresholds = {
        "wall": round(2.0 * e, 4),
        "pin": round(3.0 * e, 4),
        "floor": round(4.0 * h, 4),
    }

    faces, face_types, verts, tris, tri_face, face_defl = _extract_face_mesh(occ, tol, ctx)
    exp_chk = TopExp_Explorer(occ, TopAbs_FACE)
    n_exp = 0
    while exp_chk.More():
        n_exp += 1
        exp_chk.Next()
    analytics_ctx = ctx
    if n_exp != len(faces):
        faces, face_types, verts, tris, tri_face, face_defl = _extract_face_mesh(
            occ, tol, None, preserve_orientations=True
        )
        analytics_ctx = None
    P, N, src_face, src_tri = _generate_c3_samples(verts, tris, tri_face, spacing)
    if len(P) == 0 or len(faces) == 0:
        return {
            "ok": True,
            "thresholds": thresholds,
            "fail_count": 0,
            "min_by_kind": {"wall": None, "pin": None, "floor": None},
            "violations": [],
        }

    D = -N
    f_min, f_max, f_kind, f_p0, f_dir, f_param, f_sign = _extract_face_analytics(
        faces, face_types, analytics_ctx
    )

    pl_faces = np.nonzero(f_kind == _SURF_PLANE)[0].astype(np.int32)
    curved_anal_faces = np.nonzero(
        (f_kind == _SURF_CYLINDER) | (f_kind == _SURF_CONE) | (f_kind == _SURF_SPHERE)
    )[0].astype(np.int32)
    other_faces = np.nonzero(f_kind == _SURF_OTHER)[0].astype(np.int32)

    # Full face BVH used for batched entry-face lookup and pin-check rays.
    fbvh = _build_bvh(f_min, f_max, leaf_size=16)
    f_ord_orig = fbvh["order"]
    ff_min = f_min[f_ord_orig]
    ff_max = f_max[f_ord_orig]

    pl_bvh = None
    if len(pl_faces) > 256:
        pl_bvh = _build_bvh(f_min[pl_faces], f_max[pl_faces], leaf_size=24)
        pl_ord_orig = pl_faces[pl_bvh["order"]]
        plf_min = f_min[pl_ord_orig]
        plf_max = f_max[pl_ord_orig]

    ca_bvh = None
    if len(curved_anal_faces) > 0:
        ca_bvh = _build_bvh(
            f_min[curved_anal_faces], f_max[curved_anal_faces], leaf_size=12
        )
        ca_ord_orig = curved_anal_faces[ca_bvh["order"]]
        caf_min = f_min[ca_ord_orig]
        caf_max = f_max[ca_ord_orig]

    # Mini triangle BVH for healthy non-analytic faces (BSpline, Torus, etc.),
    # with automatic exact-AABB fallback if a face is poorly/unhealthily meshed
    # (negative B-Rep area or >10% area discrepancy between mesh and B-Rep).
    obvh = None
    other_fb_bvh = None
    if len(other_faces) > 0:
        other_mesh_faces: list[int] = []
        other_fb_faces_list: list[int] = []
        other_mask_f = f_kind == _SURF_OTHER
        all_other_tris = np.nonzero(other_mask_f[tri_face])[0].astype(np.int32)
        mesh_area_by_f: dict[int, float] = {}
        if len(all_other_tris) > 0:
            ot_all = tris[all_other_tris]
            oc = np.cross(
                verts[ot_all[:, 1]] - verts[ot_all[:, 0]],
                verts[ot_all[:, 2]] - verts[ot_all[:, 0]],
            )
            oa = 0.5 * np.sqrt(oc[:, 0] ** 2 + oc[:, 1] ** 2 + oc[:, 2] ** 2)
            for f_i in other_faces.tolist():
                m_f = tri_face[all_other_tris] == f_i
                mesh_area_by_f[f_i] = float(oa[m_f].sum()) if np.any(m_f) else 0.0
        for f_i in other_faces.tolist():
            brep_a, _ = _face_area_and_center(faces[f_i])
            mesh_a = mesh_area_by_f.get(f_i, 0.0)
            if (
                brep_a <= 1e-12
                or mesh_a <= 0.0
                or abs(mesh_a - brep_a) > 0.10 * brep_a
            ):
                other_fb_faces_list.append(f_i)
            else:
                other_mesh_faces.append(f_i)

        if other_mesh_faces:
            healthy_mask = np.zeros(len(faces), dtype=bool)
            healthy_mask[other_mesh_faces] = True
            other_tri_idx = np.nonzero(healthy_mask[tri_face])[0].astype(np.int32)
            if len(other_tri_idx) > 0:
                ot = tris[other_tri_idx]
                ov0, ov1, ov2 = verts[ot[:, 0]], verts[ot[:, 1]], verts[ot[:, 2]]
                on_raw = np.cross(ov1 - ov0, ov2 - ov0)
                on_len = np.sqrt(
                    on_raw[:, 0] ** 2 + on_raw[:, 1] ** 2 + on_raw[:, 2] ** 2
                )
                on_u = np.divide(
                    on_raw,
                    on_len[:, None],
                    out=np.zeros_like(on_raw),
                    where=on_len[:, None] > 0,
                )
                of_t = tri_face[other_tri_idx]
                opad = face_defl[of_t] + 2e-3
                ot_min = np.minimum(np.minimum(ov0, ov1), ov2) - opad[:, None]
                ot_max = np.maximum(np.maximum(ov0, ov1), ov2) + opad[:, None]
                obvh = _build_bvh(ot_min, ot_max, leaf_size=16)
                o_ord = obvh["order"]
                ot_min_o = ot_min[o_ord]
                ot_max_o = ot_max[o_ord]
                ot_v0_o = ov0[o_ord]
                ot_n_o = on_u[o_ord]
                ot_pad_o = opad[o_ord]
                ot_face_o = of_t[o_ord]
                ot_orig_o = other_tri_idx[o_ord]

        if other_fb_faces_list:
            other_fb_arr = np.asarray(other_fb_faces_list, dtype=np.int32)
            other_fb_bvh = _build_bvh(
                f_min[other_fb_arr], f_max[other_fb_arr], leaf_size=8
            )
            ofb_ord_orig = other_fb_arr[other_fb_bvh["order"]]
            ofb_min = f_min[ofb_ord_orig]
            ofb_max = f_max[ofb_ord_orig]

    w_lo = -(tol + 1e-3)
    w_hi = threshold + tol + 1e-3
    w_out_lo = 1e-5 - tol - 1e-3
    entry_pad = tol + 1e-3

    n_rays = len(P)
    d_safe = np.where(np.abs(D) < 1e-15, np.where(D >= 0.0, 1e-15, -1e-15), D)
    inv_D = 1.0 / d_safe

    acc_r: list[Any] = []
    acc_f: list[Any] = []
    acc_w: list[Any] = []
    chunk_size = 16384

    # 1) Planar exit candidates
    if len(pl_faces) > 0:
        if pl_bvh is None:
            _query_planes_direct(
                P, D, src_face, pl_faces, f_min, f_max, f_p0, f_dir,
                w_out_lo, w_hi, acc_r, acc_f, acc_w,
            )
        else:
            p_nmin, p_nmax = pl_bvh["node_min"], pl_bvh["node_max"]
            p_nleft, p_nright = pl_bvh["node_left"], pl_bvh["node_right"]
            p_nstart, p_ncount = pl_bvh["node_start"], pl_bvh["node_count"]
            pl_o_n = f_dir[pl_ord_orig]
            pl_o_odn = np.einsum("ij,ij->i", f_p0[pl_ord_orig], pl_o_n)
            for start in range(0, n_rays, chunk_size):
                rids_all = np.arange(start, min(start + chunk_size, n_rays), dtype=np.int32)
                stack = [(0, rids_all)]
                while stack:
                    nid, rids = stack.pop()
                    cnt = p_ncount[nid]
                    if cnt > 0:
                        s = p_nstart[nid]
                        e_idx = s + cnt
                        Pr = P[rids]
                        Dc = D[rids]
                        n_t = pl_o_n[s:e_idx].T
                        dn = Dc @ n_t
                        pos = dn > 1e-12
                        if not np.any(pos):
                            continue
                        w = (pl_o_odn[None, s:e_idx] - (Pr @ n_t)) / np.where(pos, dn, 1.0)
                        cand = pos & (w >= w_out_lo) & (w <= w_hi)
                        if not np.any(cand):
                            continue
                        ri_l, fj_l = np.nonzero(cand)
                        rg = rids[ri_l]
                        fo = pl_ord_orig[s + fj_l]
                        ns = fo != src_face[rg]
                        if not np.any(ns):
                            continue
                        ri_l, fj_l, rg, fo = ri_l[ns], fj_l[ns], rg[ns], fo[ns]
                        wv = w[ri_l, fj_l]
                        q = Pr[ri_l] + wv[:, None] * Dc[ri_l]
                        in_bb = np.all(
                            (q >= plf_min[s + fj_l]) & (q <= plf_max[s + fj_l]),
                            axis=1,
                        )
                        if np.any(in_bb):
                            acc_r.append(rg[in_bb])
                            acc_f.append(fo[in_bb])
                            acc_w.append(wv[in_bb])
                        continue
                    lid, rid = p_nleft[nid], p_nright[nid]
                    Pr = P[rids]
                    iDr = inv_D[rids]
                    hl = _ray_box_hits(Pr, iDr, w_out_lo, w_hi, p_nmin[lid], p_nmax[lid])
                    if np.any(hl):
                        stack.append((lid, rids[hl]))
                    hr = _ray_box_hits(Pr, iDr, w_out_lo, w_hi, p_nmin[rid], p_nmax[rid])
                    if np.any(hr):
                        stack.append((rid, rids[hr]))

    # 2) Curved analytic exit candidates (Cylinder / Cone / Sphere)
    if ca_bvh is not None:
        c_nmin, c_nmax = ca_bvh["node_min"], ca_bvh["node_max"]
        c_nleft, c_nright = ca_bvh["node_left"], ca_bvh["node_right"]
        c_nstart, c_ncount = ca_bvh["node_start"], ca_bvh["node_count"]
        for start in range(0, n_rays, chunk_size):
            rids_all = np.arange(start, min(start + chunk_size, n_rays), dtype=np.int32)
            stack = [(0, rids_all)]
            while stack:
                nid, rids = stack.pop()
                cnt = c_ncount[nid]
                if cnt > 0:
                    s = c_nstart[nid]
                    e_idx = s + cnt
                    Pr = P[rids]
                    iDr = inv_D[rids]
                    t1 = (caf_min[None, s:e_idx, :] - Pr[:, None, :]) * iDr[:, None, :]
                    t2 = (caf_max[None, s:e_idx, :] - Pr[:, None, :]) * iDr[:, None, :]
                    tmin = np.minimum(t1, t2).max(axis=2)
                    tmax = np.maximum(t1, t2).min(axis=2)
                    hit = (tmax >= np.maximum(tmin, w_out_lo)) & (tmin <= w_hi)
                    if not np.any(hit):
                        continue
                    ri_l, fj_l = np.nonzero(hit)
                    f_orig = ca_ord_orig[s + fj_l]
                    r_glob = rids[ri_l]
                    keep, w_out_v, _ = _analytic_pair_eval(
                        Pr[ri_l], D[r_glob], f_orig,
                        f_min, f_max, f_kind, f_p0, f_dir, f_param, f_sign,
                        out_range=(w_out_lo, w_hi), in_range=None,
                    )
                    if np.any(keep):
                        acc_r.append(r_glob[keep])
                        acc_f.append(f_orig[keep])
                        acc_w.append(w_out_v[keep])
                    continue
                lid, rid = c_nleft[nid], c_nright[nid]
                Pr = P[rids]
                iDr = inv_D[rids]
                hl = _ray_box_hits(Pr, iDr, w_out_lo, w_hi, c_nmin[lid], c_nmax[lid])
                if np.any(hl):
                    stack.append((lid, rids[hl]))
                hr = _ray_box_hits(Pr, iDr, w_out_lo, w_hi, c_nmin[rid], c_nmax[rid])
                if np.any(hr):
                    stack.append((rid, rids[hr]))

    # 3) Non-analytic exit candidates (BSpline / Torus / etc.)
    if obvh is not None:
        o_nmin, o_nmax = obvh["node_min"], obvh["node_max"]
        o_nleft, o_nright = obvh["node_left"], obvh["node_right"]
        o_nstart, o_ncount = obvh["node_start"], obvh["node_count"]
        for start in range(0, n_rays, chunk_size):
            rids_all = np.arange(start, min(start + chunk_size, n_rays), dtype=np.int32)
            stack = [(0, rids_all)]
            while stack:
                nid, rids = stack.pop()
                cnt = o_ncount[nid]
                if cnt > 0:
                    s = o_nstart[nid]
                    e_idx = s + cnt
                    Pr = P[rids]
                    iDr = inv_D[rids]
                    t1 = (ot_min_o[None, s:e_idx, :] - Pr[:, None, :]) * iDr[:, None, :]
                    t2 = (ot_max_o[None, s:e_idx, :] - Pr[:, None, :]) * iDr[:, None, :]
                    tmin = np.minimum(t1, t2).max(axis=2)
                    tmax = np.maximum(t1, t2).min(axis=2)
                    hit = (tmax >= np.maximum(tmin, w_out_lo)) & (tmin <= w_hi)
                    if not np.any(hit):
                        continue
                    ri_l, tj_l = np.nonzero(hit)
                    tj = s + tj_l
                    r_glob = rids[ri_l]
                    not_self = ot_orig_o[tj] != src_tri[r_glob]
                    if not np.any(not_self):
                        continue
                    ri_l, tj, r_glob = ri_l[not_self], tj[not_self], r_glob[not_self]
                    Di = D[r_glob]
                    nj = ot_n_o[tj]
                    dn = np.einsum("ij,ij->i", Di, nj)
                    # Reject entry-side neighbor triangles (d·n ~ -1) while keeping all
                    # exit and grazing curved triangles (d·n > -0.5).
                    ok_n = dn > -0.5
                    if not np.any(ok_n):
                        continue
                    ri_l, tj, r_glob, nj, dn = (
                        ri_l[ok_n], tj[ok_n], r_glob[ok_n], nj[ok_n], dn[ok_n]
                    )
                    s_base = np.einsum("ij,ij->i", Pr[ri_l] - ot_v0_o[tj], nj)
                    s0 = s_base + w_out_lo * dn
                    s1 = s_base + w_hi * dn
                    padj = ot_pad_o[tj]
                    ok_s = ~(((s0 > padj) & (s1 > padj)) | ((s0 < -padj) & (s1 < -padj)))
                    if np.any(ok_s):
                        rg_k = r_glob[ok_s]
                        acc_r.append(rg_k)
                        acc_f.append(ot_face_o[tj[ok_s]])
                        acc_w.append(np.full(len(rg_k), w_out_lo, dtype=np.float64))
                    continue
                lid, rid = o_nleft[nid], o_nright[nid]
                Pr = P[rids]
                iDr = inv_D[rids]
                hl = _ray_box_hits(Pr, iDr, w_out_lo, w_hi, o_nmin[lid], o_nmax[lid])
                if np.any(hl):
                    stack.append((lid, rids[hl]))
                hr = _ray_box_hits(Pr, iDr, w_out_lo, w_hi, o_nmin[rid], o_nmax[rid])
                if np.any(hr):
                    stack.append((rid, rids[hr]))

    # 3b) Fallback face-AABB pass for any badly-meshed non-analytic faces
    if other_fb_bvh is not None:
        fb_nmin, fb_nmax = other_fb_bvh["node_min"], other_fb_bvh["node_max"]
        fb_nleft, fb_nright = other_fb_bvh["node_left"], other_fb_bvh["node_right"]
        fb_nstart, fb_ncount = other_fb_bvh["node_start"], other_fb_bvh["node_count"]
        for start in range(0, n_rays, chunk_size):
            rids_all = np.arange(start, min(start + chunk_size, n_rays), dtype=np.int32)
            stack = [(0, rids_all)]
            while stack:
                nid, rids = stack.pop()
                cnt = fb_ncount[nid]
                if cnt > 0:
                    s = fb_nstart[nid]
                    e_idx = s + cnt
                    Pr = P[rids]
                    iDr = inv_D[rids]
                    t1 = (ofb_min[None, s:e_idx, :] - Pr[:, None, :]) * iDr[:, None, :]
                    t2 = (ofb_max[None, s:e_idx, :] - Pr[:, None, :]) * iDr[:, None, :]
                    tmin = np.minimum(t1, t2).max(axis=2)
                    tmax = np.maximum(t1, t2).min(axis=2)
                    hit = (tmax >= np.maximum(tmin, w_out_lo)) & (tmin <= w_hi)
                    if np.any(hit):
                        ri_l, fj_l = np.nonzero(hit)
                        rg_k = rids[ri_l]
                        acc_r.append(rg_k)
                        acc_f.append(ofb_ord_orig[s + fj_l])
                        acc_w.append(np.full(len(rg_k), w_out_lo, dtype=np.float64))
                    continue
                lid, rid = fb_nleft[nid], fb_nright[nid]
                Pr = P[rids]
                iDr = inv_D[rids]
                hl = _ray_box_hits(Pr, iDr, w_out_lo, w_hi, fb_nmin[lid], fb_nmax[lid])
                if np.any(hl):
                    stack.append((lid, rids[hl]))
                hr = _ray_box_hits(Pr, iDr, w_out_lo, w_hi, fb_nmin[rid], fb_nmax[rid])
                if np.any(hr):
                    stack.append((rid, rids[hr]))

    if not acc_r:
        return {
            "ok": True,
            "thresholds": thresholds,
            "fail_count": 0,
            "min_by_kind": {"wall": None, "pin": None, "floor": None},
            "violations": [],
        }

    all_r = np.concatenate(acc_r)
    all_f = np.concatenate(acc_f)
    all_w = np.concatenate(acc_w)
    order_rw = np.lexsort((all_w, all_r))
    all_r = all_r[order_rw]
    all_f = all_f[order_rw]
    all_w = all_w[order_rw]
    surv_rids, group_starts = np.unique(all_r, return_index=True)

    # Batched entry-face lookup for surviving rays (used only if src_face does not yield |t_in| <= 1e-7).
    f_nmin, f_nmax = fbvh["node_min"], fbvh["node_max"]
    f_nleft, f_nright = fbvh["node_left"], fbvh["node_right"]
    f_nstart, f_ncount = fbvh["node_start"], fbvh["node_count"]

    entry_faces_by_g: list[list[int]] = [[] for _ in range(len(surv_rids))]
    P_s = P[surv_rids]
    pmin_s = P_s - entry_pad
    pmax_s = P_s + entry_pad
    stack_e = [(0, np.arange(len(surv_rids), dtype=np.int32))]
    while stack_e:
        nid, local_ids = stack_e.pop()
        cnt = f_ncount[nid]
        if cnt > 0:
            s = f_nstart[nid]
            e_idx = s + cnt
            ov = np.all(
                (pmin_s[local_ids, None, :] <= ff_max[None, s:e_idx, :])
                & (pmax_s[local_ids, None, :] >= ff_min[None, s:e_idx, :]),
                axis=2,
            )
            li, fj_l = np.nonzero(ov)
            for l_i, fo in zip(local_ids[li].tolist(), f_ord_orig[s + fj_l].tolist()):
                entry_faces_by_g[l_i].append(fo)
            continue
        lid, rid = f_nleft[nid], f_nright[nid]
        hl = np.all(
            (pmin_s[local_ids] <= f_nmax[lid]) & (pmax_s[local_ids] >= f_nmin[lid]),
            axis=1,
        )
        if np.any(hl):
            stack_e.append((lid, local_ids[hl]))
        hr = np.all(
            (pmin_s[local_ids] <= f_nmax[rid]) & (pmax_s[local_ids] >= f_nmin[rid]),
            axis=1,
        )
        if np.any(hr):
            stack_e.append((rid, local_ids[hr]))

    face_inter: dict[int, Any] = {}

    def _get_inter(f_idx: int) -> Any:
        inter = face_inter.get(f_idx)
        if inter is None:
            inter = IntCurvesFace_Intersector(faces[f_idx], 1e-6)
            face_inter[f_idx] = inter
        return inter

    min_by_kind_raw: dict[str, float | None] = {"wall": None, "pin": None, "floor": None}
    violations: list[tuple[float, str, tuple[float, float, float]]] = []
    pin_pending: list[tuple[int, float, float, float, float, float, float, float]] = []

    all_f_list = all_f.tolist()
    all_w_list = all_w.tolist()
    n_groups = len(surv_rids)
    g_ends = list(group_starts[1:].tolist()) + [len(all_r)]

    for g_idx in range(n_groups):
        rg = int(surv_rids[g_idx])
        gs = int(group_starts[g_idx])
        ge = g_ends[g_idx]

        px, py, pz = float(P[rg, 0]), float(P[rg, 1]), float(P[rg, 2])
        dx, dy, dz = float(D[rg, 0]), float(D[rg, 1]), float(D[rg, 2])
        line = gp_Lin(gp_Pnt(px, py, pz), gp_Dir(dx, dy, dz))

        # Query src_face first over full [w_lo, w_hi]; if |t_in| <= 1e-7, skip other entry faces.
        sf = int(src_face[rg])
        t_in: float | None = None
        t_in_abs = float("inf")
        outs_from_entry: list[float] = []
        queried_full: set[int] = {sf}

        inter = _get_inter(sf)
        inter.Perform(line, w_lo, w_hi)
        for k in range(1, inter.NbPnt() + 1):
            w = inter.WParameter(k)
            tr = inter.Transition(k)
            if tr == IntCurveSurface_In and abs(w) <= entry_pad:
                aw = abs(w)
                if aw < t_in_abs:
                    t_in_abs = aw
                    t_in = w
            elif tr == IntCurveSurface_Out:
                outs_from_entry.append(w)

        if t_in is None or t_in_abs > 1e-7:
            for ef in entry_faces_by_g[g_idx]:
                if ef in queried_full:
                    continue
                queried_full.add(ef)
                inter = _get_inter(ef)
                inter.Perform(line, w_lo, w_hi)
                for k in range(1, inter.NbPnt() + 1):
                    w = inter.WParameter(k)
                    tr = inter.Transition(k)
                    if tr == IntCurveSurface_In and abs(w) <= entry_pad:
                        aw = abs(w)
                        if aw < t_in_abs:
                            t_in_abs = aw
                            t_in = w
                    elif tr == IntCurveSurface_Out:
                        outs_from_entry.append(w)

        if t_in is None:
            continue

        t_out: float | None = None
        for w in outs_from_entry:
            if w > t_in + 1e-5 and (t_out is None or w < t_out):
                t_out = w

        # Query exit candidate faces sorted by analytical w_est ascending with early stop.
        max_useful_w = t_in + threshold
        for idx_c in range(gs, ge):
            wo_est = all_w_list[idx_c]
            if t_out is not None and wo_est >= t_out - 1e-6:
                break
            if wo_est >= max_useful_w:
                break
            f_idx = all_f_list[idx_c]
            if f_idx in queried_full:
                continue
            queried_full.add(f_idx)
            inter = _get_inter(f_idx)
            hi_lim = min(w_hi, t_out if t_out is not None else w_hi)
            inter.Perform(line, t_in + 1e-5, hi_lim)
            for k in range(1, inter.NbPnt() + 1):
                w = inter.WParameter(k)
                if inter.Transition(k) == IntCurveSurface_Out and w > t_in + 1e-5:
                    if t_out is None or w < t_out:
                        t_out = w

        if t_out is None:
            continue
        t = t_out - t_in
        if t >= threshold:
            continue

        nz = float(N[rg, 2])
        if abs(nz) > 0.9:
            kind = "floor"
            limit_k = 4.0 * h - 1e-6
            prev = min_by_kind_raw[kind]
            if prev is None or t < prev:
                min_by_kind_raw[kind] = t
            if t < limit_k:
                violations.append((t, kind, (px, py, pz)))
        else:
            ax, ay = float(N[rg, 1]), float(-N[rg, 0])
            alen = math.hypot(ax, ay)
            if alen > 0.0:
                ax, ay = ax / alen, ay / alen
            mid_w = 0.5 * (t_in + t_out)
            pin_pending.append(
                (rg, t, px + dx * mid_w, py + dy * mid_w, pz + dz * mid_w, ax, ay, 0.0)
            )

    # Batched pin classification with exact untrimmed monotonicity short-circuit:
    # trimming can only widen (w_pos - w_neg), so any ray whose untrimmed span is
    # already >= pin_limit is guaranteed to be a wall without OCCT calls.
    if pin_pending:
        n_pp = len(pin_pending)
        pin_P = np.array([[x[2], x[3], x[4]] for x in pin_pending], dtype=np.float64)
        pin_D = np.array([[x[5], x[6], x[7]] for x in pin_pending], dtype=np.float64)
        p_ds = np.where(np.abs(pin_D) < 1e-15, np.where(pin_D >= 0.0, 1e-15, -1e-15), pin_D)
        p_invD = 1.0 / p_ds

        anal_wpos = np.full(n_pp, pin_limit, dtype=np.float64)
        anal_wneg = np.full(n_pp, -pin_limit, dtype=np.float64)
        pin_cands: list[list[int]] = [[] for _ in range(n_pp)]

        stack_p = [(0, np.arange(n_pp, dtype=np.int32))]
        while stack_p:
            nid, rids = stack_p.pop()
            cnt = f_ncount[nid]
            if cnt > 0:
                s = f_nstart[nid]
                e_idx = s + cnt
                Pr = pin_P[rids]
                iDr = p_invD[rids]
                t1 = (ff_min[None, s:e_idx, :] - Pr[:, None, :]) * iDr[:, None, :]
                t2 = (ff_max[None, s:e_idx, :] - Pr[:, None, :]) * iDr[:, None, :]
                tmin = np.minimum(t1, t2).max(axis=2)
                tmax = np.maximum(t1, t2).min(axis=2)
                hit = (tmax >= np.maximum(tmin, -pin_limit)) & (tmin <= pin_limit)
                if not np.any(hit):
                    continue
                ri_l, fj_l = np.nonzero(hit)
                f_orig = f_ord_orig[s + fj_l]
                r_glob = rids[ri_l]

                keep, wo_v, wi_v = _analytic_pair_eval(
                    Pr[ri_l], pin_D[r_glob], f_orig,
                    f_min, f_max, f_kind, f_p0, f_dir, f_param, f_sign,
                    out_range=(1e-5, pin_limit),
                    in_range=(-pin_limit, -1e-5),
                )
                if np.any(keep):
                    rg_k = r_glob[keep]
                    fo_k = f_orig[keep]
                    wo_k = wo_v[keep]
                    wi_k = wi_v[keep]
                    vo = wo_k <= pin_limit
                    vi = wi_k >= -pin_limit
                    if np.any(vo):
                        np.minimum.at(anal_wpos, rg_k[vo], wo_k[vo])
                    if np.any(vi):
                        np.maximum.at(anal_wneg, rg_k[vi], wi_k[vi])
                    for rg_i, fo_i in zip(rg_k.tolist(), fo_k.tolist()):
                        pin_cands[rg_i].append(fo_i)
                continue
            lid, rid = f_nleft[nid], f_nright[nid]
            Pr = pin_P[rids]
            iDr = p_invD[rids]
            hl = _ray_box_hits(Pr, iDr, -pin_limit, pin_limit, f_nmin[lid], f_nmax[lid])
            if np.any(hl):
                stack_p.append((lid, rids[hl]))
            hr = _ray_box_hits(Pr, iDr, -pin_limit, pin_limit, f_nmin[rid], f_nmax[rid])
            if np.any(hr):
                stack_p.append((rid, rids[hr]))

        for idx_p, (rg, t, mx, my, mz, ax, ay, az) in enumerate(pin_pending):
            if (anal_wpos[idx_p] - anal_wneg[idx_p]) >= pin_limit - 1e-9:
                kind = "wall"
                limit_k = 2.0 * e - 1e-6
            else:
                w_pos, w_neg = pin_limit, -pin_limit
                pin_line = gp_Lin(gp_Pnt(mx, my, mz), gp_Dir(ax, ay, az))
                for f_idx in set(pin_cands[idx_p]):
                    inter = _get_inter(f_idx)
                    inter.Perform(pin_line, -pin_limit, pin_limit)
                    for k in range(1, inter.NbPnt() + 1):
                        w, tr = inter.WParameter(k), inter.Transition(k)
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

            prev = min_by_kind_raw[kind]
            if prev is None or t < prev:
                min_by_kind_raw[kind] = t
            if t < limit_k:
                violations.append((t, kind, (float(P[rg, 0]), float(P[rg, 1]), float(P[rg, 2]))))

    min_by_kind: dict[str, float | None] = {
        k: (round(v, 4) if v is not None else None) for k, v in min_by_kind_raw.items()
    }
    violations.sort(key=lambda item: (item[0], item[1], item[2]))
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
    from vibe_cading.tools.step_primitives import as_solid

    _require_positive("e", e)
    _require_positive("h", h)
    _require_positive("tol", tol)
    if spacing is not None:
        _require_positive("spacing", spacing)
    if max_reported < 0:
        raise ValueError(f"max_reported must be >= 0, got {max_reported!r}")

    solid = as_solid(shape_or_wp, label="shape")
    return _check_wall_thickness_impl(
        solid,
        e=e,
        h=h,
        spacing=spacing,
        tol=tol,
        max_reported=max_reported,
        ctx=None,
    )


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

def _check_layer_grid_impl(
    solid: Any,
    *,
    h: float,
    h0: float | None,
    bed_z: float,
    ctx: dict[str, Any] | None,
) -> dict[str, Any]:
    if ctx is None:
        _assert_print_frame(solid, bed_z)

    base_z = bed_z + (h0 if h0 is not None else 0.0)
    z_heights: list[float] = []
    faces, face_types = _ctx_get_face_info(solid.to_ocp(), ctx)
    for f_idx, (f, (gt, adaptor)) in enumerate(zip(faces, face_types)):
        if gt == "PLANE":
            nz = _plane_normal_from_adaptor(f, adaptor)[2]
            if abs(nz) > 0.999:
                z = float(_ctx_get_face_bbox(f_idx, f, ctx)[2])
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
    return _check_layer_grid_impl(solid, h=h, h0=h0, bed_z=bed_z, ctx=None)


# --------------------------------------------------------------------------
# C5 — Floating islands
# --------------------------------------------------------------------------

def _occ_common_no_clean(shape_a: Any, shape_b: Any) -> Any:
    """Fast OCCT boolean common skipping ``ShapeUpgrade_UnifySameDomain``."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.TopTools import TopTools_ListOfShape
    from vibe_cading.geometry import GeometryError, Solid

    args = TopTools_ListOfShape()
    args.Append(shape_a)
    tools = TopTools_ListOfShape()
    tools.Append(shape_b)
    op = BRepAlgoAPI_Common()
    op.SetArguments(args)
    op.SetTools(tools)
    op.SetRunParallel(True)
    op.Build()
    if not op.IsDone():
        raise GeometryError("OCCT intersect boolean operation failed")
    res = op.Shape()
    if res is None or res.IsNull():
        raise GeometryError("OCCT intersect boolean operation returned null shape")
    s = Solid(res)
    return Solid.empty() if s.is_empty else s


def _face_can_point_down(occ_face: Any, gt: str, adaptor: Any) -> bool:
    """Conservative test: ``True`` if *occ_face* can have any point with outward ``n.z < -1e-9``."""
    if gt == "PLANE":
        return _plane_normal_from_adaptor(occ_face, adaptor)[2] < -1e-9
    if gt == "CYLINDER":
        if abs(adaptor.Cylinder().Axis().Direction().Z()) > 1.0 - 1e-9:
            return False
        return True
    if gt == "EXTRUSION":
        if abs(adaptor.Direction().Z()) > 1.0 - 1e-9:
            return False
        return True
    if gt == "CONE":
        if abs(adaptor.Cone().Axis().Direction().Z()) > 1.0 - 1e-9:
            cone = adaptor.Cone()
            r0 = cone.RefRadius()
            s_ang = math.sin(cone.SemiAngle())
            rv0 = r0 + adaptor.FirstVParameter() * s_ang
            rv1 = r0 + adaptor.LastVParameter() * s_ang
            if rv0 * rv1 < -1e-12:
                return True
            n = _face_normal(occ_face)
            if n == (0.0, 0.0, 0.0):
                return True
            return n[2] < -1e-9
        return True
    return True


def _slice_mesh_at_z(
    verts: Any, tris: Any, tri_zmin: Any, tri_zmax: Any, z: float
) -> tuple[list[Any] | None, list[float] | None]:
    """Slice closed mesh at plane *z* into closed oriented 2D loops ``(loops, signed_areas)``.

    Each returned loop has shape ``(K + 1, 2)`` with ``loop[-1] == loop[0]`` so
    downstream point-in-polygon and scanline helpers use zero-copy edge views.
    Returns ``(None, None)`` on any open/non-manifold chain so the caller falls
    back cleanly to exact B-Rep verification for that layer.
    """
    import numpy as np

    cand = (tri_zmin <= z + 1e-7) & (tri_zmax >= z - 1e-7)
    if not np.any(cand):
        return [], []
    ct = tris[cand]
    p = verts[ct]
    pz = p[:, :, 2] - z
    # Consistent simulation-of-simplicity perturbation across shared edge vertices.
    pz = np.where(np.abs(pz) < 1e-7, 1e-7, pz)
    above = pz > 0.0
    n_above = above.sum(axis=1)
    cross = (n_above == 1) | (n_above == 2)
    if not np.any(cross):
        return [], []

    p = p[cross]
    pz = pz[cross]
    above = above[cross]
    n3 = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])

    e01 = above[:, 0] != above[:, 1]
    e12 = above[:, 1] != above[:, 2]
    e20 = above[:, 2] != above[:, 0]
    k_cnt = len(p)
    i1 = np.empty(k_cnt, dtype=np.int32)
    j1 = np.empty(k_cnt, dtype=np.int32)
    i2 = np.empty(k_cnt, dtype=np.int32)
    j2 = np.empty(k_cnt, dtype=np.int32)

    m1 = e01 & e12
    i1[m1], j1[m1], i2[m1], j2[m1] = 0, 1, 1, 2
    m2 = e12 & e20
    i1[m2], j1[m2], i2[m2], j2[m2] = 1, 2, 2, 0
    m3 = e20 & e01
    i1[m3], j1[m3], i2[m3], j2[m3] = 2, 0, 0, 1

    idx = np.arange(k_cnt)
    za1, zb1 = pz[idx, i1], pz[idx, j1]
    t1 = za1 / (za1 - zb1)
    q1 = p[idx, i1, :2] + t1[:, None] * (p[idx, j1, :2] - p[idx, i1, :2])

    za2, zb2 = pz[idx, i2], pz[idx, j2]
    t2 = za2 / (za2 - zb2)
    q2 = p[idx, i2, :2] + t2[:, None] * (p[idx, j2, :2] - p[idx, i2, :2])

    # Orient segment a -> b CCW around solid interior: (b - a) · (-n_y, n_x) > 0.
    dq = q2 - q1
    dot_ccw = dq[:, 0] * (-n3[:, 1]) + dq[:, 1] * n3[:, 0]
    flip = dot_ccw < 0.0
    seg_a = np.where(flip[:, None], q2, q1)
    seg_b = np.where(flip[:, None], q1, q2)

    seglen2 = np.sum((seg_b - seg_a) ** 2, axis=1)
    keep = seglen2 > 1e-16
    seg_a = seg_a[keep]
    seg_b = seg_b[keep]
    n_seg = len(seg_a)
    if n_seg == 0:
        return [], []

    # Shift to non-negative coordinates so 1e-5 mm quantized (kx, ky) pack cleanly
    # into single 64-bit integer keys for spans up to ~21 meters.
    origin = np.minimum(seg_a.min(axis=0), seg_b.min(axis=0))
    scale = 1e5
    ka = np.rint((seg_a - origin) * scale).astype(np.int64)
    kb = np.rint((seg_b - origin) * scale).astype(np.int64)

    use_int_keys = int(max(ka.max(), kb.max())) < (1 << 31)
    if use_int_keys:
        ka_keys: list[Any] = ((ka[:, 0] << 32) | ka[:, 1]).tolist()
        kb_keys: list[Any] = ((kb[:, 0] << 32) | kb[:, 1]).tolist()
    else:
        ka_keys = list(zip(ka[:, 0].tolist(), ka[:, 1].tolist()))
        kb_keys = list(zip(kb[:, 0].tolist(), kb[:, 1].tolist()))

    sa_list = seg_a.tolist()
    visited = [False] * n_seg
    loops: list[Any] = []
    areas: list[float] = []

    unique_next = dict(zip(ka_keys, range(n_seg)))
    if len(unique_next) == n_seg:
        # Fast manifold path: every quantized start vertex is unique.
        get_next = unique_next.get
        for start in range(n_seg):
            if visited[start]:
                continue
            pts_loop: list[Any] = []
            cur = start
            sk = ka_keys[start]
            if use_int_keys:
                sx, sy = sk >> 32, sk & 0xFFFFFFFF
            else:
                sx, sy = sk
            closed = False
            while not visited[cur]:
                visited[cur] = True
                pts_loop.append(sa_list[cur])
                ek = kb_keys[cur]
                if ek == sk and len(pts_loop) >= 3:
                    closed = True
                    break
                nxt = get_next(ek, -1)
                if nxt == -1 or visited[nxt]:
                    if use_int_keys:
                        ex, ey = ek >> 32, ek & 0xFFFFFFFF
                    else:
                        ex, ey = ek
                    if abs(ex - sx) <= 1 and abs(ey - sy) <= 1 and len(pts_loop) >= 3:
                        closed = True
                        break
                    nxt = -1
                    for dx_k in (-1, 0, 1):
                        nx_k = ex + dx_k
                        for dy_k in (-1, 0, 1):
                            if dx_k == 0 and dy_k == 0:
                                continue
                            ny_k = ey + dy_k
                            if use_int_keys:
                                if nx_k < 0 or ny_k < 0:
                                    continue
                                cand_k: Any = (nx_k << 32) | ny_k
                            else:
                                cand_k = (nx_k, ny_k)
                            c_idx = get_next(cand_k, -1)
                            if c_idx != -1 and not visited[c_idx]:
                                nxt = c_idx
                                break
                        if nxt != -1:
                            break
                if nxt == -1:
                    break
                cur = nxt

            if not closed or len(pts_loop) < 3:
                return None, None
            pts_loop.append(pts_loop[0])
            arr = np.asarray(pts_loop, dtype=np.float64)
            x0, y0 = arr[:-1, 0], arr[:-1, 1]
            x1, y1 = arr[1:, 0], arr[1:, 1]
            area = 0.5 * float(np.dot(x0, y1) - np.dot(y0, x1))
            if abs(area) <= 1e-12:
                return None, None
            loops.append(arr)
            areas.append(area)
        return loops, areas

    # General multi-branch fallback when two segments share a quantized start key.
    next_map: dict[Any, list[int]] = {}
    for s_idx, key in enumerate(ka_keys):
        lst = next_map.get(key)
        if lst is None:
            next_map[key] = [s_idx]
        else:
            lst.append(s_idx)

    for start in range(n_seg):
        if visited[start]:
            continue
        pts_loop = []
        cur = start
        sk = ka_keys[start]
        if use_int_keys:
            sx, sy = sk >> 32, sk & 0xFFFFFFFF
        else:
            sx, sy = sk
        closed = False
        while not visited[cur]:
            visited[cur] = True
            pts_loop.append(sa_list[cur])
            ek = kb_keys[cur]
            if use_int_keys:
                ex, ey = ek >> 32, ek & 0xFFFFFFFF
            else:
                ex, ey = ek
            if abs(ex - sx) <= 1 and abs(ey - sy) <= 1 and len(pts_loop) >= 3:
                closed = True
                break
            cands = next_map.get(ek)
            nxt = -1
            if cands:
                for c_idx in cands:
                    if not visited[c_idx]:
                        nxt = c_idx
                        break
            if nxt == -1:
                for dx_k in (-1, 0, 1):
                    nx_k = ex + dx_k
                    for dy_k in (-1, 0, 1):
                        if dx_k == 0 and dy_k == 0:
                            continue
                        ny_k = ey + dy_k
                        if use_int_keys:
                            if nx_k < 0 or ny_k < 0:
                                continue
                            cand_k = (nx_k << 32) | ny_k
                        else:
                            cand_k = (nx_k, ny_k)
                        cands2 = next_map.get(cand_k)
                        if cands2:
                            for c_idx in cands2:
                                if not visited[c_idx]:
                                    nxt = c_idx
                                    break
                        if nxt != -1:
                            break
                    if nxt != -1:
                        break
            if nxt == -1:
                break
            cur = nxt

        if not closed or len(pts_loop) < 3:
            return None, None
        pts_loop.append(pts_loop[0])
        arr = np.asarray(pts_loop, dtype=np.float64)
        x0, y0 = arr[:-1, 0], arr[:-1, 1]
        x1, y1 = arr[1:, 0], arr[1:, 1]
        area = 0.5 * float(np.dot(x0, y1) - np.dot(y0, x1))
        if abs(area) <= 1e-12:
            return None, None
        loops.append(arr)
        areas.append(area)

    return loops, areas


def _face_has_single_interior_z_min(gt: str, adaptor: Any) -> bool:
    """True iff *adaptor*'s smooth surface interior cannot have multiple local Z-minima.

    - ``PLANE``: linear in Z (no strict interior local extrema).
    - ``CYLINDER``, ``CONE``, ``SPHERE``: unimodal smooth quadrics (at most one
      smooth local Z-minimum, equal to the face's exact global Z-minimum).
    - Z-axis ``TORUS``: ``z(v) = z_c + r sin(v)`` is unimodal in Z.
    - Non-rational ``BSPLINE``: by the convex-hull variation-diminishing property
      of B-spline derivatives, if all pole Z values are constant or strictly
      monotone along either ``u`` or ``v``, ``grad(z) != 0`` everywhere in the
      interior so no strict interior local Z-minimum exists.
    - All other surfaces (rational/non-monotone BSpline, Bezier, Revolution,
      non-vertical Extrusion, non-Z Torus, Offset, Other) return ``False`` so
      layers touching them fall back to exact B-Rep verification.
    """
    if gt in ("PLANE", "CYLINDER", "CONE", "SPHERE"):
        return True
    if gt == "TORUS":
        return abs(adaptor.Torus().Axis().Direction().Z()) > 1.0 - 1e-9
    if gt == "BSPLINE":
        bs = adaptor.BSpline()
        if bs.IsURational() or bs.IsVRational():
            return False
        nu, nv = bs.NbUPoles(), bs.NbVPoles()
        zs = [[bs.Pole(i, j).Z() for j in range(1, nv + 1)] for i in range(1, nu + 1)]
        z_lo = min(min(row) for row in zs)
        z_hi = max(max(row) for row in zs)
        if z_hi - z_lo <= 1e-9:
            return True
        if nu > 1 and not bs.IsUPeriodic():
            du = [zs[i + 1][j] - zs[i][j] for i in range(nu - 1) for j in range(nv)]
            if all(d > 1e-12 for d in du) or all(d < -1e-12 for d in du):
                return True
        if nv > 1 and not bs.IsVPeriodic():
            dv = [zs[i][j + 1] - zs[i][j] for i in range(nu) for j in range(nv - 1)]
            if all(d > 1e-12 for d in dv) or all(d < -1e-12 for d in dv):
                return True
        return False
    return False


def _collect_downward_face_boundary_z(
    occ_face: Any,
    face_is_curved: bool,
    zmin: float,
    zmax: float,
    face_z_extrema: list[float],
    down_boundary_z: list[float],
    curved_down_z_mins: list[float],
    force_brep_intervals: list[tuple[float, float]],
) -> None:
    """Record exact boundary Z-extrema of a downward-capable face, or force B-Rep on non-monotone edges."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.GeomAbs import (
        GeomAbs_BSplineCurve,
        GeomAbs_Circle,
        GeomAbs_Ellipse,
        GeomAbs_Hyperbola,
        GeomAbs_Line,
        GeomAbs_Parabola,
    )
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    def _record_z(zv: float, *, curved_min: bool = False) -> None:
        if zmin + 1e-6 < zv < zmax - 1e-6:
            face_z_extrema.append(zv)
            down_boundary_z.append(zv)
            if curved_min:
                curved_down_z_mins.append(zv)

    exp = TopExp_Explorer(occ_face, TopAbs_EDGE)
    while exp.More():
        edge = TopoDS.Edge_s(exp.Current())
        exp.Next()
        if BRep_Tool.Degenerated_s(edge):
            continue
        cad = BRepAdaptor_Curve(edge)
        t0, t1 = cad.FirstParameter(), cad.LastParameter()
        _record_z(float(cad.Value(t0).Z()), curved_min=face_is_curved)
        _record_z(float(cad.Value(t1).Z()), curved_min=face_is_curved)

        ctype = cad.GetType()
        if ctype == GeomAbs_Line:
            continue
        if ctype in (GeomAbs_Circle, GeomAbs_Ellipse, GeomAbs_Hyperbola, GeomAbs_Parabola):
            # Every conic arc (circle, ellipse, hyperbola branch, parabola) has
            # at most one interior Z-minimum and one interior Z-maximum.
            _, _, ez0, _, _, ez1 = _occ_bbox(edge)
            _record_z(ez0, curved_min=True)
            _record_z(ez1)
            continue
        if ctype == GeomAbs_BSplineCurve:
            bc = cad.BSpline()
            if not bc.IsRational() and not bc.IsPeriodic():
                np_c = bc.NbPoles()
                pzs = [bc.Pole(k).Z() for k in range(1, np_c + 1)]
                diffs = [pzs[k + 1] - pzs[k] for k in range(np_c - 1)]
                if all(d >= -1e-12 for d in diffs) or all(d <= 1e-12 for d in diffs):
                    _, _, ez0, _, _, _ = _occ_bbox(edge)
                    _record_z(ez0, curved_min=True)
                    continue
                # By Schoenberg's variation-diminishing property, <= 1 sign change
                # in pole Z-differences means z(t) is unimodal (at most 1 interior
                # Z-extremum, captured exactly by _occ_bbox(edge)).
                nz_signs = [1 if d > 1e-12 else (-1 if d < -1e-12 else 0) for d in diffs]
                nz_signs = [s for s in nz_signs if s != 0]
                sign_changes = sum(1 for a, b in zip(nz_signs, nz_signs[1:]) if a != b)
                if sign_changes <= 1:
                    _, _, ez0, _, _, ez1 = _occ_bbox(edge)
                    _record_z(ez0, curved_min=True)
                    _record_z(ez1)
                    continue
        # Non-monotone or rational curved trim edge can have multiple Z-minima.
        _, _, ez0, _, _, ez1 = _occ_bbox(edge)
        if ez1 > zmin + 1e-6:
            force_brep_intervals.append((ez0, ez1))


def _point_in_single_loop(px: float, py: float, poly: Any) -> bool:
    """True iff ``(px, py)`` is inside a single closed loop *poly* (shape ``(K+1, 2)``)."""
    import numpy as np

    x0 = poly[:-1, 0]
    y0 = poly[:-1, 1]
    x1 = poly[1:, 0]
    y1 = poly[1:, 1]
    cond = (y0 > py) != (y1 > py)
    if not np.any(cond):
        return False
    x_int = x0[cond] + (py - y0[cond]) * (x1[cond] - x0[cond]) / (y1[cond] - y0[cond])
    return (int(np.sum(px < x_int)) & 1) == 1


def _point_min_dist2_to_loop(px: float, py: float, poly: Any) -> float:
    """Squared Euclidean distance from ``(px, py)`` to the closest edge of closed *poly*."""
    import numpy as np

    x0 = poly[:-1, 0]
    y0 = poly[:-1, 1]
    x1 = poly[1:, 0]
    y1 = poly[1:, 1]
    dx = x1 - x0
    dy = y1 - y0
    l2 = dx * dx + dy * dy
    t = np.where(
        l2 > 0.0,
        ((px - x0) * dx + (py - y0) * dy) / np.where(l2 > 0.0, l2, 1.0),
        0.0,
    )
    t = np.clip(t, 0.0, 1.0)
    cx = x0 + t * dx - px
    cy = y0 + t * dy - py
    return float(np.min(cx * cx + cy * cy))


def _direct_holes_for_outer_loops(
    loops: list[Any], areas: list[float]
) -> dict[int, list[Any]]:
    """Map each CCW outer loop index (``area > 0``) to its direct CW child holes.

    A CW hole ``h`` (``area < 0``) belongs directly to the smallest-area CCW
    outer loop containing ``h``'s boundary. Pairing each outer loop exclusively
    with its direct CW holes isolates its connected 2D solid region so inner
    islands nested inside a hole (or adjacent solids inside a U-bay) can never
    certify the surrounding region.
    """
    bounds = [
        (
            float(lp[:-1, 0].min()),
            float(lp[:-1, 1].min()),
            float(lp[:-1, 0].max()),
            float(lp[:-1, 1].max()),
        )
        for lp in loops
    ]
    outer_idxs = [i for i, a in enumerate(areas) if a > 0.0]
    direct_holes: dict[int, list[Any]] = {i: [] for i in outer_idxs}
    # Sort candidate outer loops by ascending area so the first containing outer
    # loop is guaranteed to be the innermost (direct) parent.
    outer_by_area = sorted(outer_idxs, key=lambda idx: areas[idx])

    for h_idx, h_area in enumerate(areas):
        if h_area >= 0.0:
            continue
        abs_ha = -h_area
        hlp = loops[h_idx]
        # Pick a probe point on the hole boundary (midpoint of first edge avoids
        # single-vertex tangencies).
        hx = 0.5 * float(hlp[0, 0] + hlp[1, 0])
        hy = 0.5 * float(hlp[0, 1] + hlp[1, 1])
        for o_idx in outer_by_area:
            if areas[o_idx] <= abs_ha:
                continue
            bx0, by0, bx1, by1 = bounds[o_idx]
            if not (bx0 <= hx <= bx1 and by0 <= hy <= by1):
                continue
            if _point_in_single_loop(hx, hy, loops[o_idx]):
                direct_holes[o_idx].append(hlp)
                break
    return direct_holes


def _point_in_slice_with_margin(
    px: float, py: float, loops: list[Any], margin: float
) -> bool:
    """True iff ``(px, py)`` is inside closed *loops* (even-odd) with clearance > *margin*."""
    inside = False
    m2 = margin * margin
    for poly in loops:
        if _point_min_dist2_to_loop(px, py, poly) <= m2:
            return False
        if _point_in_single_loop(px, py, poly):
            inside = not inside
    return inside


def _find_certified_slice_witness(
    outer_loop: Any,
    direct_holes: list[Any],
    loops_prev: list[Any],
    zm: float,
    h: float,
    margin_2d: float,
    classifier: Any,
    cert_tol: float,
    uncert_pt_out: list[tuple[float, float, float]] | None = None,
) -> bool:
    """Certify that the connected 2D region bounded by *outer_loop* and *direct_holes*
    at *zm* has 3D B-Rep interior support at ``zm - h``.

    Candidate witness points are generated strictly from ``[outer_loop] + direct_holes``
    and explicitly checked to lie inside *outer_loop* and outside every loop in
    *direct_holes* (with clearance > *margin_2d*), preventing material from nested
    inner islands or adjacent regions from certifying *outer_loop*. Each 2D witness
    is then verified in 3D via ``BRepClass3d_SolidClassifier.Perform(..., cert_tol)``
    at both ``(wx, wy, zm)`` and ``(wx, wy, zm - h)``.

    When *uncert_pt_out* is provided and certification fails, records up to one
    3D point ``(wx, wy, zm)`` strictly inside the region and inside *classifier*
    so B-Rep fallback can detect if OCCT silently dropped this region from the slab.
    """
    import numpy as np
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_IN

    region_loops = [outer_loop] + direct_holes
    m2 = margin_2d * margin_2d

    def _in_own_region(wx: float, wy: float) -> bool:
        if _point_min_dist2_to_loop(wx, wy, outer_loop) <= m2:
            return False
        if not _point_in_single_loop(wx, wy, outer_loop):
            return False
        for hlp in direct_holes:
            if _point_min_dist2_to_loop(wx, wy, hlp) <= m2:
                return False
            if _point_in_single_loop(wx, wy, hlp):
                return False
        return True

    def _scan_axis(axis: int, fracs: tuple[float, ...]) -> bool:
        other = 1 - axis
        vals = outer_loop[:-1, axis]
        vmin, vmax = float(vals.min()), float(vals.max())
        if vmax - vmin < 1e-6:
            return False
        for frac in fracs:
            coord = vmin + (vmax - vmin) * frac
            all_ov = []
            for lp in region_loops:
                lo0 = lp[:-1, other]
                la0 = lp[:-1, axis]
                lo1 = lp[1:, other]
                la1 = lp[1:, axis]
                lc = (la0 > coord) != (la1 > coord)
                if np.any(lc):
                    all_ov.append(
                        lo0[lc] + (coord - la0[lc]) * (lo1[lc] - lo0[lc]) / (la1[lc] - la0[lc])
                    )
            if not all_ov:
                continue
            xs = np.sort(np.concatenate(all_ov))
            if len(xs) < 2 or len(xs) % 2 != 0:
                continue
            for k in range(0, len(xs) - 1, 2):
                if (xs[k + 1] - xs[k]) <= 2.0 * margin_2d:
                    continue
                mid = 0.5 * float(xs[k] + xs[k + 1])
                wx, wy = (mid, coord) if axis == 1 else (coord, mid)
                if not _in_own_region(wx, wy):
                    continue
                if not _point_in_slice_with_margin(wx, wy, loops_prev, margin_2d):
                    if uncert_pt_out is not None and not uncert_pt_out:
                        classifier.Perform(gp_Pnt(wx, wy, zm), cert_tol)
                        if classifier.State() == TopAbs_IN:
                            uncert_pt_out.append((wx, wy, zm))
                    continue
                classifier.Perform(gp_Pnt(wx, wy, zm), cert_tol)
                if classifier.State() != TopAbs_IN:
                    continue
                classifier.Perform(gp_Pnt(wx, wy, zm - h), cert_tol)
                if classifier.State() == TopAbs_IN:
                    return True
                if uncert_pt_out is not None and not uncert_pt_out:
                    uncert_pt_out.append((wx, wy, zm))
        return False

    if _scan_axis(1, (0.5, 0.25, 0.75, 0.125, 0.875)):
        return True
    if _scan_axis(0, (0.5, 0.25, 0.75, 0.125, 0.875)):
        return True
    if _scan_axis(1, (0.08, 0.18, 0.35, 0.42, 0.58, 0.65, 0.82, 0.92)):
        return True
    if _scan_axis(0, (0.08, 0.18, 0.35, 0.42, 0.58, 0.65, 0.82, 0.92)):
        return True
    return False


def _check_floating_islands_impl(
    solid: Any,
    *,
    h: float,
    bed_z: float,
    ctx: dict[str, Any] | None,
) -> dict[str, Any]:
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from vibe_cading.geometry import Solid

    if ctx is None:
        _assert_print_frame(solid, bed_z)

    occ = solid.to_ocp()
    xmin, ymin, zmin, xmax, ymax, zmax = _ctx_get_bbox(solid, ctx)
    cx, cy = (xmin + xmax) / 2.0, (ymin + ymax) / 2.0
    xlen, ylen = xmax - xmin, ymax - ymin
    n_layers = int(math.ceil((zmax - zmin) / h))

    # 1. Exact downward-normal pruning using exact AddOptimal_s face bounds:
    # a vertical segment from (x, y, z) down to (x, y, z - h) in (z_{i-1}, z_{i+1})
    # can only exit S across a boundary point with n.z < 0. Any layer with zero
    # downward-capable faces overlapping (z_{i-1}, z_{i+1}) satisfies (curr - h) ⊆ below.
    # Layers touched by a downward-capable surface or trim edge that could have
    # multiple local Z-minima are sent directly to exact B-Rep verification.
    faces, face_types = _ctx_get_face_info(occ, ctx)
    down_intervals: list[tuple[float, float]] = []
    down_boundary_z: list[float] = []
    curved_down_entries: list[tuple[int, float, float, float]] = []
    force_brep_intervals: list[tuple[float, float]] = []
    face_z_extrema: list[float] = []
    for f_idx, (f, (gt, adaptor)) in enumerate(zip(faces, face_types)):
        can_down = _face_can_point_down(f, gt, adaptor)
        _, _, fz0, _, _, fz1 = _ctx_get_face_bbox(f_idx, f, ctx)
        if fz0 > zmin + 1e-6:
            face_z_extrema.append(fz0)
        if fz1 < zmax - 1e-6:
            face_z_extrema.append(fz1)
        if can_down and fz1 > zmin + 1e-6:
            down_intervals.append((fz0, fz1))
            face_is_curved = gt != "PLANE"
            non_horizontal = (fz1 - fz0) > 1e-6
            if face_is_curved and non_horizontal and fz0 > zmin + 1e-6:
                curved_down_entries.append((f_idx, fz0, fz0, fz1))
            if not _face_has_single_interior_z_min(gt, adaptor):
                force_brep_intervals.append((fz0, fz1))
            else:
                edge_curved_z: list[float] = []
                _collect_downward_face_boundary_z(
                    f,
                    face_is_curved,
                    zmin,
                    zmax,
                    face_z_extrema,
                    down_boundary_z,
                    edge_curved_z,
                    force_brep_intervals,
                )
                if non_horizontal:
                    for czm in edge_curved_z:
                        if czm < fz1 - 1e-6:
                            curved_down_entries.append((f_idx, czm, fz0, fz1))

    # Layer 0 can contain a hovering component if any solid, downward face, or
    # downward-face boundary extremum lies strictly inside (zmin, zmin + h), OR
    # if a multi-minimum downward face/edge overlaps (zmin, zmin + h).
    need_layer0 = False
    for sol in solid.solids():
        sz0 = exact_bbox(sol)[2]
        if zmin + 1e-6 < sz0 < zmin + h + 1e-6:
            need_layer0 = True
            break
    if not need_layer0:
        for fz0, _fz1 in down_intervals:
            if zmin + 1e-6 < fz0 < zmin + h + 1e-6:
                need_layer0 = True
                break
    if not need_layer0:
        for zv in down_boundary_z:
            if zmin + 1e-6 < zv < zmin + h - 1e-6:
                need_layer0 = True
                break
    if not need_layer0:
        for ez0, ez1 in force_brep_intervals:
            if ez0 < zmin + h + 1e-6 and ez1 > zmin + 1e-6:
                need_layer0 = True
                break

    suspect_layers: list[int] = []
    forced_brep_layers: set[int] = set()
    for i in range(1, n_layers):
        zlo = zmin + (i - 1) * h - 1e-6
        zhi = zmin + (i + 1) * h + 1e-6
        layer_lo = zmin + i * h - 1e-6
        layer_hi = zmin + (i + 1) * h + 1e-6
        is_suspect = False
        for fz0, fz1 in down_intervals:
            if fz0 < zhi and fz1 > zlo:
                is_suspect = True
                break
        if is_suspect:
            suspect_layers.append(i)
            for ez0, ez1 in force_brep_intervals:
                if ez0 < layer_hi and ez1 > layer_lo:
                    forced_brep_layers.add(i)
                    break

    if not need_layer0 and not suspect_layers:
        return {
            "ok": True,
            "layer_height_mm": h,
            "islands_z": [],
        }

    # 2. Fast watertight 2D mesh-slice witness discovery + 3D B-Rep SolidClassifier
    # interior verification on suspect layers not touching multi-minimum faces/edges
    # or thin curved sub-layer slivers (where mesh chord error can lift the
    # triangulated bottom above the midpoint slice). Remaining eligible layers are
    # partitioned at exact Z-extrema plus chord-sag clearance cuts; any uncertified
    # layer falls back to exact B-Rep slab intersection.
    brep_layers: list[int] = []
    uncert_interior_pts: dict[int, tuple[float, float, float]] = {}
    cert_tol = min(0.002, 0.2 * h)
    can_certify = ((4.0 / 3.0) * math.pi * (cert_tol ** 3)) >= 2e-9

    slice_candidates = [i for i in suspect_layers if i not in forced_brep_layers]
    if not slice_candidates or not can_certify:
        brep_layers = list(suspect_layers)
    else:
        tol_mesh = min(0.02, h / 4.0)
        _, _, verts, tris, tri_face, face_defl = _extract_face_mesh(occ, tol_mesh, ctx)
        if len(tris) == 0:
            brep_layers = list(suspect_layers)
        else:
            tz = verts[tris, 2]
            tri_zmin = tz.min(axis=1)
            tri_zmax = tz.max(axis=1)
            max_defl = float(face_defl.max()) if len(face_defl) > 0 else tol_mesh

            # Account for mesh chord sag on curved downward Z-minima: if a curved
            # feature starts near a layer top (within its conservative sag bound),
            # force exact B-Rep on that layer; otherwise insert a cut at
            # czm + sag_bound so the layer is guaranteed to be sliced above the mesh.
            if curved_down_entries:
                face_mesh_zmin_cache: dict[int, float] = {}
                for f_idx, czm, fz0, fz1 in curved_down_entries:
                    d_f = float(face_defl[f_idx]) if 0 <= f_idx < len(face_defl) else 0.0
                    d_eff = d_f if d_f > 0.0 else max_defl
                    mz0 = face_mesh_zmin_cache.get(f_idx)
                    if mz0 is None:
                        m_f = tri_face == f_idx
                        mz0 = float(tri_zmin[m_f].min()) if m_f.any() else fz1
                        face_mesh_zmin_cache[f_idx] = mz0
                    measured_sag = max(0.0, mz0 - fz0) if abs(czm - fz0) <= 1e-5 else 0.0
                    sag_bound = max(2.0 * d_eff, 2.0 * measured_sag) + 2.0 * cert_tol
                    raw_idx = int(math.floor((czm - zmin) / h))
                    for layer_idx in (raw_idx, raw_idx + 1):
                        if 1 <= layer_idx < n_layers:
                            zi = zmin + layer_idx * h
                            zi1 = min(zmin + (layer_idx + 1) * h, zmax)
                            if zi - 1e-6 <= czm < zi1 - 1e-9:
                                if min(fz1, zi1) - czm <= sag_bound + cert_tol:
                                    forced_brep_layers.add(layer_idx)
                                else:
                                    face_z_extrema.append(czm + sag_bound)

            extrema_sorted = sorted(set(round(v, 7) for v in face_z_extrema))
            classifier = _ctx_get_classifier(occ, ctx)
            margin_2d = max(max(tol_mesh, max_defl) + cert_tol + 0.002, 0.025)
            slice_cache: dict[float, tuple[list[Any] | None, list[float] | None]] = {}

            def _get_slice(z_val: float) -> tuple[list[Any] | None, list[float] | None]:
                key = round(z_val, 8)
                cached = slice_cache.get(key)
                if cached is None:
                    cached = _slice_mesh_at_z(verts, tris, tri_zmin, tri_zmax, z_val)
                    slice_cache[key] = cached
                return cached

            def _check_subinterval(
                za: float,
                zb: float,
                layer_lo: float,
                layer_hi: float,
                uncert_pt_out: list[tuple[float, float, float]],
            ) -> tuple[bool, bool]:
                span = zb - za
                for frac in (0.5, 0.5037, 0.4963):
                    zm = za + span * frac
                    if zm - layer_lo < cert_tol or layer_hi - zm < cert_tol:
                        continue
                    lc, ac = _get_slice(zm)
                    if lc is None:
                        continue
                    if not lc:
                        return True, False
                    lp, _ = _get_slice(zm - h)
                    if lp is None:
                        continue
                    if not lp:
                        return False, True
                    direct_holes = _direct_holes_for_outer_loops(lc, ac)
                    for o_idx, holes_for_o in direct_holes.items():
                        if not _find_certified_slice_witness(
                            lc[o_idx],
                            holes_for_o,
                            lp,
                            zm,
                            h,
                            margin_2d,
                            classifier,
                            cert_tol,
                            uncert_pt_out,
                        ):
                            return False, True
                    return True, True
                return False, True

            for i in suspect_layers:
                if i in forced_brep_layers:
                    brep_layers.append(i)
                    continue
                zi = zmin + i * h
                zi1 = min(zmin + (i + 1) * h, zmax)
                if zi1 - zi <= 1e-9:
                    continue
                cuts = [zi]
                for zv in extrema_sorted:
                    if zi + 1e-6 < zv < zi1 - 1e-6 and zv - cuts[-1] > 1e-6:
                        cuts.append(zv)
                if zi1 - cuts[-1] > 1e-6:
                    cuts.append(zi1)
                if len(cuts) < 2:
                    brep_layers.append(i)
                    continue

                all_ok = True
                any_nonempty = False
                pt_buf: list[tuple[float, float, float]] = []
                for k in range(len(cuts) - 1):
                    za, zb = cuts[k], cuts[k + 1]
                    if zb - za < 1e-5:
                        all_ok = False
                        break
                    ok_sub, nonemp = _check_subinterval(za, zb, zi, zi1, pt_buf)
                    if nonemp:
                        any_nonempty = True
                    if not ok_sub:
                        all_ok = False
                        break
                if not all_ok or not any_nonempty:
                    brep_layers.append(i)
                    if pt_buf:
                        uncert_interior_pts[i] = pt_buf[0]

    # 3. Exact B-Rep verification on layer 0 (if needed) and uncertified layers only.
    def _slab_shape(idx: int) -> Any:
        sx = xlen + 2.0
        sy = ylen + 2.0
        box = Solid(BRepPrimAPI_MakeBox(sx, sy, h).Shape())
        return box.translate((cx - 0.5 * sx, cy - 0.5 * sy, zmin + idx * h)).to_ocp()

    found: list[float] = []
    slab_cache: dict[int, Any] = {}
    orig_brep = set(brep_layers)
    brep_set = set(brep_layers)

    def _get_slab_solid(idx: int) -> Any:
        s = slab_cache.get(idx)
        if s is None:
            s = _occ_common_no_clean(occ, _slab_shape(idx))
            slab_cache[idx] = s
        return s

    if need_layer0:
        below0 = _get_slab_solid(0)
        layer0_found = False
        for sol in below0.solids():
            sol_zmin = exact_bbox(sol)[2]
            if sol_zmin > zmin + 1e-6:
                found.append(round(sol_zmin, 4))
                layer0_found = True
        if not layer0_found and n_layers > 1 and 1 not in brep_set:
            brep_set.add(1)

    if brep_set:
        import heapq
        from OCP.BRepClass3d import BRepClass3d_SolidClassifier
        from OCP.gp import gp_Pnt
        from OCP.TopAbs import TopAbs_OUT

        queue = sorted(brep_set)
        heapq.heapify(queue)
        while queue:
            i = heapq.heappop(queue)
            curr = _get_slab_solid(i)
            below = _get_slab_solid(i - 1)
            layer_found = False
            for sol in curr.solids():
                sol_vol = sol.volume
                if sol_vol <= 1e-12:
                    continue
                if below.is_empty:
                    inter_vol = 0.0
                else:
                    inter_vol = _occ_common_no_clean(
                        sol.translate((0.0, 0.0, -h)).to_ocp(), below.to_ocp()
                    ).volume
                if inter_vol < min(1e-9, 0.5 * sol_vol):
                    found.append(round(zmin + i * h, 4))
                    layer_found = True
            # Guard against silent OCCT component drops: if an uncertified layer
            # found no B-Rep island, verify layer i+1 against slab(i) (catching
            # any component omitted from slab(i) that reappears in slab(i+1)),
            # and check whether curr dropped a proven interior point of an
            # uncertified slice region so multi-layer or top-layer drops cannot
            # silently pass either.
            if not layer_found:
                dropped_in_curr = False
                pt_uncert = uncert_interior_pts.get(i)
                if pt_uncert is not None:
                    ux, uy, uz = pt_uncert
                    if curr.is_empty:
                        dropped_in_curr = True
                    else:
                        c_clf = BRepClass3d_SolidClassifier(curr.to_ocp())
                        c_clf.Perform(gp_Pnt(ux, uy, uz), cert_tol)
                        if c_clf.State() == TopAbs_OUT:
                            dropped_in_curr = True
                if (i in orig_brep or dropped_in_curr) and (i + 1) < n_layers:
                    if (i + 1) not in brep_set:
                        brep_set.add(i + 1)
                        heapq.heappush(queue, i + 1)
                    if dropped_in_curr:
                        orig_brep.add(i + 1)
                elif dropped_in_curr and (i + 1) >= n_layers:
                    ux, uy, uz = uncert_interior_pts[i]
                    clf_occ = _ctx_get_classifier(occ, ctx)
                    clf_occ.Perform(gp_Pnt(ux, uy, uz - h), cert_tol)
                    if clf_occ.State() == TopAbs_OUT:
                        found.append(round(zmin + i * h, 4))
            if (i - 1) in slab_cache:
                del slab_cache[i - 1]
            if i in slab_cache and (i + 1) not in brep_set:
                del slab_cache[i]

    return {
        "ok": len(found) == 0,
        "layer_height_mm": h,
        "islands_z": found,
    }


def check_floating_islands(
    shape_or_wp: Any,
    *,
    h: float = 0.2,
    bed_z: float = 0.0,
) -> dict[str, Any]:
    """C5 layer-by-layer floating island check using exact B-Rep bounds."""
    from vibe_cading.tools.step_primitives import as_solid

    _require_positive("h", h)
    solid = as_solid(shape_or_wp, label="shape")
    return _check_floating_islands_impl(solid, h=h, bed_z=bed_z, ctx=None)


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
    ctx: dict[str, Any] = {"bbox": bbox_vals}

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
        c1 = _check_overhangs_impl(
            solid,
            max_overhang_deg=max_overhang_deg,
            bed_z=0.0,
            tol=0.05,
            eps=1e-6,
            ctx=ctx,
        )
        results["checks"]["c1"] = c1
        if not c1["ok"]:
            overall_ok = False

    if "c2" in selected:
        c2 = _check_bridges_impl(
            solid, max_bridge_mm=max_bridge_mm, bed_z=0.0, ctx=ctx
        )
        results["checks"]["c2"] = c2
        if not c2["ok"]:
            overall_ok = False

    if "c3" in selected:
        c3 = _check_wall_thickness_impl(
            solid,
            e=line_width,
            h=layer_height,
            spacing=spacing,
            tol=0.02,
            max_reported=25,
            ctx=ctx,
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
        c4 = _check_layer_grid_impl(
            solid, h=layer_height, h0=first_layer_height, bed_z=0.0, ctx=ctx
        )
        results["checks"]["c4"] = c4
        if strict_grid and not c4["ok"]:
            overall_ok = False

    if "c5" in selected:
        c5 = _check_floating_islands_impl(
            solid, h=layer_height, bed_z=0.0, ctx=ctx
        )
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
