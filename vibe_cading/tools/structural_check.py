#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Pure-OCP structural verification CLI and library for vibe-cading / STEP parts.

Automates the zero-FEA, exact B-Rep structural checks defined in
``vibe/skills/structural-integrity/references/verification.md``:

* **SC1** — planar cross-section sweep (net area, centroid, 2D inertia tensor,
  principal moments, elastic section modulus ``Z_min``, minimum continuous
  ligament, closed vs. open torsion classification, anisotropic nominal stress)
* **SC2** — sharp internal-corner & concave fillet ``r / t`` stress-riser audit
* **SC3** — cantilever deflection, peak bending strain (4 ``ST3`` profiles),
  print-frame orientation, and optional B-Rep measured root thickness
* **SC4** — fastener edge distance ``L_s`` / ``e_d`` (round holes, horizontal
  teardrop ``+Z`` apexes, regular hex-nut pockets), hole-to-hole pitch ``p``,
  and coaxial boss radial wall ``w_boss``
* **SC5** — print-frame load-axis angle against ``+Z`` (integrating
  ``ManufacturingIntent.structural.load_cases``) and multi-part kinematic
  interlock volume sweeps

Note: This module deliberately defines **no public classes** so AST crawlers
(``engine_api.json``) never catalog CLI internals as CAD model classes. It
imports zero ``cadquery`` or ``build123d`` packages anywhere and defers all
``OCP`` imports lazily inside functions so module import and ``--help`` stay
instant and pass ``check_backend_isolation.py`` Layers A & B.

Usage::

    python3 vibe_cading/tools/structural_check.py vibe_cading.mechanical.enclosures.cable_clip.CableClip
    python3 vibe_cading/tools/structural_check.py part.step --axis X --step 2.0 --json
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from vibe_cading.tools.model_loader import (  # noqa: E402
    load_solid,
    load_target_solid,
    parse_params,
)

ALL_CHECKS: tuple[str, ...] = ("sc1", "sc2", "sc3", "sc4", "sc5")
DEFAULT_CHECKS: tuple[str, ...] = ("sc1", "sc2", "sc4")

_VALID_PROCESSES: frozenset[str] = frozenset({"fdm", "sla", "sls", "cnc", "other"})

# (strain_coeff, tip_force_coeff) from vibe/skills/structural-integrity/references/rules.md ST3
_CANTILEVER_PROFILES: dict[str, tuple[float, float]] = {
    "uniform": (1.5, 1.0),
    "linear_taper": (0.92, 0.6114),
    "parabolic": (0.75, 0.5),
    "triangular_width": (1.0, 2.0 / 3.0),
}

_VALID_LOAD_KINDS: frozenset[str] = frozenset({
    "tension",
    "compression",
    "bending",
    "shear",
    "torsion",
    "snap_flex",
    "clamp_preload",
})

_Z_BENIGN_LOAD_KINDS: frozenset[str] = frozenset({"compression", "clamp_preload"})

_AXIS_MAP: dict[str, tuple[float, float, float]] = {
    "X": (1.0, 0.0, 0.0),
    "+X": (1.0, 0.0, 0.0),
    "-X": (-1.0, 0.0, 0.0),
    "Y": (0.0, 1.0, 0.0),
    "+Y": (0.0, 1.0, 0.0),
    "-Y": (0.0, -1.0, 0.0),
    "Z": (0.0, 0.0, 1.0),
    "+Z": (0.0, 0.0, 1.0),
    "-Z": (0.0, 0.0, -1.0),
}


# --------------------------------------------------------------------------
# Validation & pure-math helpers (zero OCCT)
# --------------------------------------------------------------------------

def _require_pos_float(name: str, value: Any) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(float(value))
        or float(value) <= 0.0
    ):
        raise ValueError(f"{name} must be a finite number > 0, got {value!r}")
    return float(value)


def _require_nonneg_float(name: str, value: Any) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(float(value))
        or float(value) < 0.0
    ):
        raise ValueError(f"{name} must be a finite number >= 0, got {value!r}")
    return float(value)


def _require_finite_float(name: str, value: Any) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(float(value))
    ):
        raise ValueError(f"{name} must be a finite number, got {value!r}")
    return float(value)


def _require_process(process: Any) -> str:
    if not isinstance(process, str):
        raise ValueError(
            f"process must be one of {sorted(_VALID_PROCESSES)}, got {process!r}"
        )
    proc = process.strip().lower()
    if proc not in _VALID_PROCESSES:
        raise ValueError(
            f"process must be one of {sorted(_VALID_PROCESSES)}, got {process!r}"
        )
    return proc


def _vdot(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _vcross(
    a: tuple[float, float, float], b: tuple[float, float, float]
) -> tuple[float, float, float]:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _vsub(
    a: tuple[float, float, float], b: tuple[float, float, float]
) -> tuple[float, float, float]:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _vadd(
    a: tuple[float, float, float], b: tuple[float, float, float]
) -> tuple[float, float, float]:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _vscale(a: tuple[float, float, float], s: float) -> tuple[float, float, float]:
    return (a[0] * s, a[1] * s, a[2] * s)


def _vlen(a: tuple[float, float, float]) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def _normalize_vec3(name: str, vec: Any) -> tuple[float, float, float]:
    if not isinstance(vec, (tuple, list)) or len(vec) != 3:
        raise ValueError(f"{name} must be a 3-element numeric vector, got {vec!r}")
    coords = tuple(_require_finite_float(f"{name}[{i}]", c) for i, c in enumerate(vec))
    mag = _vlen(coords)
    if mag <= 1e-12:
        raise ValueError(f"{name} must be a non-zero vector, got {vec!r}")
    return (coords[0] / mag, coords[1] / mag, coords[2] / mag)


def _parse_axis(axis: str | Sequence[float]) -> tuple[float, float, float]:
    if isinstance(axis, str):
        key = axis.strip().upper()
        if key in _AXIS_MAP:
            return _AXIS_MAP[key]
        raise ValueError(
            f"Unknown axis {axis!r}. Expected 'X', 'Y', 'Z' (optional +/-) or a 3-vector."
        )
    return _normalize_vec3("axis", axis)


def _rotate_vec3_xyz(
    vec: tuple[float, float, float],
    rotate_xyz: tuple[float, float, float] | None,
) -> tuple[float, float, float]:
    """Apply extrinsic ``(rx, ry, rz)`` degree rotations matching ``step_primitives.rotate_xyz``."""
    if rotate_xyz is None:
        return vec
    x, y, z = float(vec[0]), float(vec[1]), float(vec[2])
    rx, ry, rz = (
        _require_finite_float("rotate_xyz[0]", rotate_xyz[0]),
        _require_finite_float("rotate_xyz[1]", rotate_xyz[1]),
        _require_finite_float("rotate_xyz[2]", rotate_xyz[2]),
    )
    if rx:
        cr, sr = math.cos(math.radians(rx)), math.sin(math.radians(rx))
        y, z = y * cr - z * sr, y * sr + z * cr
    if ry:
        cr, sr = math.cos(math.radians(ry)), math.sin(math.radians(ry))
        x, z = x * cr + z * sr, -x * sr + z * cr
    if rz:
        cr, sr = math.cos(math.radians(rz)), math.sin(math.radians(rz))
        x, y = x * cr - y * sr, x * sr + y * cr
    return (x, y, z)


def _plane_basis(
    normal: tuple[float, float, float],
) -> tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]:
    """Build a deterministic right-handed orthonormal basis ``(u, v, n)``."""
    nx, ny, nz = normal
    if abs(nx) > 1.0 - 1e-6:
        u = (0.0, 1.0, 0.0)
        v = (0.0, 0.0, 1.0 if nx > 0 else -1.0)
        return u, v, (1.0 if nx > 0 else -1.0, 0.0, 0.0)
    if abs(ny) > 1.0 - 1e-6:
        u = (1.0, 0.0, 0.0)
        v = (0.0, 0.0, -1.0 if ny > 0 else 1.0)
        return u, v, (0.0, 1.0 if ny > 0 else -1.0, 0.0)
    if abs(nz) > 1.0 - 1e-6:
        u = (1.0, 0.0, 0.0)
        v = (0.0, 1.0 if nz > 0 else -1.0, 0.0)
        return u, v, (0.0, 0.0, 1.0 if nz > 0 else -1.0)
    ref = (0.0, 0.0, 1.0) if abs(nz) < 0.9 else (1.0, 0.0, 0.0)
    u_raw = _vcross(ref, normal)
    umag = _vlen(u_raw)
    u = _vscale(u_raw, 1.0 / umag)
    v = _vcross(normal, u)
    return u, v, normal


# --------------------------------------------------------------------------
# 2D polygon / ray helpers for SC1
# --------------------------------------------------------------------------

def _polygon_area_2d(pts: list[tuple[float, float]]) -> float:
    n = len(pts)
    if n < 3:
        return 0.0
    total = 0.0
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        total += x0 * y1 - x1 * y0
    return abs(0.5 * total)


def _convex_hull_area_2d(pts: list[tuple[float, float]]) -> float:
    unique = sorted(set((round(x, 6), round(y, 6)) for x, y in pts))
    if len(unique) < 3:
        return 0.0

    def _cross(
        o: tuple[float, float], a: tuple[float, float], b: tuple[float, float]
    ) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for p in unique:
        while len(lower) >= 2 and _cross(lower[-2], lower[-1], p) <= 0.0:
            lower.pop()
        lower.append(p)
    upper: list[tuple[float, float]] = []
    for p in reversed(unique):
        while len(upper) >= 2 and _cross(upper[-2], upper[-1], p) <= 0.0:
            upper.pop()
        upper.append(p)
    hull = lower[:-1] + upper[:-1]
    return _polygon_area_2d(hull)


def _point_in_segments_2d(
    pt: tuple[float, float],
    segments: list[tuple[tuple[float, float], tuple[float, float], bool]],
) -> bool:
    px, py = pt
    inside = False
    for (ax, ay), (bx, by), _is_line in segments:
        if (ay > py) != (by > py):
            x_int = ax + (py - ay) * (bx - ax) / (by - ay)
            if x_int > px:
                inside = not inside
    return inside


def _ray_segment_hit_2d(
    origin: tuple[float, float],
    direction: tuple[float, float],
    seg_a: tuple[float, float],
    seg_b: tuple[float, float],
) -> float | None:
    ox, oy = origin
    dx, dy = direction
    sx, sy = seg_b[0] - seg_a[0], seg_b[1] - seg_a[1]
    denom = dx * sy - dy * sx
    if abs(denom) < 1e-12:
        return None
    qpx, qpy = seg_a[0] - ox, seg_a[1] - oy
    t = (qpx * sy - qpy * sx) / denom
    u = (qpx * dy - qpy * dx) / denom
    if t > 1e-5 and -1e-6 <= u <= 1.0 + 1e-6:
        return t
    return None


def _face_min_ligament_2d(
    segments: list[tuple[tuple[float, float], tuple[float, float], bool]],
) -> float | None:
    """Measure minimum continuous inward wall/ligament width of a 2D face."""
    min_t: float | None = None
    for idx, (a, b, is_line) in enumerate(segments):
        ex, ey = b[0] - a[0], b[1] - a[1]
        seg_len = math.hypot(ex, ey)
        if seg_len < 1e-4:
            continue
        nx, ny = -ey / seg_len, ex / seg_len
        fracs = (0.25, 0.5, 0.75) if (is_line and seg_len >= 0.4) else (0.5,)
        for frac in fracs:
            mx = a[0] + ex * frac
            my = a[1] + ey * frac
            n_in: tuple[float, float] | None = None
            base_eps = min(0.02, 0.2 * seg_len)
            for eps in (base_eps, base_eps * 0.2, 1e-4):
                p_plus = (mx + nx * eps, my + ny * eps)
                p_minus = (mx - nx * eps, my - ny * eps)
                in_p = _point_in_segments_2d(p_plus, segments)
                in_m = _point_in_segments_2d(p_minus, segments)
                if in_p and not in_m:
                    n_in = (nx, ny)
                    break
                if in_m and not in_p:
                    n_in = (-nx, -ny)
                    break
            if n_in is None:
                continue
            best_hit: float | None = None
            for j, (sa, sb, _sl) in enumerate(segments):
                if j == idx:
                    continue
                t = _ray_segment_hit_2d((mx, my), n_in, sa, sb)
                if t is not None and (best_hit is None or t < best_hit):
                    best_hit = t
            if best_hit is not None and (min_t is None or best_hit < min_t):
                min_t = best_hit
    return min_t


def _sample_wire_2d(
    occ_wire: Any,
    occ_face: Any,
    origin: tuple[float, float, float],
    u_vec: tuple[float, float, float],
    v_vec: tuple[float, float, float],
) -> tuple[
    list[tuple[float, float]],
    list[tuple[tuple[float, float], tuple[float, float], bool]],
    float,
]:
    """Sample an OCCT wire into ordered 2D loop points, segments, and exact perimeter."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.BRepGProp import BRepGProp
    from OCP.BRepTools import BRepTools_WireExplorer
    from OCP.GeomAbs import GeomAbs_Line
    from OCP.GProp import GProp_GProps
    from OCP.TopAbs import TopAbs_REVERSED

    def _to_uv(pt: Any) -> tuple[float, float]:
        d = (pt.X() - origin[0], pt.Y() - origin[1], pt.Z() - origin[2])
        return (_vdot(d, u_vec), _vdot(d, v_vec))

    loop_pts: list[tuple[float, float]] = []
    segments: list[tuple[tuple[float, float], tuple[float, float], bool]] = []
    perimeter = 0.0

    wexp = BRepTools_WireExplorer(occ_wire, occ_face)
    while wexp.More():
        edge = wexp.Current()
        wexp.Next()
        if BRep_Tool.Degenerated_s(edge):
            continue
        lprops = GProp_GProps()
        BRepGProp.LinearProperties_s(edge, lprops)
        edge_len = float(lprops.Mass())
        if edge_len < 1e-9:
            continue
        perimeter += edge_len

        cad = BRepAdaptor_Curve(edge)
        t0, t1 = cad.FirstParameter(), cad.LastParameter()
        reversed_e = edge.Orientation() == TopAbs_REVERSED
        is_line = cad.GetType() == GeomAbs_Line
        if is_line:
            n_seg = 1
        else:
            n_seg = max(24, min(72, int(math.ceil(edge_len / 0.3))))

        edge_pts: list[tuple[float, float]] = []
        for k in range(n_seg + 1):
            frac = (n_seg - k) / n_seg if reversed_e else k / n_seg
            p = cad.Value(t0 + (t1 - t0) * frac)
            edge_pts.append(_to_uv(p))

        for k in range(n_seg):
            segments.append((edge_pts[k], edge_pts[k + 1], is_line))
        loop_pts.extend(edge_pts[:-1])

    return loop_pts, segments, perimeter


# --------------------------------------------------------------------------
# SC1 — Cross-section minimum ligament, section modulus & torsion
# --------------------------------------------------------------------------

def _collect_auto_stations(
    solid: Any,
    n_vec: tuple[float, float, float],
    step: float,
) -> list[float]:
    from vibe_cading.tools.dfam_check import (
        _face_area_and_center,
        _face_geom_type,
        _face_normal,
        _iter_faces,
        exact_bbox,
    )

    xmin, ymin, zmin, xmax, ymax, zmax = exact_bbox(solid)
    corners = [
        (x, y, z)
        for x in (xmin, xmax)
        for y in (ymin, ymax)
        for z in (zmin, zmax)
    ]
    projs = [_vdot(c, n_vec) for c in corners]
    s_min, s_max = min(projs), max(projs)
    span = s_max - s_min
    if span <= 1e-6:
        return []

    eps = min(0.05, 0.01 * span)
    raw: list[float] = []

    # Uniform sweep across full span
    n_steps = max(2, int(math.ceil((span - 2.0 * eps) / step)))
    for i in range(n_steps + 1):
        raw.append(s_min + eps + (span - 2.0 * eps) * i / n_steps)

    # Inject stations around internal planar face jumps and hole centerlines
    internal_planes: list[float] = []
    for f in _iter_faces(solid.to_ocp()):
        gt, adaptor = _face_geom_type(f)
        if gt == "PLANE":
            fn = _face_normal(f)
            if abs(_vdot(fn, n_vec)) > 0.99:
                _area, center = _face_area_and_center(f)
                s_f = _vdot(center, n_vec)
                if s_min + 1e-4 < s_f < s_max - 1e-4:
                    internal_planes.append(s_f)
        elif gt == "CYLINDER":
            cyl = adaptor.Cylinder()
            ax_d = cyl.Axis().Direction()
            ax_vec = (float(ax_d.X()), float(ax_d.Y()), float(ax_d.Z()))
            if abs(_vdot(ax_vec, n_vec)) < 0.25:
                _c_area, c_center = _face_area_and_center(f)
                loc = cyl.Location()
                loc_v = (float(loc.X()), float(loc.Y()), float(loc.Z()))
                # Project cylinder axis point aligned with face centroid so split/D-holes
                # still land on the true hole centerline while tilted bores stay in-span.
                p_axis = _vadd(
                    loc_v, _vscale(ax_vec, _vdot(_vsub(c_center, loc_v), ax_vec))
                )
                s_c = _vdot(p_axis, n_vec)
                if s_min + 1e-4 < s_c < s_max - 1e-4:
                    raw.append(s_c)

    # Deduplicate internal plane coordinates and inject offsets + midpoints
    internal_planes.sort()
    uniq_planes: list[float] = []
    for s_f in internal_planes:
        if not uniq_planes or s_f - uniq_planes[-1] > 1e-3:
            uniq_planes.append(s_f)

    delta = min(0.05, 0.25 * step)
    for idx, s_f in enumerate(uniq_planes):
        raw.append(s_f - delta)
        raw.append(s_f + delta)
        if idx + 1 < len(uniq_planes):
            gap = uniq_planes[idx + 1] - s_f
            if gap <= 2.0 * step:
                raw.append(0.5 * (s_f + uniq_planes[idx + 1]))

    # Inject interior B-Rep vertex projections (catching V-grooves, chamfer roots, hex
    # cutout vertices, and angled notches that have no perpendicular end planes), skipping
    # coordinates already coplanar with internal_planes to avoid coplanar-face slicing.
    from OCP.BRep import BRep_Tool
    from OCP.TopAbs import TopAbs_VERTEX
    from OCP.TopExp import TopExp
    from OCP.TopoDS import TopoDS
    from OCP.TopTools import TopTools_IndexedMapOfShape

    vmap = TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(solid.to_ocp(), TopAbs_VERTEX, vmap)
    vert_s: list[float] = []
    for vi in range(1, vmap.Extent() + 1):
        vp = BRep_Tool.Pnt_s(TopoDS.Vertex_s(vmap.FindKey(vi)))
        sv = _vdot((float(vp.X()), float(vp.Y()), float(vp.Z())), n_vec)
        if s_min + 1e-4 < sv < s_max - 1e-4:
            vert_s.append(sv)
    vert_s.sort()
    extra_verts: list[float] = []
    for sv in vert_s:
        if extra_verts and sv - extra_verts[-1] <= 1e-2:
            continue
        if any(abs(sv - sp) <= 1e-2 for sp in uniq_planes):
            continue
        extra_verts.append(sv)
    if len(extra_verts) > 64:
        stride = len(extra_verts) / 64.0
        extra_verts = [extra_verts[int(k * stride)] for k in range(64)]
    raw.extend(extra_verts)

    # Clamp strictly inside solid span and deduplicate
    filtered = sorted(s for s in raw if s_min + 1e-4 < s < s_max - 1e-4)
    dedup: list[float] = []
    for s in filtered:
        if not dedup or s - dedup[-1] > 1e-3:
            dedup.append(s)
    return dedup


def check_cross_sections(
    shape_or_wp: Any,
    *,
    axis: str | tuple[float, float, float] = "X",
    step: float = 2.0,
    stations: Sequence[float] | None = None,
    min_ligament_mm: float = 0.9,
    force_n: float | None = None,
    moment_nmm: float | None = None,
    torque_nmm: float | None = None,
    sigma_xy: float = 45.0,
    sigma_z: float = 15.0,
    safety_factor: float = 2.0,
    process: str = "fdm",
    bed_z: float = 0.0,
) -> dict[str, Any]:
    """SC1 planar cross-section sweep for area, ``Z_min``, ligament, and torsion."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.BRepGProp import BRepGProp
    from OCP.BRepTools import BRepTools
    from OCP.gp import gp_Dir, gp_Pln, gp_Pnt
    from OCP.GProp import GProp_GProps
    from OCP.TopAbs import TopAbs_WIRE
    from OCP.TopExp import TopExp
    from OCP.TopoDS import TopoDS
    from OCP.TopTools import TopTools_IndexedMapOfShape

    from vibe_cading.tools.dfam_check import _iter_faces, _pt_dict, exact_bbox
    from vibe_cading.tools.step_primitives import as_solid

    n_vec = _parse_axis(axis)
    step = _require_pos_float("step", step)
    min_ligament_mm = _require_pos_float("min_ligament_mm", min_ligament_mm)
    sigma_xy = _require_pos_float("sigma_xy", sigma_xy)
    sigma_z = _require_pos_float("sigma_z", sigma_z)
    safety_factor = _require_pos_float("safety_factor", safety_factor)
    proc = _require_process(process)
    _require_finite_float("bed_z", bed_z)
    if force_n is not None:
        force_n = _require_nonneg_float("force_n", force_n)
    if moment_nmm is not None:
        moment_nmm = _require_nonneg_float("moment_nmm", moment_nmm)
    if torque_nmm is not None:
        torque_nmm = _require_nonneg_float("torque_nmm", torque_nmm)

    solid = as_solid(shape_or_wp, label="shape")
    occ_solid = solid.to_ocp()
    xmin, ymin, zmin, xmax, ymax, zmax = exact_bbox(solid)
    bbox_center = (
        0.5 * (xmin + xmax),
        0.5 * (ymin + ymax),
        0.5 * (zmin + zmax),
    )
    bbox_diag = math.sqrt(
        (xmax - xmin) ** 2 + (ymax - ymin) ** 2 + (zmax - zmin) ** 2
    )
    plane_span = max(bbox_diag * 2.0 + 10.0, 50.0)
    u_vec, v_vec, n_vec = _plane_basis(n_vec)

    if stations is not None:
        station_coords = [_require_finite_float(f"stations[{i}]", s) for i, s in enumerate(stations)]
        if not station_coords:
            raise ValueError("stations must be a non-empty sequence when supplied")
    else:
        station_coords = _collect_auto_stations(solid, n_vec, step)

    # Match SC3/SC5 45-degree boundary: strictly < 45 deg from +Z is layer-separating
    sigma_dir = (
        sigma_z
        if (proc == "fdm" and abs(n_vec[2]) > math.cos(math.radians(45.0)) + 1e-9)
        else sigma_xy
    )
    sigma_allow = sigma_dir / safety_factor
    tau_allow = 0.5 * sigma_allow

    center_proj = _vdot(bbox_center, n_vec)
    station_results: list[dict[str, Any]] = []
    failed_count = 0
    has_open = False
    max_sigma: float | None = None
    max_tau: float | None = None

    for s in station_coords:
        shift = s - center_proj
        origin = _vadd(bbox_center, _vscale(n_vec, shift))
        pln = gp_Pln(gp_Pnt(*origin), gp_Dir(*n_vec))
        pface = BRepBuilderAPI_MakeFace(
            pln, -plane_span, plane_span, -plane_span, plane_span
        ).Face()
        common = BRepAlgoAPI_Common(occ_solid, pface)
        common.Build()
        if not common.IsDone():
            continue
        sec_shape = common.Shape()
        sec_faces = _iter_faces(sec_shape)
        if not sec_faces:
            continue

        gprops = GProp_GProps()
        BRepGProp.SurfaceProperties_s(sec_shape, gprops)
        area = float(gprops.Mass())
        if area <= 1e-9:
            continue

        com_gp = gprops.CentreOfMass()
        com = (float(com_gp.X()), float(com_gp.Y()), float(com_gp.Z()))
        com_rel = _vsub(com, origin)
        uc = _vdot(com_rel, u_vec)
        vc = _vdot(com_rel, v_vec)

        mat = gprops.MatrixOfInertia()
        m3 = [[float(mat.Value(r, c)) for c in range(1, 4)] for r in range(1, 4)]

        def _quad(
            a: tuple[float, float, float], b: tuple[float, float, float]
        ) -> float:
            return sum(
                a[i] * m3[i][j] * b[j] for i in range(3) for j in range(3)
            )

        # OCCT MatrixOfInertia() stores M_ij = -int(x_i x_j dA) for i != j,
        # so u^T M u = int(v^2 dA) = I_uu, v^T M v = int(u^2 dA) = I_vv,
        # and u^T M v = -int(u*v dA) = -I_uv.
        i_uu = max(0.0, _quad(u_vec, u_vec))
        i_vv = max(0.0, _quad(v_vec, v_vec))
        m_uv = _quad(u_vec, v_vec)
        i_uv = -m_uv

        avg_i = 0.5 * (i_uu + i_vv)
        diff_i = 0.5 * (i_uu - i_vv)
        rad_i = math.hypot(diff_i, m_uv)
        i_max = avg_i + rad_i
        i_min = max(0.0, avg_i - rad_i)
        if rad_i <= 1e-9 * max(avg_i, 1.0):
            theta = 0.0
        else:
            theta = 0.5 * math.atan2(2.0 * m_uv, i_uu - i_vv)

        ct, st_ang = math.cos(theta), math.sin(theta)
        # e_max is neutral axis with I = I_max; e_min is neutral axis with I = I_min
        e_max_2d = (ct, st_ang)
        e_min_2d = (-st_ang, ct)

        all_boundary_pts: list[tuple[float, float]] = []
        station_min_lig: float | None = None
        face_kinds: list[str] = []
        # Per-face torsion records: (kind, J_i, two_am_t_i, t_eff_i, r_max_i)
        face_torsion_records: list[tuple[str, float, float, float, float]] = []
        closed_am_total = 0.0
        closed_2_am_t_total = 0.0
        closed_t_min: float | None = None
        j_total = 0.0

        for face in sec_faces:
            wmap = TopTools_IndexedMapOfShape()
            TopExp.MapShapes_s(face, TopAbs_WIRE, wmap)
            n_wires = wmap.Extent()
            outer_w = BRepTools.OuterWire_s(face)

            f_props = GProp_GProps()
            BRepGProp.SurfaceProperties_s(face, f_props)
            f_area = float(f_props.Mass())
            if f_area <= 1e-9:
                continue
            f_com_gp = f_props.CentreOfMass()
            f_com_rel = _vsub(
                (float(f_com_gp.X()), float(f_com_gp.Y()), float(f_com_gp.Z())),
                origin,
            )
            f_uc = _vdot(f_com_rel, u_vec)
            f_vc = _vdot(f_com_rel, v_vec)

            face_segments: list[tuple[tuple[float, float], tuple[float, float], bool]] = []
            outer_pts, outer_segs, outer_perim = _sample_wire_2d(
                outer_w, face, origin, u_vec, v_vec
            )
            face_segments.extend(outer_segs)
            all_boundary_pts.extend(outer_pts)
            f_r_max = (
                max(math.hypot(pu - f_uc, pv - f_vc) for pu, pv in outer_pts)
                if outer_pts
                else 0.0
            )

            inner_wires: list[Any] = []
            inner_area_sum = 0.0
            inner_perim_sum = 0.0
            for k in range(1, n_wires + 1):
                w = TopoDS.Wire_s(wmap.FindKey(k))
                if w.IsSame(outer_w):
                    continue
                inner_wires.append(w)
                in_pts, in_segs, in_perim = _sample_wire_2d(
                    w, face, origin, u_vec, v_vec
                )
                face_segments.extend(in_segs)
                all_boundary_pts.extend(in_pts)
                inner_area_sum += _polygon_area_2d(in_pts)
                inner_perim_sum += in_perim

            f_lig = _face_min_ligament_2d(face_segments)

            if n_wires >= 2 and inner_wires:
                outer_area = max(f_area + inner_area_sum, _polygon_area_2d(outer_pts))

                t_loop: float | None = None
                for iw in inner_wires:
                    ext = BRepExtrema_DistShapeShape(outer_w, iw)
                    if ext.IsDone() and ext.NbSolution() > 0:
                        d_val = float(ext.Value())
                        if t_loop is None or d_val < t_loop:
                            t_loop = d_val
                for i1 in range(len(inner_wires)):
                    for i2 in range(i1 + 1, len(inner_wires)):
                        ext = BRepExtrema_DistShapeShape(inner_wires[i1], inner_wires[i2])
                        if ext.IsDone() and ext.NbSolution() > 0:
                            d_val = float(ext.Value())
                            if t_loop is None or d_val < t_loop:
                                t_loop = d_val

                if t_loop is not None:
                    if f_lig is None or t_loop < f_lig:
                        f_lig = t_loop

                # Gate thin-walled Bredt-Batho strictly to single-cavity thin-walled loops;
                # open/slit outer contours with small wall holes stay "open" rather than
                # being promoted to "closed_thick"; thick single-cell tubes use max(Saint-Venant,
                # Bredt-Batho) for smooth continuity at t/R = 0.25 while remaining conservative.
                r_out_eq = math.sqrt(outer_area / math.pi) if outer_area > 1e-9 else 0.0
                is_thin_single_cell = (
                    len(inner_wires) == 1
                    and t_loop is not None
                    and r_out_eq > 1e-9
                    and (t_loop / r_out_eq) <= 0.25 + 1e-3
                    and (inner_area_sum / max(outer_area, 1e-9)) >= 0.40 - 1e-3
                )
                outer_compactness = (
                    (4.0 * math.pi * outer_area) / (outer_perim * outer_perim)
                    if outer_perim > 1e-9
                    else 0.0
                )
                outer_hull_area = _convex_hull_area_2d(outer_pts)
                outer_solidity = (
                    outer_area / outer_hull_area if outer_hull_area > 1e-9 else 1.0
                )
                outer_is_open = (
                    (outer_compactness < 0.45 or outer_solidity < 0.85)
                    and not is_thin_single_cell
                    and (inner_area_sum / max(outer_hull_area, 1e-9)) < 0.20
                )

                if outer_is_open:
                    face_kinds.append("open")
                    tot_perim = outer_perim + inner_perim_sum
                    t_strip = (2.0 * f_area / tot_perim) if tot_perim > 1e-9 else 0.0
                    t_eff = (
                        min(f_lig, t_strip)
                        if (f_lig is not None and t_strip > 0.0)
                        else (f_lig or t_strip)
                    )
                    j_face = (
                        (1.0 / 3.0) * (f_area / t_eff) * (t_eff ** 3)
                        if t_eff > 1e-9
                        else 0.0
                    )
                    j_total += j_face
                    face_torsion_records.append(("open", j_face, 0.0, t_eff, f_r_max))
                elif is_thin_single_cell and t_loop is not None:
                    if closed_t_min is None or t_loop < closed_t_min:
                        closed_t_min = t_loop
                    face_kinds.append("closed")
                    # Unbiased geometric-mean midline area: exact pi*((R+r)/2)^2 for concentric rings
                    a_m = 0.25 * (math.sqrt(outer_area) + math.sqrt(inner_area_sum)) ** 2
                    p_m = 0.5 * (outer_perim + inner_perim_sum)
                    two_am_t = 2.0 * a_m * t_loop
                    j_face = (4.0 * a_m * a_m * t_loop) / p_m if p_m > 1e-9 else 0.0
                    closed_am_total += a_m
                    closed_2_am_t_total += two_am_t
                    j_total += j_face
                    face_torsion_records.append(("closed", j_face, two_am_t, t_loop, f_r_max))
                else:
                    if t_loop is not None and (closed_t_min is None or t_loop < closed_t_min):
                        closed_t_min = t_loop
                    face_kinds.append("closed_thick")
                    f_i_p = (
                        float(f_props.MatrixOfInertia().Value(1, 1))
                        + float(f_props.MatrixOfInertia().Value(2, 2))
                        + float(f_props.MatrixOfInertia().Value(3, 3))
                    ) * 0.5
                    j_sv = (
                        (f_area ** 4) / (4.0 * (math.pi ** 2) * f_i_p)
                        if f_i_p > 1e-12
                        else 0.0
                    )
                    j_est = j_sv
                    if len(inner_wires) == 1 and t_loop is not None:
                        # Bredt-Batho lower bound (provably <= exact J for concentric rings
                        # since ((R+r)/2)^2 <= (R^2+r^2)/2) avoids solid-formula collapse on
                        # medium-thick hollow tubes while small-hole rods keep higher j_sv.
                        a_m = 0.25 * (math.sqrt(outer_area) + math.sqrt(inner_area_sum)) ** 2
                        p_m = 0.5 * (outer_perim + inner_perim_sum)
                        j_bb = (4.0 * a_m * a_m * t_loop) / p_m if p_m > 1e-9 else 0.0
                        j_est = max(j_sv, j_bb)
                    elif (
                        len(inner_wires) >= 2
                        and t_loop is not None
                        and outer_perim > 1e-9
                    ):
                        # Conservative multi-hole outer-wall bound (avoids summing hole perimeters)
                        j_outer_bound = (
                            4.0 * ((0.5 * outer_area) ** 2) * t_loop / outer_perim
                        )
                        j_est = min(j_est, j_outer_bound) if j_est > 0.0 else j_outer_bound
                    j_total += j_est
                    face_torsion_records.append(("closed_thick", j_est, 0.0, 0.0, f_r_max))
            else:
                compactness = (
                    (4.0 * math.pi * f_area) / (outer_perim * outer_perim)
                    if outer_perim > 1e-9
                    else 0.0
                )
                hull_area = _convex_hull_area_2d(outer_pts)
                solidity = f_area / hull_area if hull_area > 1e-9 else 1.0
                if compactness < 0.45 or solidity < 0.85:
                    face_kinds.append("open")
                    t_strip = (2.0 * f_area / outer_perim) if outer_perim > 1e-9 else 0.0
                    t_eff = min(f_lig, t_strip) if (f_lig is not None and t_strip > 0.0) else (f_lig or t_strip)
                    j_face = (
                        (1.0 / 3.0) * (f_area / t_eff) * (t_eff ** 3)
                        if t_eff > 1e-9
                        else 0.0
                    )
                    j_total += j_face
                    face_torsion_records.append(("open", j_face, 0.0, t_eff, f_r_max))
                else:
                    face_kinds.append("solid")
                    f_i_p = (
                        float(f_props.MatrixOfInertia().Value(1, 1))
                        + float(f_props.MatrixOfInertia().Value(2, 2))
                        + float(f_props.MatrixOfInertia().Value(3, 3))
                    ) * 0.5
                    j_face = (
                        (f_area ** 4) / (4.0 * (math.pi ** 2) * f_i_p)
                        if f_i_p > 1e-12
                        else 0.0
                    )
                    j_total += j_face
                    face_torsion_records.append(("solid", j_face, 0.0, 0.0, f_r_max))

            if f_lig is not None and (station_min_lig is None or f_lig < station_min_lig):
                station_min_lig = f_lig

        if not all_boundary_pts:
            continue

        c_u = max(abs(pu - uc) for pu, _pv in all_boundary_pts)
        c_v = max(abs(pv - vc) for _pu, pv in all_boundary_pts)
        # Bending about neutral axis e_min (I_min) stresses fibers perpendicular to e_min (along e_max)
        c_for_imin = max(
            abs((pu - uc) * e_max_2d[0] + (pv - vc) * e_max_2d[1])
            for pu, pv in all_boundary_pts
        )
        c_for_imax = max(
            abs((pu - uc) * e_min_2d[0] + (pv - vc) * e_min_2d[1])
            for pu, pv in all_boundary_pts
        )

        z_u = (i_uu / c_v) if c_v > 1e-9 else 0.0
        z_v = (i_vv / c_u) if c_u > 1e-9 else 0.0
        z_imin = (i_min / c_for_imin) if c_for_imin > 1e-9 else 0.0
        z_imax = (i_max / c_for_imax) if c_for_imax > 1e-9 else 0.0
        z_min = min(z_imin, z_imax)

        if "open" in face_kinds:
            torsion_kind = "open"
            has_open = True
        elif face_kinds and all(k == "closed" for k in face_kinds):
            torsion_kind = "closed"
        elif "closed" in face_kinds or "closed_thick" in face_kinds:
            torsion_kind = "closed_thick"
        else:
            torsion_kind = "solid"

        sigma_nom: float | None = None
        if force_n is not None or moment_nmm is not None:
            sigma_val = 0.0
            if force_n is not None:
                sigma_val += force_n / area
            if moment_nmm is not None:
                sigma_val += (moment_nmm / z_min) if z_min > 1e-12 else float("inf")
            sigma_nom = sigma_val
            if max_sigma is None or sigma_val > max_sigma:
                max_sigma = sigma_val

        tau_tor: float | None = None
        if torque_nmm is not None:
            if j_total > 1e-12 and face_torsion_records:
                # Compatible-twist torque sharing: T_i = T * J_i / sum(J_k), tau = max(tau_i).
                face_taus: list[float] = []
                for fk, j_i, two_am_t_i, t_eff_i, r_max_i in face_torsion_records:
                    t_share = torque_nmm * (j_i / j_total)
                    if fk == "closed" and two_am_t_i > 1e-12:
                        face_taus.append(t_share / two_am_t_i)
                    elif fk == "open" and j_i > 1e-12:
                        face_taus.append(t_share * t_eff_i / j_i)
                    elif j_i > 1e-12:
                        face_taus.append(t_share * r_max_i / j_i)
                    else:
                        face_taus.append(float("inf"))
                tau_val = max(face_taus)
            else:
                tau_val = float("inf")
            tau_tor = tau_val
            if max_tau is None or tau_val > max_tau:
                max_tau = tau_val

        st_reasons: list[str] = []
        if station_min_lig is not None and station_min_lig < min_ligament_mm - 1e-6:
            st_reasons.append(
                f"ligament {station_min_lig:.3f}mm < {min_ligament_mm:.3f}mm"
            )
        if sigma_nom is not None and sigma_nom > sigma_allow + 1e-6:
            st_reasons.append(
                f"nominal stress {sigma_nom:.3f}MPa > {sigma_allow:.3f}MPa"
            )
        if tau_tor is not None and tau_tor > tau_allow + 1e-6:
            st_reasons.append(
                f"torsion shear {tau_tor:.3f}MPa > {tau_allow:.3f}MPa"
            )

        st_ok = len(st_reasons) == 0
        if not st_ok:
            failed_count += 1

        station_results.append({
            "s_mm": round(s, 4),
            "area_mm2": round(area, 4),
            "centroid_uv": [round(uc, 4), round(vc, 4)],
            "centroid_xyz": _pt_dict(com),
            "i_uu_mm4": round(i_uu, 4),
            "i_vv_mm4": round(i_vv, 4),
            "i_uv_mm4": round(i_uv, 4),
            "i_max_mm4": round(i_max, 4),
            "i_min_mm4": round(i_min, 4),
            "principal_angle_deg": round(math.degrees(theta), 3),
            "c_u_mm": round(c_u, 4),
            "c_v_mm": round(c_v, 4),
            "z_u_mm3": round(z_u, 4),
            "z_v_mm3": round(z_v, 4),
            "z_min_mm3": round(z_min, 4),
            "min_ligament_mm": round(station_min_lig, 4) if station_min_lig is not None else None,
            "torsion_kind": torsion_kind,
            "enclosed_mean_area_mm2": round(closed_am_total, 4) if closed_am_total > 0 else None,
            "min_loop_wall_mm": round(closed_t_min, 4) if closed_t_min is not None else None,
            "torsion_2_am_t_mm3": round(closed_2_am_t_total, 4) if closed_2_am_t_total > 0 else None,
            "torsion_j_mm4": round(j_total, 4) if j_total > 0 else None,
            "nominal_stress_mpa": round(sigma_nom, 4) if (sigma_nom is not None and math.isfinite(sigma_nom)) else None,
            "torsion_shear_mpa": round(tau_tor, 4) if (tau_tor is not None and math.isfinite(tau_tor)) else None,
            "face_count": len(sec_faces),
            "ok": st_ok,
            "reasons": st_reasons,
        })

    worst_area = min(station_results, key=lambda r: r["area_mm2"]) if station_results else None
    worst_z_min = min(station_results, key=lambda r: r["z_min_mm3"]) if station_results else None
    lig_stations = [r for r in station_results if r["min_ligament_mm"] is not None]
    worst_ligament = (
        min(lig_stations, key=lambda r: r["min_ligament_mm"]) if lig_stations else None
    )

    overall_ok = bool(station_results) and failed_count == 0
    return {
        "ok": overall_ok,
        "axis": [round(n_vec[0], 6), round(n_vec[1], 6), round(n_vec[2], 6)],
        "process": proc,
        "sigma_dir_mpa": round(sigma_dir, 4),
        "sigma_allow_mpa": round(sigma_allow, 4),
        "tau_allow_mpa": round(tau_allow, 4),
        "min_ligament_limit_mm": round(min_ligament_mm, 4),
        "station_count": len(station_results),
        "failed_station_count": failed_count,
        "has_open_slit_sections": has_open,
        "worst_area": worst_area,
        "worst_z_min": worst_z_min,
        "worst_ligament": worst_ligament,
        "max_nominal_stress_mpa": (
            round(max_sigma, 4) if (max_sigma is not None and math.isfinite(max_sigma)) else None
        ),
        "max_torsion_shear_mpa": (
            round(max_tau, 4) if (max_tau is not None and math.isfinite(max_tau)) else None
        ),
        "stations": station_results,
    }


# --------------------------------------------------------------------------
# SC2 — Sharp internal-corner & concave fillet r/t audit
# --------------------------------------------------------------------------

def _edge_face_frame(
    occ_edge: Any,
    occ_face: Any,
    frac: float = 0.5,
) -> tuple[
    tuple[float, float, float],
    tuple[float, float, float],
    tuple[float, float, float],
    tuple[float, float, float] | None,
    tuple[float, float],
    tuple[float, float] | None,
]:
    """Evaluate point, edge tangent, outward face normal, inward face tangent, UV, and UV step."""
    from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Curve2d, BRepAdaptor_Surface
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.BRepGProp import BRepGProp_Face
    from OCP.gp import gp_Pnt, gp_Pnt2d, gp_Vec
    from OCP.TopAbs import TopAbs_IN

    c3d = BRepAdaptor_Curve(occ_edge)
    t3 = c3d.FirstParameter() + (c3d.LastParameter() - c3d.FirstParameter()) * frac
    p3 = gp_Pnt()
    v3 = gp_Vec()
    c3d.D1(t3, p3, v3)
    t_edge_raw = (v3.X(), v3.Y(), v3.Z())
    t_len = _vlen(t_edge_raw)
    t_edge = _vscale(t_edge_raw, 1.0 / t_len) if t_len > 1e-12 else (0.0, 0.0, 0.0)

    c2d = BRepAdaptor_Curve2d(occ_edge, occ_face)
    t2 = c2d.FirstParameter() + (c2d.LastParameter() - c2d.FirstParameter()) * frac
    uv = c2d.Value(t2)
    u, v = float(uv.X()), float(uv.Y())

    pf = gp_Pnt()
    nf = gp_Vec()
    BRepGProp_Face(occ_face).Normal(u, v, pf, nf)
    n_raw = (nf.X(), nf.Y(), nf.Z())
    n_len = _vlen(n_raw)
    n_out = _vscale(n_raw, 1.0 / n_len) if n_len > 1e-12 else (0.0, 0.0, 0.0)
    pt_out = (float(pf.X()), float(pf.Y()), float(pf.Z()))

    v_a_raw = _vcross(n_out, t_edge)
    v_a_len = _vlen(v_a_raw)
    if v_a_len <= 1e-12:
        return pt_out, t_edge, n_out, None, (u, v), None
    v_a = _vscale(v_a_raw, 1.0 / v_a_len)

    surf = BRepAdaptor_Surface(occ_face)
    p_s = gp_Pnt()
    du_vec = gp_Vec()
    dv_vec = gp_Vec()
    surf.D1(u, v, p_s, du_vec, dv_vec)
    du3 = (float(du_vec.X()), float(du_vec.Y()), float(du_vec.Z()))
    dv3 = (float(dv_vec.X()), float(dv_vec.Y()), float(dv_vec.Z()))

    g11 = _vdot(du3, du3)
    g12 = _vdot(du3, dv3)
    g22 = _vdot(dv3, dv3)
    det = g11 * g22 - g12 * g12

    in_tang: tuple[float, float, float] | None = None
    uv_step: tuple[float, float] | None = None
    if abs(det) > 1e-18:
        r1 = _vdot(v_a, du3)
        r2 = _vdot(v_a, dv3)
        alpha = (g22 * r1 - g12 * r2) / det
        beta = (-g12 * r1 + g11 * r2) / det
        for eps in (0.02, 0.005, 0.001, 0.1):
            st_p = BRepClass_FaceClassifier(
                occ_face, gp_Pnt2d(u + eps * alpha, v + eps * beta), 1e-7
            ).State()
            st_m = BRepClass_FaceClassifier(
                occ_face, gp_Pnt2d(u - eps * alpha, v - eps * beta), 1e-7
            ).State()
            if st_p == TopAbs_IN and st_m != TopAbs_IN:
                in_tang = v_a
                uv_step = (alpha, beta)
                break
            if st_m == TopAbs_IN and st_p != TopAbs_IN:
                in_tang = (-v_a[0], -v_a[1], -v_a[2])
                uv_step = (-alpha, -beta)
                break

    return pt_out, t_edge, n_out, in_tang, (u, v), uv_step


def _measure_wall_from_adjacent_face(
    ray: Any,
    occ_face: Any,
    uv: tuple[float, float],
    uv_step: tuple[float, float] | None,
    p_edge: tuple[float, float, float],
    n_edge: tuple[float, float, float],
    in_tang: tuple[float, float, float],
    max_dist: float,
) -> float | None:
    """Measure local solid wall thickness via inward ray just offset into *occ_face*."""
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.BRepGProp import BRepGProp_Face
    from OCP.gp import gp_Dir, gp_Lin, gp_Pnt, gp_Pnt2d, gp_Vec
    from OCP.IntCurveSurface import IntCurveSurface_In, IntCurveSurface_Out
    from OCP.TopAbs import TopAbs_IN

    u, v = uv
    for delta in (0.1, 0.3, 0.6, 1.0, 0.03):
        if uv_step is not None:
            u_off = u + delta * uv_step[0]
            v_off = v + delta * uv_step[1]
            if (
                BRepClass_FaceClassifier(occ_face, gp_Pnt2d(u_off, v_off), 1e-7).State()
                != TopAbs_IN
            ):
                continue
            pt_gp = gp_Pnt()
            n_gp = gp_Vec()
            BRepGProp_Face(occ_face).Normal(u_off, v_off, pt_gp, n_gp)
            n_raw = (n_gp.X(), n_gp.Y(), n_gp.Z())
            n_len = _vlen(n_raw)
            if n_len <= 1e-12:
                continue
            pt = (float(pt_gp.X()), float(pt_gp.Y()), float(pt_gp.Z()))
            n_loc = _vscale(n_raw, 1.0 / n_len)
        else:
            pt = _vadd(p_edge, _vscale(in_tang, delta))
            n_loc = n_edge

        ray.Perform(
            gp_Lin(gp_Pnt(*pt), gp_Dir(-n_loc[0], -n_loc[1], -n_loc[2])),
            -0.05,
            max_dist,
        )
        pts = [
            (float(ray.WParameter(k)), ray.Transition(k))
            for k in range(1, ray.NbPnt() + 1)
        ]
        ins = [w for w, tr in pts if tr == IntCurveSurface_In and abs(w) <= 0.05]
        if not ins:
            continue
        t_in = min(ins, key=abs)
        outs = [w for w, tr in pts if tr == IntCurveSurface_Out and w > t_in + 1e-4]
        if outs:
            return min(outs) - t_in
    return None


def _is_downward_chamfer_face(
    occ_face: Any,
    edge_len: float,
    bed_z: float,
) -> bool:
    """True if *occ_face* is a small downward-facing planar chamfer strip (OH2/B2)."""
    from vibe_cading.tools.dfam_check import (
        _face_area_and_center,
        _face_geom_type,
        _face_normal,
        _occ_bbox,
    )

    gt, _adaptor = _face_geom_type(occ_face)
    if gt != "PLANE":
        return False
    nz = _face_normal(occ_face)[2]
    # Self-supporting downward bevel only (30–45 deg from vertical, never > 45 deg overhang)
    max_chamfer_nz = -(math.sin(math.radians(45.0)) + 1e-3)
    if not (max_chamfer_nz <= nz <= -(0.5 - 1e-3)):
        return False
    area, _center = _face_area_and_center(occ_face)
    _xmin, _ymin, zmin, _xmax, _ymax, zmax = _occ_bbox(occ_face)
    z_span = zmax - zmin
    strip_width = area / max(edge_len, 1e-6)
    # Narrow chamfer strip (<= 1.5 mm leg / <= 2.2 mm slant width)
    return z_span <= 1.5 + 1e-3 and strip_width <= 2.2 + 1e-3 and zmin >= bed_z - 1e-3


def check_concave_edges(
    shape_or_wp: Any,
    *,
    min_r_over_t: float = 0.25,
    min_edge_length_mm: float = 0.5,
    exclude_downward_chamfers: bool = True,
    bed_z: float = 0.0,
    max_reported: int = 50,
) -> dict[str, Any]:
    """SC2 concave (re-entrant) sharp-edge & fillet ``r / t`` stress-riser audit."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepGProp import BRepGProp, BRepGProp_Face
    from OCP.BRepTools import BRepTools
    from OCP.gp import gp_Pnt, gp_Vec
    from OCP.GProp import GProp_GProps
    from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCP.TopExp import TopExp, TopExp_Explorer
    from OCP.TopoDS import TopoDS
    from OCP.TopTools import TopTools_IndexedDataMapOfShapeListOfShape

    from vibe_cading.tools.dfam_check import (
        _face_geom_type,
        _iter_faces,
        _pt_dict,
        exact_bbox,
    )
    from vibe_cading.tools.hole_finder import (
        _coaxial,
        _cyl_face_is_hole,
        _group_angular_span_deg,
    )
    from vibe_cading.tools.step_primitives import as_solid

    min_r_over_t = _require_pos_float("min_r_over_t", min_r_over_t)
    min_edge_length_mm = _require_nonneg_float("min_edge_length_mm", min_edge_length_mm)
    _require_finite_float("bed_z", bed_z)
    if isinstance(max_reported, bool) or not isinstance(max_reported, int) or max_reported < 0:
        raise ValueError(f"max_reported must be an integer >= 0, got {max_reported!r}")

    solid = as_solid(shape_or_wp, label="shape")
    occ_solid = solid.to_ocp()
    xmin, ymin, zmin, xmax, ymax, zmax = exact_bbox(solid)
    bbox_diag = math.sqrt(
        (xmax - xmin) ** 2 + (ymax - ymin) ** 2 + (zmax - zmin) ** 2
    )
    max_ray_dist = max(bbox_diag + 5.0, 50.0)
    fallback_t = min(
        span for span in (xmax - xmin, ymax - ymin, zmax - zmin) if span > 1e-6
    )

    ef_map = TopTools_IndexedDataMapOfShapeListOfShape()
    TopExp.MapShapesAndAncestors_s(occ_solid, TopAbs_EDGE, TopAbs_FACE, ef_map)
    ray = IntCurvesFace_ShapeIntersector()
    ray.Load(occ_solid, 1e-6)

    findings: list[dict[str, Any]] = []
    excluded_chamfers: list[dict[str, Any]] = []
    sharp_count = 0

    # (a) Sharp concave edges (r = 0.0)
    for i in range(1, ef_map.Extent() + 1):
        edge = TopoDS.Edge_s(ef_map.FindKey(i))
        if BRep_Tool.Degenerated_s(edge):
            continue
        lprops = GProp_GProps()
        BRepGProp.LinearProperties_s(edge, lprops)
        edge_len = float(lprops.Mass())
        if edge_len < min_edge_length_mm - 1e-9:
            continue

        adj_faces: list[Any] = []
        for f_sh in ef_map.FindFromIndex(i):
            ff = TopoDS.Face_s(f_sh)
            if not any(ff.IsSame(prev) for prev in adj_faces):
                adj_faces.append(ff)
        if len(adj_faces) != 2:
            continue

        f1, f2 = adj_faces
        p1, _te1, n1, in1, uv1, step1 = _edge_face_frame(edge, f1, frac=0.5)
        p2, _te2, n2, in2, uv2, step2 = _edge_face_frame(edge, f2, frac=0.5)
        if in1 is None or in2 is None:
            continue

        concavity = _vdot(n2, in1)
        # concavity = sin(void_angle) drops below 0.05 both near flat (180 deg, n1.n2 ~ +1)
        # AND for ultra-sharp re-entrant cracks / V-notches (void_angle < ~2.87 deg, n1.n2 ~ -1).
        # Keep strictly concave acute-void edges (n1.n2 < 0) down to 1e-4 so razor cracks are flagged.
        if concavity <= 0.05 and not (concavity > 1e-4 and _vdot(n1, n2) < 0.0):
            continue

        if exclude_downward_chamfers:
            c1 = _is_downward_chamfer_face(f1, edge_len, bed_z)
            c2 = _is_downward_chamfer_face(f2, edge_len, bed_z)
            # Exclude only single-bevel obtuse overhang transitions (n1.n2 in [0.50, 0.866]);
            # never suppress sharp downward V-grooves where two bevel faces meet (c1 == c2).
            if (c1 != c2) and _vdot(n1, n2) > 0.4:
                excluded_chamfers.append({
                    "point": _pt_dict(p1),
                    "length_mm": round(edge_len, 4),
                })
                continue

        # Measure local governing wall thickness from adjacent faces
        ts: list[float] = []
        for frac in (0.5, 0.25, 0.75):
            if frac == 0.5:
                frames = ((f1, p1, n1, in1, uv1, step1), (f2, p2, n2, in2, uv2, step2))
            else:
                fa = _edge_face_frame(edge, f1, frac=frac)
                fb = _edge_face_frame(edge, f2, frac=frac)
                frames = (
                    (f1, fa[0], fa[2], fa[3], fa[4], fa[5]),
                    (f2, fb[0], fb[2], fb[3], fb[4], fb[5]),
                )
            for ff, pe, nf, inf, uvf, stf in frames:
                if inf is None:
                    continue
                t_val = _measure_wall_from_adjacent_face(
                    ray, ff, uvf, stf, pe, nf, inf, max_ray_dist
                )
                if t_val is not None and t_val > 1e-4:
                    ts.append(t_val)
            if len(ts) >= 2:
                break

        t_local = min(ts) if ts else fallback_t
        t_source = "ray" if ts else "bbox_fallback"
        sharp_count += 1
        findings.append({
            "kind": "sharp_concave_edge",
            "radius_mm": 0.0,
            "local_thickness_mm": round(t_local, 4),
            "thickness_source": t_source,
            "r_over_t": 0.0,
            "length_mm": round(edge_len, 4),
            "concavity_sin": round(concavity, 4),
            "point": _pt_dict(p1),
            "ok": False,
        })

    # (b) Concave cylindrical & toroidal fillet blends (r > 0.0)
    # Pre-group coaxial concave cylindrical faces with overlapping axial span so round holes
    # split into >=3 seam arcs (each < 175 deg) are recognized as holes, not fillets.
    concave_cyl_entries: list[dict[str, Any]] = []
    for face in _iter_faces(occ_solid):
        gt_c, ad_c = _face_geom_type(face)
        if gt_c != "CYLINDER":
            continue
        cyl_c = ad_c.Cylinder()
        if not _cyl_face_is_hole(face, cyl_c.Location(), cyl_c.Axis().Direction()):
            continue
        d_dir = cyl_c.Axis().Direction()
        concave_cyl_entries.append({
            "occ_face": face,
            "loc": cyl_c.Location(),
            "dir": d_dir,
            "ax_v": (float(d_dir.X()), float(d_dir.Y()), float(d_dir.Z())),
            "radius": float(cyl_c.Radius()),
        })

    cyl_groups: list[list[dict[str, Any]]] = []
    for ce in concave_cyl_entries:
        placed = False
        for grp in cyl_groups:
            g0 = grp[0]
            if abs(ce["radius"] - g0["radius"]) > 0.05:
                continue
            if not _coaxial(ce["loc"], ce["dir"], g0["loc"], g0["dir"]):
                continue
            g_bounds = _face_axial_bounds([x["occ_face"] for x in grp], g0["ax_v"])
            ce_bounds = _face_axial_bounds([ce["occ_face"]], g0["ax_v"])
            if g_bounds is not None and ce_bounds is not None:
                if min(g_bounds[1], ce_bounds[1]) <= max(g_bounds[0], ce_bounds[0]) + 1e-4:
                    continue
            grp.append(ce)
            placed = True
            break
        if not placed:
            cyl_groups.append([ce])

    full_hole_faces: list[Any] = []
    for grp in cyl_groups:
        g0 = grp[0]
        if _group_angular_span_deg(grp, g0["loc"], g0["dir"]) >= 175.0:
            for ce in grp:
                full_hole_faces.append(ce["occ_face"])

    for face in _iter_faces(occ_solid):
        gt, adaptor = _face_geom_type(face)
        radius_mm: float | None = None
        feat_len = 0.0
        center_pt: tuple[float, float, float] | None = None
        blend_kind = ""

        if gt == "CYLINDER":
            cyl = adaptor.Cylinder()
            if not _cyl_face_is_hole(face, cyl.Location(), cyl.Axis().Direction()):
                continue
            if any(face.IsSame(hf) for hf in full_hole_faces):
                continue
            u0, u1, v0, v1 = BRepTools.UVBounds_s(face)
            arc_deg = math.degrees(abs(u1 - u0))
            if arc_deg >= 175.0:
                continue
            feat_len = abs(v1 - v0)
            if feat_len < min_edge_length_mm - 1e-9:
                continue
            radius_mm = float(cyl.Radius())
            pt_gp = gp_Pnt()
            n_gp = gp_Vec()
            BRepGProp_Face(face).Normal(0.5 * (u0 + u1), 0.5 * (v0 + v1), pt_gp, n_gp)
            center_pt = (float(pt_gp.X()), float(pt_gp.Y()), float(pt_gp.Z()))
            blend_kind = "concave_cylindrical_fillet"

        elif gt == "TORUS":
            torus = adaptor.Torus()
            u0, u1, v0, v1 = BRepTools.UVBounds_s(face)
            minor_arc_deg = math.degrees(abs(v1 - v0))
            if minor_arc_deg >= 175.0:
                continue
            pt_gp = gp_Pnt()
            n_gp = gp_Vec()
            BRepGProp_Face(face).Normal(0.5 * (u0 + u1), 0.5 * (v0 + v1), pt_gp, n_gp)
            pt = (float(pt_gp.X()), float(pt_gp.Y()), float(pt_gp.Z()))
            n_vec_t = (float(n_gp.X()), float(n_gp.Y()), float(n_gp.Z()))

            c_loc = torus.Location()
            c_tor = (float(c_loc.X()), float(c_loc.Y()), float(c_loc.Z()))
            z_dir = torus.Axis().Direction()
            z_tor = (float(z_dir.X()), float(z_dir.Y()), float(z_dir.Z()))
            d_c = _vsub(pt, c_tor)
            d_rad = _vsub(d_c, _vscale(z_tor, _vdot(d_c, z_tor)))
            d_rad_len = _vlen(d_rad)
            if d_rad_len <= 1e-9:
                continue
            c_minor = _vadd(c_tor, _vscale(d_rad, torus.MajorRadius() / d_rad_len))
            v_minor = _vsub(pt, c_minor)
            if _vdot(n_vec_t, v_minor) >= 0.0:
                continue  # Convex outer toroidal blend
            feat_len = abs(u1 - u0) * float(torus.MajorRadius())
            if feat_len < min_edge_length_mm - 1e-9:
                continue
            radius_mm = float(torus.MinorRadius())
            center_pt = pt
            blend_kind = "concave_toroidal_fillet"
        else:
            continue

        # Probe local wall thickness on adjacent faces across tangent longitudinal edges
        ts = []
        has_tangent_neighbor = False
        e_exp = TopExp_Explorer(face, TopAbs_EDGE)
        while e_exp.More():
            ed = TopoDS.Edge_s(e_exp.Current())
            e_exp.Next()
            if BRep_Tool.Degenerated_s(ed):
                continue
            idx = ef_map.FindIndex(ed)
            if idx == 0:
                continue
            neighbors = [
                TopoDS.Face_s(x)
                for x in ef_map.FindFromIndex(idx)
                if not TopoDS.Face_s(x).IsSame(face)
            ]
            if len(neighbors) != 1:
                continue
            af = neighbors[0]
            _pf, _tf, n_f, _inf, _uvf, _stf = _edge_face_frame(ed, face, frac=0.5)
            pa, _ta, n_a, in_a, uv_a, st_a = _edge_face_frame(ed, af, frac=0.5)
            if in_a is None:
                continue
            if abs(_vdot(n_f, in_a)) > 0.15 or _vdot(n_f, n_a) <= 0.0:
                continue  # End-cap edge or non-tangent seam, not tangent blend boundary
            has_tangent_neighbor = True
            t_val = _measure_wall_from_adjacent_face(
                ray, af, uv_a, st_a, pa, n_a, in_a, max_ray_dist
            )
            if t_val is not None and t_val > 1e-4:
                ts.append(t_val)

        if not has_tangent_neighbor:
            continue

        t_local = min(ts) if ts else fallback_t
        t_source = "ray" if ts else "bbox_fallback"
        r_over_t = radius_mm / t_local if t_local > 1e-9 else 0.0
        ok_feat = r_over_t >= min_r_over_t - 1e-6
        findings.append({
            "kind": blend_kind,
            "radius_mm": round(radius_mm, 4),
            "local_thickness_mm": round(t_local, 4),
            "thickness_source": t_source,
            "r_over_t": round(r_over_t, 4),
            "length_mm": round(feat_len, 4),
            "point": _pt_dict(center_pt),
            "ok": ok_feat,
        })

    findings.sort(key=lambda item: (item["r_over_t"], item["radius_mm"], -item["length_mm"]))
    flagged = [f for f in findings if not f["ok"]]
    return {
        "ok": len(flagged) == 0,
        "min_r_over_t": min_r_over_t,
        "concave_count": len(findings),
        "sharp_concave_count": sharp_count,
        "flagged_count": len(flagged),
        "excluded_chamfer_count": len(excluded_chamfers),
        "excluded_chamfers": excluded_chamfers[:max_reported],
        "worst_r_over_t": findings[0]["r_over_t"] if findings else None,
        "flagged": flagged[:max_reported],
        "all_concave": findings[:max_reported],
    }


# --------------------------------------------------------------------------
# SC3 — Cantilever deflection & peak bending strain
# --------------------------------------------------------------------------

def _measure_root_thickness(
    shape_or_wp: Any,
    root_point: tuple[float, float, float],
    bend_normal: tuple[float, float, float],
) -> float | None:
    """Measure built thickness through *root_point* along ``±bend_normal`` via B-Rep rays."""
    from OCP.gp import gp_Dir, gp_Lin, gp_Pnt
    from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
    from OCP.IntCurveSurface import IntCurveSurface_In, IntCurveSurface_Out

    from vibe_cading.tools.dfam_check import exact_bbox
    from vibe_cading.tools.step_primitives import as_solid

    solid = as_solid(shape_or_wp, label="shape")
    xmin, ymin, zmin, xmax, ymax, zmax = exact_bbox(solid)
    span = math.sqrt((xmax - xmin) ** 2 + (ymax - ymin) ** 2 + (zmax - zmin) ** 2) + 10.0

    bn = _normalize_vec3("bend_normal", bend_normal)
    rp = (
        _require_finite_float("root_point[0]", root_point[0]),
        _require_finite_float("root_point[1]", root_point[1]),
        _require_finite_float("root_point[2]", root_point[2]),
    )

    ray = IntCurvesFace_ShapeIntersector()
    ray.Load(solid.to_ocp(), 1e-6)
    ray.Perform(gp_Lin(gp_Pnt(*rp), gp_Dir(*bn)), -span, span)
    hits = sorted(
        (
            (float(ray.WParameter(k)), ray.Transition(k))
            for k in range(1, ray.NbPnt() + 1)
        ),
        key=lambda item: item[0],
    )

    intervals: list[tuple[float, float]] = []
    cur_in: float | None = None
    for w, tr in hits:
        if tr == IntCurveSurface_In:
            if cur_in is None:
                cur_in = w
        elif tr == IntCurveSurface_Out:
            if cur_in is not None and w > cur_in + 1e-5:
                intervals.append((cur_in, w))
                cur_in = None

    if not intervals:
        return None
    # Require root_point (w = 0) to lie inside or on the boundary of a solid interval
    for w0, w1 in intervals:
        if w0 - 1e-2 <= 0.0 <= w1 + 1e-2:
            return w1 - w0
    return None


def check_cantilever_strain(
    *,
    length_mm: float,
    thickness_mm: float,
    deflection_mm: float,
    width_mm: float = 10.0,
    profile: str = "uniform",
    arm_axis: tuple[float, float, float] = (1.0, 0.0, 0.0),
    E_xy: float = 2800.0,
    eps_allow: float = 0.015,
    safety_factor: float = 2.0,
    process: str = "fdm",
    shape_or_wp: Any = None,
    root_point: tuple[float, float, float] | None = None,
    bend_normal: tuple[float, float, float] | None = None,
) -> dict[str, Any]:
    """SC3 analytical cantilever peak-strain, print-orientation, and B-Rep root check."""
    length_mm = _require_pos_float("length_mm", length_mm)
    thickness_mm = _require_pos_float("thickness_mm", thickness_mm)
    deflection_mm = _require_pos_float("deflection_mm", deflection_mm)
    width_mm = _require_pos_float("width_mm", width_mm)
    E_xy = _require_pos_float("E_xy", E_xy)
    eps_allow = _require_pos_float("eps_allow", eps_allow)
    safety_factor = _require_pos_float("safety_factor", safety_factor)
    proc = _require_process(process)

    if not isinstance(profile, str) or profile not in _CANTILEVER_PROFILES:
        raise ValueError(
            f"profile must be one of {sorted(_CANTILEVER_PROFILES)}, got {profile!r}"
        )
    u_arm = _normalize_vec3("arm_axis", arm_axis)

    geo_args = (shape_or_wp is not None, root_point is not None, bend_normal is not None)
    if any(geo_args) and not all(geo_args):
        raise ValueError(
            "shape_or_wp, root_point, and bend_normal must all be supplied together"
        )

    strain_coeff, force_coeff = _CANTILEVER_PROFILES[profile]
    t_measured: float | None = None
    root_thinned = False
    if shape_or_wp is not None and root_point is not None and bend_normal is not None:
        t_measured = _measure_root_thickness(shape_or_wp, root_point, bend_normal)
        if t_measured is None or t_measured < thickness_mm - 0.05:
            root_thinned = True

    eps_nom = strain_coeff * thickness_mm * deflection_mm / (length_mm ** 2)
    eps_meas = (
        strain_coeff * t_measured * deflection_mm / (length_mm ** 2)
        if t_measured is not None
        else None
    )
    # Evaluate peak strain against nominal and (if thicker) measured root
    eps_max = max(eps_nom, eps_meas) if eps_meas is not None else eps_nom
    t_for_force = t_measured if t_measured is not None else thickness_mm
    tip_force_n = (
        force_coeff
        * (width_mm * E_xy * (t_for_force ** 3) * deflection_mm)
        / (4.0 * (length_mm ** 3))
    )

    y_over_l = deflection_mm / length_mm
    angle_from_z_deg = math.degrees(math.acos(min(1.0, abs(u_arm[2]))))

    strain_ok = (eps_max * safety_factor) <= eps_allow + 1e-9
    orientation_ok = (proc != "fdm") or (angle_from_z_deg >= 45.0 - 1e-6)
    eff_sf = (eps_allow / eps_max) if eps_max > 0.0 else float("inf")

    reasons: list[str] = []
    if not strain_ok:
        reasons.append(
            f"eps_max*SF={eps_max * safety_factor:.5f} > eps_allow={eps_allow:.5f}"
        )
    if not orientation_ok:
        reasons.append(
            f"FDM arm angle from +Z is {angle_from_z_deg:.1f} deg (< 45.0 deg)"
        )
    if root_thinned:
        if t_measured is None:
            reasons.append("no solid material found at root_point along bend_normal")
        else:
            reasons.append(
                f"measured root thickness {t_measured:.3f}mm < nominal {thickness_mm:.3f}mm"
            )

    return {
        "ok": strain_ok and orientation_ok and not root_thinned,
        "profile": profile,
        "process": proc,
        "length_mm": round(length_mm, 4),
        "width_mm": round(width_mm, 4),
        "thickness_mm": round(thickness_mm, 4),
        "thickness_measured_mm": round(t_measured, 4) if t_measured is not None else None,
        "root_thinned": root_thinned,
        "deflection_mm": round(deflection_mm, 4),
        "y_over_L": round(y_over_l, 5),
        "nonlinear_warning": y_over_l > 0.1,
        "strain_coeff": strain_coeff,
        "eps_max": round(eps_max, 6),
        "eps_max_nominal": round(eps_nom, 6),
        "eps_max_measured": round(eps_meas, 6) if eps_meas is not None else None,
        "eps_allow": round(eps_allow, 6),
        "safety_factor": round(safety_factor, 4),
        "effective_safety_factor": round(eff_sf, 4) if math.isfinite(eff_sf) else None,
        "tip_force_n": round(tip_force_n, 4),
        "angle_from_z_deg": round(angle_from_z_deg, 3),
        "strain_ok": strain_ok,
        "orientation_ok": orientation_ok,
        "reasons": reasons,
    }


# --------------------------------------------------------------------------
# SC4 — Fastener edge distance, teardrop apexes, hex pockets, pitch & bosses
# --------------------------------------------------------------------------

def _axis_perp_distance(
    c1: tuple[float, float, float],
    c2: tuple[float, float, float],
    ax: tuple[float, float, float],
) -> float:
    d = _vsub(c2, c1)
    perp = _vsub(d, _vscale(ax, _vdot(d, ax)))
    return _vlen(perp)


def _face_axial_bounds(
    faces: Sequence[Any],
    axis: tuple[float, float, float],
) -> tuple[float, float] | None:
    """Compute exact ``(s_lo, s_hi)`` projection of *faces* onto *axis* from vertices & edges."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_VERTEX
    from OCP.TopExp import TopExp
    from OCP.TopoDS import TopoDS
    from OCP.TopTools import TopTools_IndexedMapOfShape

    s_vals: list[float] = []
    for face in faces:
        vmap = TopTools_IndexedMapOfShape()
        TopExp.MapShapes_s(face, TopAbs_VERTEX, vmap)
        for i in range(1, vmap.Extent() + 1):
            p = BRep_Tool.Pnt_s(TopoDS.Vertex_s(vmap.FindKey(i)))
            s_vals.append(_vdot((float(p.X()), float(p.Y()), float(p.Z())), axis))

        emap = TopTools_IndexedMapOfShape()
        TopExp.MapShapes_s(face, TopAbs_EDGE, emap)
        for i in range(1, emap.Extent() + 1):
            ed = TopoDS.Edge_s(emap.FindKey(i))
            if BRep_Tool.Degenerated_s(ed):
                continue
            cad = BRepAdaptor_Curve(ed)
            t0, t1 = cad.FirstParameter(), cad.LastParameter()
            for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
                p = cad.Value(t0 + (t1 - t0) * frac)
                s_vals.append(_vdot((float(p.X()), float(p.Y()), float(p.Z())), axis))

    if not s_vals:
        return None
    return (min(s_vals), max(s_vals))


def _detect_teardrop_apex(
    hole_faces: list[Any],
    center: tuple[float, float, float],
    axis: tuple[float, float, float],
    radius: float,
    ef_map: Any,
) -> tuple[bool, tuple[float, float, float] | None, float | None, list[Any]]:
    """Detect converging teardrop roof planes meeting at a ridge edge above *hole_faces*."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    from vibe_cading.tools.dfam_check import _face_geom_type, _face_normal

    def _axial_edges(face: Any) -> list[tuple[Any, tuple[float, float, float]]]:
        out: list[tuple[Any, tuple[float, float, float]]] = []
        exp = TopExp_Explorer(face, TopAbs_EDGE)
        while exp.More():
            ed = TopoDS.Edge_s(exp.Current())
            exp.Next()
            if BRep_Tool.Degenerated_s(ed):
                continue
            cad = BRepAdaptor_Curve(ed)
            p0 = cad.Value(cad.FirstParameter())
            p1 = cad.Value(cad.LastParameter())
            ev = (p1.X() - p0.X(), p1.Y() - p0.Y(), p1.Z() - p0.Z())
            elen = _vlen(ev)
            if elen < 1e-4 or abs(_vdot(_vscale(ev, 1.0 / elen), axis)) < 0.95:
                continue
            pm = (
                0.5 * (p0.X() + p1.X()),
                0.5 * (p0.Y() + p1.Y()),
                0.5 * (p0.Z() + p1.Z()),
            )
            out.append((ed, pm))
        return out

    # Collect planar faces touching the cylinder along an axial edge and perpendicular to axis
    candidates: list[tuple[Any, tuple[float, float, float], list[tuple[Any, tuple[float, float, float]]]]] = []
    for hf in hole_faces:
        for ed, _pm in _axial_edges(hf):
            idx = ef_map.FindIndex(ed)
            if idx == 0:
                continue
            for adj_sh in ef_map.FindFromIndex(idx):
                af = TopoDS.Face_s(adj_sh)
                if any(af.IsSame(prev) for prev in hole_faces) or any(
                    af.IsSame(prev[0]) for prev in candidates
                ):
                    continue
                if _face_geom_type(af)[0] != "PLANE":
                    continue
                an = _face_normal(af)
                if abs(_vdot(an, axis)) > 0.2:
                    continue
                candidates.append((af, an, _axial_edges(af)))

    if len(candidates) < 2:
        return False, None, None, []

    best_apex_r = 0.0
    best_apex_dir: tuple[float, float, float] | None = None
    best_roofs: list[Any] = []

    for i in range(len(candidates)):
        f1, n1, e1s = candidates[i]
        for j in range(i + 1, len(candidates)):
            f2, n2, e2s = candidates[j]
            # Reject opposing parallel walls (e.g. obround slots have dot(n1, n2) == -1.0)
            # and coplanar segments (dot(n1, n2) == +1.0).
            ndot = _vdot(n1, n2)
            if not (-0.75 < ndot < 0.98):
                continue

            # Case A: sharp apex ridge edge shared directly by f1 and f2
            for ed1, pm1 in e1s:
                if not any(ed1.IsSame(ed2) for ed2, _pm2 in e2s):
                    continue
                rel = _vsub(pm1, center)
                rad_vec = _vsub(rel, _vscale(axis, _vdot(rel, axis)))
                r_dist = _vlen(rad_vec)
                if not (radius * 1.05 < r_dist <= radius * 2.2):
                    continue
                adir = _vscale(rad_vec, 1.0 / r_dist)
                # Both roof plane outward normals must face inward (back toward bore)
                if _vdot(n1, adir) < -0.1 and _vdot(n2, adir) < -0.1:
                    if r_dist > best_apex_r:
                        best_apex_r = r_dist
                        best_apex_dir = adir
                        best_roofs = [f1, f2]

            # Case B: truncated flat-topped teardrop cap bridging f1 and f2
            for ed1, pm1 in e1s:
                idx1 = ef_map.FindIndex(ed1)
                if idx1 == 0:
                    continue
                for cap_sh in ef_map.FindFromIndex(idx1):
                    cap = TopoDS.Face_s(cap_sh)
                    if cap.IsSame(f1) or cap.IsSame(f2) or any(cap.IsSame(hf) for hf in hole_faces):
                        continue
                    if _face_geom_type(cap)[0] != "PLANE":
                        continue
                    if abs(_vdot(_face_normal(cap), axis)) > 0.2:
                        continue
                    for ed2, pm2 in e2s:
                        idx2 = ef_map.FindIndex(ed2)
                        if idx2 == 0:
                            continue
                        if not any(TopoDS.Face_s(s).IsSame(cap) for s in ef_map.FindFromIndex(idx2)):
                            continue
                        cap_width = _axis_perp_distance(pm1, pm2, axis)
                        if cap_width > 0.6 * radius:
                            continue
                        mid_cap = (
                            0.5 * (pm1[0] + pm2[0]),
                            0.5 * (pm1[1] + pm2[1]),
                            0.5 * (pm1[2] + pm2[2]),
                        )
                        rel = _vsub(mid_cap, center)
                        rad_vec = _vsub(rel, _vscale(axis, _vdot(rel, axis)))
                        r_dist = _vlen(rad_vec)
                        if not (radius * 1.05 < r_dist <= radius * 2.2):
                            continue
                        adir = _vscale(rad_vec, 1.0 / r_dist)
                        if _vdot(n1, adir) < -0.1 and _vdot(n2, adir) < -0.1:
                            if r_dist > best_apex_r:
                                best_apex_r = r_dist
                                best_apex_dir = adir
                                best_roofs = [f1, f2, cap]

    if best_apex_dir is None:
        return False, None, None, []
    return True, best_apex_dir, best_apex_r, best_roofs


def _detect_hex_pockets(
    occ_solid: Any,
    ef_map: Any,
) -> list[dict[str, Any]]:
    """Detect regular hexagonal internal pockets (hex-nut traps / sockets)."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.BRepTools import BRepTools, BRepTools_WireExplorer
    from OCP.GeomAbs import GeomAbs_Line
    from OCP.TopAbs import TopAbs_REVERSED, TopAbs_WIRE
    from OCP.TopExp import TopExp
    from OCP.TopoDS import TopoDS
    from OCP.TopTools import TopTools_IndexedMapOfShape

    from vibe_cading.tools.dfam_check import (
        _face_area_and_center,
        _face_geom_type,
        _face_normal,
        _iter_faces,
    )

    pockets: list[dict[str, Any]] = []
    for face in _iter_faces(occ_solid):
        if _face_geom_type(face)[0] != "PLANE":
            continue
        wmap = TopTools_IndexedMapOfShape()
        TopExp.MapShapes_s(face, TopAbs_WIRE, wmap)
        if wmap.Extent() < 2:
            continue
        outer_w = BRepTools.OuterWire_s(face)
        fn = _face_normal(face)

        for k in range(1, wmap.Extent() + 1):
            wire = TopoDS.Wire_s(wmap.FindKey(k))
            if wire.IsSame(outer_w):
                continue

            edges: list[Any] = []
            verts: list[tuple[float, float, float]] = []
            edge_dirs: list[tuple[float, float, float]] = []
            lengths: list[float] = []
            all_lines = True
            wexp = BRepTools_WireExplorer(wire, face)
            while wexp.More():
                ed = wexp.Current()
                wexp.Next()
                if BRep_Tool.Degenerated_s(ed):
                    continue
                cad = BRepAdaptor_Curve(ed)
                if cad.GetType() != GeomAbs_Line:
                    all_lines = False
                    break
                p0 = cad.Value(cad.FirstParameter())
                p1 = cad.Value(cad.LastParameter())
                v0 = (float(p0.X()), float(p0.Y()), float(p0.Z()))
                v1 = (float(p1.X()), float(p1.Y()), float(p1.Z()))
                if ed.Orientation() == TopAbs_REVERSED:
                    v0, v1 = v1, v0
                ev = _vsub(v1, v0)
                elen = _vlen(ev)
                if elen < 1e-4:
                    continue
                edges.append(ed)
                lengths.append(elen)
                verts.append(v0)
                edge_dirs.append(_vscale(ev, 1.0 / elen))

            if not all_lines or len(edges) != 6:
                continue
            if max(lengths) / max(min(lengths), 1e-9) > 1.20:
                continue
            # Require regular ~120 deg interior angles (60 deg exterior turn -> dot ≈ 0.5)
            if any(
                not (0.35 <= _vdot(edge_dirs[i], edge_dirs[(i + 1) % 6]) <= 0.65)
                for i in range(6)
            ):
                continue

            cx = sum(v[0] for v in verts) / 6.0
            cy = sum(v[1] for v in verts) / 6.0
            cz = sum(v[2] for v in verts) / 6.0
            center_face = (cx, cy, cz)
            radii = [_vlen(_vsub(v, center_face)) for v in verts]
            if max(radii) / max(min(radii), 1e-9) > 1.12:
                continue
            r_circum = max(radii)
            d_circum = 2.0 * r_circum
            if d_circum <= 0.5 or d_circum > 30.0:
                continue

            # Verify side faces are perpendicular planar walls facing inward (concave pocket)
            side_faces: list[Any] = []
            concave_walls = 0
            for ed in edges:
                idx = ef_map.FindIndex(ed)
                if idx == 0:
                    continue
                for adj_sh in ef_map.FindFromIndex(idx):
                    af = TopoDS.Face_s(adj_sh)
                    if af.IsSame(face):
                        continue
                    if _face_geom_type(af)[0] != "PLANE":
                        continue
                    an = _face_normal(af)
                    if abs(_vdot(an, fn)) > 0.1:
                        continue
                    _f_area, f_ctr = _face_area_and_center(af)
                    to_center = _vsub(center_face, f_ctr)
                    to_center_perp = _vsub(to_center, _vscale(fn, _vdot(to_center, fn)))
                    if _vdot(an, to_center_perp) > 0.5 * _vlen(to_center_perp):
                        concave_walls += 1
                        side_faces.append(af)

            if concave_walls < 6:
                continue

            bounds = _face_axial_bounds(side_faces, fn)
            if bounds is None:
                continue
            s_lo, s_hi = bounds
            depth = s_hi - s_lo
            if depth < 0.2:
                continue
            mid_s = 0.5 * (s_lo + s_hi)
            cur_s = _vdot(center_face, fn)
            center_3d = _vadd(center_face, _vscale(fn, mid_s - cur_s))

            # Deduplicate through-pockets observed from both entry faces
            is_dup = False
            for prev in pockets:
                if (
                    abs(_vdot(prev["axis"], fn)) > 0.99
                    and _axis_perp_distance(prev["center"], center_3d, fn) < 0.2
                ):
                    is_dup = True
                    break
            if is_dup:
                continue

            vertex_dirs = [
                _vscale(_vsub(v, center_face), 1.0 / max(_vlen(_vsub(v, center_face)), 1e-9))
                for v in verts
            ]
            pockets.append({
                "kind": "hex_pocket",
                "diameter": d_circum,
                "radius": r_circum,
                "depth": depth,
                "axis": fn,
                "center": center_3d,
                "s_lo": s_lo,
                "s_hi": s_hi,
                "faces": side_faces,
                "is_teardrop": False,
                "apex_dir": None,
                "apex_radius": None,
                "extra_dirs": vertex_dirs,
            })
    return pockets


def check_fastener_margins(
    shape_or_wp: Any,
    *,
    min_ligament_factor: float = 1.5,
    hard_min_ligament_factor: float = 1.0,
    min_pitch_factor: float = 3.0,
    min_boss_wall_ratio: float = 0.5,
    line_width: float = 0.45,
    min_hole_area: float = 0.1,
    min_arc_deg: float = 175.0,
) -> dict[str, Any]:
    """SC4 fastener edge-distance, teardrop-apex, hex-pocket, pitch, and boss-wall check."""
    from OCP.gp import gp_Dir, gp_Lin, gp_Pnt
    from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
    from OCP.IntCurveSurface import IntCurveSurface_In, IntCurveSurface_Out
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCP.TopExp import TopExp
    from OCP.TopTools import TopTools_IndexedDataMapOfShapeListOfShape

    from vibe_cading.tools.dfam_check import (
        _face_geom_type,
        _face_normal,
        _iter_faces,
        _pt_dict,
        exact_bbox,
    )
    from vibe_cading.tools.hole_finder import find_cylindrical_features_from_solid
    from vibe_cading.tools.step_primitives import as_solid

    min_ligament_factor = _require_pos_float("min_ligament_factor", min_ligament_factor)
    hard_min_ligament_factor = _require_pos_float(
        "hard_min_ligament_factor", hard_min_ligament_factor
    )
    min_pitch_factor = _require_pos_float("min_pitch_factor", min_pitch_factor)
    min_boss_wall_ratio = _require_pos_float("min_boss_wall_ratio", min_boss_wall_ratio)
    line_width = _require_pos_float("line_width", line_width)
    min_hole_area = _require_nonneg_float("min_hole_area", min_hole_area)
    min_arc_deg = _require_nonneg_float("min_arc_deg", min_arc_deg)

    solid = as_solid(shape_or_wp, label="shape")
    occ_solid = solid.to_ocp()
    all_faces = _iter_faces(occ_solid)
    xmin, ymin, zmin, xmax, ymax, zmax = exact_bbox(solid)
    max_ray_dist = (
        math.sqrt((xmax - xmin) ** 2 + (ymax - ymin) ** 2 + (zmax - zmin) ** 2) + 10.0
    )

    ef_map = TopTools_IndexedDataMapOfShapeListOfShape()
    TopExp.MapShapesAndAncestors_s(occ_solid, TopAbs_EDGE, TopAbs_FACE, ef_map)

    raw_features = find_cylindrical_features_from_solid(
        solid, min_area=min_hole_area, min_arc_deg=min_arc_deg
    )

    holes: list[dict[str, Any]] = []
    bosses: list[dict[str, Any]] = []

    for feat in raw_features:
        f_objs = [all_faces[idx] for idx in feat["face_indices"] if idx < len(all_faces)]
        ax_d = feat["axis"]
        feat_ax = _normalize_vec3("feature.axis", (ax_d["x"], ax_d["y"], ax_d["z"]))
        c_d = feat["center"]
        ax = feat_ax
        ctr = (float(c_d["x"]), float(c_d["y"]), float(c_d["z"]))

        # Prefer exact unrounded OCCT cylinder axis/location over hole_finder's 4-decimal
        # fields so radial rays on tilted bores never graze coplanar step/flange faces.
        if f_objs:
            gt0, ad0 = _face_geom_type(f_objs[0])
            if gt0 == "CYLINDER":
                cyl0 = ad0.Cylinder()
                d0 = cyl0.Axis().Direction()
                p0 = cyl0.Location()
                exact_ax = _normalize_vec3(
                    "feature.axis", (float(d0.X()), float(d0.Y()), float(d0.Z()))
                )
                if _vdot(exact_ax, feat_ax) < 0.0:
                    exact_ax = _vscale(exact_ax, -1.0)
                ax = exact_ax
                ctr = (float(p0.X()), float(p0.Y()), float(p0.Z()))

        bounds = _face_axial_bounds(f_objs, ax)
        if bounds is not None:
            s_lo, s_hi = bounds
            depth_exact = s_hi - s_lo
            mid_s = 0.5 * (s_lo + s_hi)
            cur_s = _vdot(ctr, ax)
            ctr = _vadd(ctr, _vscale(ax, mid_s - cur_s))
        else:
            depth_exact = float(feat["depth"])
            s_lo = _vdot(ctr, ax) - 0.5 * depth_exact
            s_hi = _vdot(ctr, ax) + 0.5 * depth_exact

        entry = {
            "kind": "cylindrical_hole" if feat["feature_type"] == "hole" else "boss",
            "diameter": float(feat["diameter"]),
            "radius": float(feat["radius"]),
            "depth": depth_exact,
            "axis": ax,
            "center": ctr,
            "s_lo": s_lo,
            "s_hi": s_hi,
            "faces": f_objs,
            "is_teardrop": False,
            "apex_dir": None,
            "apex_radius": None,
            "extra_dirs": [],
        }

        if feat["feature_type"] == "hole":
            is_td, apex_dir, apex_r, roof_faces = _detect_teardrop_apex(
                f_objs, ctr, ax, entry["radius"], ef_map
            )
            if is_td and apex_dir is not None:
                entry["kind"] = "teardrop_hole"
                entry["is_teardrop"] = True
                entry["apex_dir"] = apex_dir
                entry["apex_radius"] = apex_r
                entry["extra_dirs"] = [apex_dir]
                entry["faces"] = f_objs + roof_faces
            holes.append(entry)
        else:
            bosses.append(entry)

    # Append regular hex-nut pockets
    holes.extend(_detect_hex_pockets(occ_solid, ef_map))

    # Pair coaxial (hole, boss) features
    boss_reports: list[dict[str, Any]] = []
    boss_violations: list[dict[str, Any]] = []
    coaxial_boss_faces_by_hole: dict[int, list[Any]] = {i: [] for i in range(len(holes))}
    coaxial_boss_spans_by_hole: dict[int, list[tuple[float, float]]] = {
        i: [] for i in range(len(holes))
    }
    best_boss_w_by_hole: dict[int, float] = {}

    for hi, h in enumerate(holes):
        best_boss: dict[str, Any] | None = None
        for b in bosses:
            if abs(_vdot(h["axis"], b["axis"])) < 0.99:
                continue
            if _axis_perp_distance(h["center"], b["center"], h["axis"]) > 0.15:
                continue
            if b["diameter"] <= h["diameter"] + 0.05:
                continue
            # Check axial span overlap along h["axis"]
            b_bounds = _face_axial_bounds(b["faces"], h["axis"])
            if b_bounds is not None:
                b_lo, b_hi = b_bounds
            else:
                b_c = _vdot(b["center"], h["axis"])
                b_lo, b_hi = b_c - 0.5 * b["depth"], b_c + 0.5 * b["depth"]
            overlap = min(h["s_hi"], b_hi) - max(h["s_lo"], b_lo)
            if overlap <= 0.1:
                continue
            coaxial_boss_faces_by_hole[hi].extend(b["faces"])
            coaxial_boss_spans_by_hole[hi].append((b_lo, b_hi))
            if best_boss is None or b["diameter"] < best_boss["diameter"]:
                best_boss = b

        if best_boss is not None:
            # For horizontal teardrops inside a coaxial round boss, measure remaining boss
            # wall from the +Z teardrop apex radius (r * sqrt(2)), not the circular crown.
            effective_inner_r = (
                h["apex_radius"]
                if (h["is_teardrop"] and h["apex_radius"] is not None)
                else 0.5 * h["diameter"]
            )
            w_boss = max(0.0, 0.5 * best_boss["diameter"] - effective_inner_r)
            best_boss_w_by_hole[hi] = w_boss
            min_w = max(3.0 * line_width, min_boss_wall_ratio * h["diameter"])
            b_ok = w_boss >= min_w - 1e-4
            b_rep = {
                "hole_index": hi,
                "hole_diameter_mm": round(h["diameter"], 4),
                "boss_od_mm": round(best_boss["diameter"], 4),
                "w_boss_mm": round(w_boss, 4),
                "min_w_boss_mm": round(min_w, 4),
                "w_boss_over_id": round(w_boss / h["diameter"], 4),
                "center": _pt_dict(h["center"]),
                "ok": b_ok,
            }
            boss_reports.append(b_rep)
            if not b_ok:
                boss_violations.append(b_rep)

    # Check parallel hole-to-hole pitch (excluding coaxial stepped counterbores)
    pitch_violations: list[dict[str, Any]] = []
    parallel_hole_faces: dict[int, list[Any]] = {i: [] for i in range(len(holes))}
    for i in range(len(holes)):
        h1 = holes[i]
        for j in range(i + 1, len(holes)):
            h2 = holes[j]
            if abs(_vdot(h1["axis"], h2["axis"])) < 0.99:
                continue
            p_dist = _axis_perp_distance(h1["center"], h2["center"], h1["axis"])
            if p_dist <= 0.1:
                # Coaxial stepped counterbore / bore pair belonging to same hole
                parallel_hole_faces[i].extend(h2["faces"])
                parallel_hole_faces[j].extend(h1["faces"])
                continue
            # Axial span overlap along shared axis
            h2_c = _vdot(h2["center"], h1["axis"])
            h2_lo, h2_hi = h2_c - 0.5 * h2["depth"], h2_c + 0.5 * h2["depth"]
            if min(h1["s_hi"], h2_hi) <= max(h1["s_lo"], h2_lo) - 0.5:
                continue
            parallel_hole_faces[i].extend(h2["faces"])
            parallel_hole_faces[j].extend(h1["faces"])

            ref_d = max(h1["diameter"], h2["diameter"])
            min_p = min_pitch_factor * ref_d
            if p_dist < min_p - 1e-4:
                pitch_violations.append({
                    "hole_a": i,
                    "hole_b": j,
                    "pitch_mm": round(p_dist, 4),
                    "min_pitch_mm": round(min_p, 4),
                    "pitch_over_d": round(p_dist / ref_d, 4),
                    "ref_diameter_mm": round(ref_d, 4),
                    "center_a": _pt_dict(h1["center"]),
                    "center_b": _pt_dict(h2["center"]),
                })

    # Radial edge-ligament ray sweep per hole
    ray = IntCurvesFace_ShapeIntersector()
    ray.Load(occ_solid, 1e-6)

    hole_reports: list[dict[str, Any]] = []
    edge_violations: list[dict[str, Any]] = []
    hard_edge_violations: list[dict[str, Any]] = []

    for hi, h in enumerate(holes):
        ax = h["axis"]
        u_b, v_b, _n_b = _plane_basis(ax)
        c_proj = _vdot(h["center"], ax)

        # Build axial probe stations per individual face (catching disconnected
        # coaxial counterbores) plus end-margins and stations just outside
        # coaxial boss spans (catching thin base flanges below tall bosses).
        raw_s: list[float] = []
        for hf in h["faces"]:
            fb = _face_axial_bounds([hf], ax)
            if fb is None:
                continue
            f_lo, f_hi = fb
            f_depth = f_hi - f_lo
            if f_depth <= 1e-4:
                continue
            raw_s.append(0.5 * (f_lo + f_hi))
            if f_depth >= 0.5:
                end_margin = min(0.25, 0.15 * f_depth)
                raw_s.append(f_lo + end_margin)
                raw_s.append(f_hi - end_margin)
                raw_s.append(f_lo + 0.2 * f_depth)
                raw_s.append(f_lo + 0.8 * f_depth)
            b_spans = sorted(coaxial_boss_spans_by_hole[hi])
            for b_lo, b_hi in b_spans:
                if b_lo > f_lo + 1e-3:
                    cand_lo = (
                        0.5 * (f_lo + b_lo)
                        if (b_lo - f_lo) <= 0.5
                        else (b_lo - 0.25)
                    )
                    if f_lo + 1e-3 < cand_lo < f_hi - 1e-3:
                        raw_s.append(cand_lo)
                if f_hi > b_hi + 1e-3:
                    cand_hi = (
                        0.5 * (b_hi + f_hi)
                        if (f_hi - b_hi) <= 0.5
                        else (b_hi + 0.25)
                    )
                    if f_lo + 1e-3 < cand_hi < f_hi - 1e-3:
                        raw_s.append(cand_hi)
            for idx_b in range(len(b_spans) - 1):
                gap_lo = b_spans[idx_b][1]
                gap_hi = b_spans[idx_b + 1][0]
                if gap_hi > gap_lo + 1e-3:
                    cand_gap = 0.5 * (gap_lo + gap_hi)
                    if f_lo + 1e-3 < cand_gap < f_hi - 1e-3:
                        raw_s.append(cand_gap)

        if not raw_s:
            depth = max(h["depth"], 1e-3)
            raw_s = [h["s_lo"] + 0.5 * depth]

        raw_s.sort()
        station_s: list[float] = []
        for sv in raw_s:
            if not station_s or sv - station_s[-1] > 1e-2:
                station_s.append(sv)

        # Build circumferential probe directions (36 base + cardinal + apex/vertices)
        probe_dirs: list[tuple[float, float, float]] = []
        for k in range(36):
            ang = 2.0 * math.pi * k / 36.0
            ca, sa = math.cos(ang), math.sin(ang)
            probe_dirs.append(
                _vadd(_vscale(u_b, ca), _vscale(v_b, sa))
            )
        for card in (
            (1.0, 0.0, 0.0), (-1.0, 0.0, 0.0),
            (0.0, 1.0, 0.0), (0.0, -1.0, 0.0),
            (0.0, 0.0, 1.0), (0.0, 0.0, -1.0),
        ):
            proj = _vsub(card, _vscale(ax, _vdot(card, ax)))
            plen = _vlen(proj)
            if plen > 0.2:
                probe_dirs.append(_vscale(proj, 1.0 / plen))

        for edir in h["extra_dirs"]:
            # Probe exact apex/vertex direction plus small angular offsets to avoid knife-edge misses
            probe_dirs.append(edir)
            perp = _vcross(ax, edir)
            plen = _vlen(perp)
            if plen > 1e-9:
                perp = _vscale(perp, 1.0 / plen)
                for deg in (-1.0, -0.3, 0.3, 1.0):
                    rad = math.radians(deg)
                    probe_dirs.append(
                        _vadd(_vscale(edir, math.cos(rad)), _vscale(perp, math.sin(rad)))
                    )

        excluded_exit_faces = coaxial_boss_faces_by_hole[hi] + parallel_hole_faces[hi]

        min_ls: float | None = None
        min_ls_dir: tuple[float, float, float] | None = None
        min_entry_r: float | None = None
        apex_ls: float | None = None

        entry_r_lo = (
            max(0.0, h["radius"] * 0.8)
            if h["kind"] == "hex_pocket"
            else max(0.0, h["radius"] - 0.15)
        )
        entry_r_hi = (
            (h["apex_radius"] + 0.25)
            if h["apex_radius"] is not None
            else (h["radius"] + 0.25)
        )

        for s_pos in station_s:
            origin = _vadd(h["center"], _vscale(ax, s_pos - c_proj))
            for d_vec in probe_dirs:
                ray.Perform(
                    gp_Lin(gp_Pnt(*origin), gp_Dir(*d_vec)),
                    0.0,
                    max_ray_dist,
                )
                hits = sorted(
                    (
                        (float(ray.WParameter(k)), ray.Transition(k), ray.Face(k))
                        for k in range(1, ray.NbPnt() + 1)
                        if float(ray.WParameter(k)) > 1e-4
                    ),
                    key=lambda item: item[0],
                )
                if not hits:
                    continue

                # First exit from solid after entering the bore wall
                w_in: float | None = None
                w_out: float | None = None
                exit_face: Any = None
                for w, tr, hit_f in hits:
                    if tr == IntCurveSurface_In and entry_r_lo <= w <= entry_r_hi:
                        if w_out is None:
                            w_in = w
                    elif tr == IntCurveSurface_Out and w_in is not None and w > w_in + 1e-5:
                        # Ignore grazing hits on planar step/flange faces perpendicular to hole axis
                        gt_h, _ad_h = _face_geom_type(hit_f)
                        if gt_h == "PLANE" and abs(_vdot(_face_normal(hit_f), ax)) > 0.99:
                            continue
                        w_out = w
                        exit_face = hit_f
                        break

                if w_in is None or w_out is None or exit_face is None:
                    continue
                if any(exit_face.IsSame(ef) for ef in excluded_exit_faces):
                    continue

                lig = w_out - w_in
                if min_ls is None or lig < min_ls:
                    min_ls = lig
                    min_ls_dir = d_vec
                    min_entry_r = w_in
                if h["is_teardrop"] and h["apex_dir"] is not None:
                    if _vdot(d_vec, h["apex_dir"]) > 0.995:
                        if apex_ls is None or lig < apex_ls:
                            apex_ls = lig

        if h["is_teardrop"] and hi in best_boss_w_by_hole:
            b_apex = best_boss_w_by_hole[hi]
            apex_ls = b_apex if apex_ls is None else min(apex_ls, b_apex)

        d_h = h["diameter"]
        min_req_ls = min_ligament_factor * d_h
        hard_req_ls = hard_min_ligament_factor * d_h
        edge_ok = True
        hard_edge_fail = False
        if min_ls is not None:
            if min_ls < min_req_ls - 1e-4:
                edge_ok = False
            if min_ls < hard_req_ls - 1e-4:
                hard_edge_fail = True

        e_d = (min_ls + 0.5 * d_h) if min_ls is not None else None
        h_rep = {
            "index": hi,
            "kind": h["kind"],
            "diameter_mm": round(d_h, 4),
            "depth_mm": round(h["depth"], 4),
            "axis": [round(ax[0], 4), round(ax[1], 4), round(ax[2], 4)],
            "center": _pt_dict(h["center"]),
            "is_teardrop": h["is_teardrop"],
            "apex_radius_mm": round(h["apex_radius"], 4) if h["apex_radius"] is not None else None,
            "apex_ligament_mm": round(apex_ls, 4) if apex_ls is not None else None,
            "min_ligament_mm": round(min_ls, 4) if min_ls is not None else None,
            "entry_radius_mm": round(min_entry_r, 4) if min_entry_r is not None else None,
            "edge_distance_mm": round(e_d, 4) if e_d is not None else None,
            "ls_over_dh": round(min_ls / d_h, 4) if min_ls is not None else None,
            "ed_over_dh": round(e_d / d_h, 4) if e_d is not None else None,
            "min_required_ligament_mm": round(min_req_ls, 4),
            "min_ligament_dir": (
                [round(min_ls_dir[0], 4), round(min_ls_dir[1], 4), round(min_ls_dir[2], 4)]
                if min_ls_dir is not None
                else None
            ),
            "in_coaxial_boss": bool(coaxial_boss_faces_by_hole[hi]),
            "ok": edge_ok and not hard_edge_fail,
            "hard_fail": hard_edge_fail,
        }
        hole_reports.append(h_rep)
        if not edge_ok:
            edge_violations.append(h_rep)
        if hard_edge_fail:
            hard_edge_violations.append(h_rep)

    ok = (
        len(edge_violations) == 0
        and len(hard_edge_violations) == 0
        and len(boss_violations) == 0
        and len(pitch_violations) == 0
    )
    return {
        "ok": ok,
        "thresholds": {
            "min_ligament_factor": min_ligament_factor,
            "hard_min_ligament_factor": hard_min_ligament_factor,
            "min_pitch_factor": min_pitch_factor,
            "min_boss_wall_ratio": min_boss_wall_ratio,
            "min_boss_wall_abs_mm": round(3.0 * line_width, 4),
        },
        "hole_count": len(hole_reports),
        "boss_pair_count": len(boss_reports),
        "edge_violations": edge_violations,
        "hard_edge_violations": hard_edge_violations,
        "boss_violations": boss_violations,
        "pitch_violations": pitch_violations,
        "holes": hole_reports,
        "boss_pairs": boss_reports,
    }


# --------------------------------------------------------------------------
# SC5 — Load-axis print orientation & kinematic interlock verification
# --------------------------------------------------------------------------

def _unpack_load_spec(
    idx: int, spec: Any
) -> tuple[str, tuple[float, float, float], str | None]:
    def _validate_kind(raw_kind: Any) -> str | None:
        if raw_kind is None:
            return None
        if not isinstance(raw_kind, str) or raw_kind not in _VALID_LOAD_KINDS:
            raise ValueError(
                f"load_axes[{idx}].kind must be one of {sorted(_VALID_LOAD_KINDS)}, "
                f"got {raw_kind!r}"
            )
        return raw_kind

    if hasattr(spec, "axis") and hasattr(spec, "label"):
        label = str(spec.label)
        axis = _normalize_vec3(f"load_axes[{idx}].axis", list(spec.axis))
        kind = _validate_kind(getattr(spec, "kind", None))
        return label, axis, kind
    if isinstance(spec, dict):
        label = str(spec.get("label") or f"load_{idx}")
        axis = _normalize_vec3(f"load_axes[{idx}].axis", spec.get("axis"))
        kind = _validate_kind(spec.get("kind"))
        return label, axis, kind
    if isinstance(spec, (tuple, list)) and len(spec) == 2 and isinstance(spec[0], str):
        return spec[0], _normalize_vec3(f"load_axes[{idx}][1]", spec[1]), None
    return f"load_{idx}", _normalize_vec3(f"load_axes[{idx}]", spec), None


def check_load_axis(
    load_axes: Sequence[Any],
    *,
    min_angle_from_z_deg: float = 45.0,
    process: str = "fdm",
    rotate_xyz: tuple[float, float, float] | None = None,
) -> dict[str, Any]:
    """SC5 print-frame load-axis angle check against ``+Z`` build direction."""
    min_angle_from_z_deg = _require_nonneg_float(
        "min_angle_from_z_deg", min_angle_from_z_deg
    )
    if min_angle_from_z_deg > 90.0:
        raise ValueError(
            f"min_angle_from_z_deg must be in [0, 90], got {min_angle_from_z_deg!r}"
        )
    proc = _require_process(process)

    cases: list[dict[str, Any]] = []
    failed_count = 0
    for idx, spec in enumerate(load_axes):
        label, local_axis, kind = _unpack_load_spec(idx, spec)
        pf_axis = _normalize_vec3(
            f"load_axes[{idx}].print_frame",
            _rotate_vec3_xyz(local_axis, rotate_xyz),
        )
        alpha_deg = math.degrees(math.acos(min(1.0, abs(pf_axis[2]))))
        z_sensitive = (proc == "fdm") and (kind not in _Z_BENIGN_LOAD_KINDS)
        ok_case = (not z_sensitive) or (alpha_deg >= min_angle_from_z_deg - 1e-6)
        if not ok_case:
            failed_count += 1
        cases.append({
            "label": label,
            "kind": kind,
            "local_axis": [round(local_axis[0], 4), round(local_axis[1], 4), round(local_axis[2], 4)],
            "print_frame_axis": [round(pf_axis[0], 4), round(pf_axis[1], 4), round(pf_axis[2], 4)],
            "angle_from_z_deg": round(alpha_deg, 3),
            "z_sensitive": z_sensitive,
            "ok": ok_case,
        })

    return {
        "ok": failed_count == 0,
        "process": proc,
        "min_angle_from_z_deg": min_angle_from_z_deg,
        "case_count": len(cases),
        "failed_count": failed_count,
        "cases": cases,
    }


def check_interlock(
    male_shape: Any,
    female_shape: Any,
    *,
    release_axis: tuple[float, float, float],
    max_travel_mm: float,
    step_mm: float = 0.25,
    seated_tol_mm3: float = 1e-2,
    min_interlock_mm3: float = 1e-2,
    allow_press_interference: bool = False,
) -> dict[str, Any]:
    """SC5 kinematic seated-clearance & release-path mechanical interlock check."""
    from vibe_cading.tools.step_primitives import as_solid

    r_dir = _normalize_vec3("release_axis", release_axis)
    max_travel_mm = _require_pos_float("max_travel_mm", max_travel_mm)
    step_mm = _require_pos_float("step_mm", step_mm)
    seated_tol_mm3 = _require_nonneg_float("seated_tol_mm3", seated_tol_mm3)
    min_interlock_mm3 = _require_pos_float("min_interlock_mm3", min_interlock_mm3)
    if not isinstance(allow_press_interference, bool):
        raise ValueError(
            f"allow_press_interference must be a bool, got {allow_press_interference!r}"
        )

    male = as_solid(male_shape, label="male_shape")
    female = as_solid(female_shape, label="female_shape")

    seated_vol = float(male.intersect(female).volume)

    travels: list[float] = []
    n_steps = max(1, int(math.floor(max_travel_mm / step_mm)))
    for i in range(1, n_steps + 1):
        d = i * step_mm
        if d <= max_travel_mm + 1e-9:
            travels.append(min(d, max_travel_mm))
    if not travels or abs(travels[-1] - max_travel_mm) > 1e-6:
        travels.append(max_travel_mm)

    peak_vol = 0.0
    peak_travel = 0.0
    samples: list[dict[str, float]] = []
    for d in travels:
        moved = male.translate((r_dir[0] * d, r_dir[1] * d, r_dir[2] * d))
        vol = float(moved.intersect(female).volume)
        samples.append({"travel_mm": round(d, 4), "volume_mm3": round(vol, 4)})
        if vol > peak_vol:
            peak_vol = vol
            peak_travel = d

    seated_ok = allow_press_interference or (seated_vol <= seated_tol_mm3 + 1e-9)
    interlock_ok = peak_vol >= min_interlock_mm3 - 1e-9
    return {
        "ok": seated_ok and interlock_ok,
        "seated_ok": seated_ok,
        "interlock_ok": interlock_ok,
        "seated_volume_mm3": round(seated_vol, 4),
        "peak_release_volume_mm3": round(peak_vol, 4),
        "peak_travel_mm": round(peak_travel, 4),
        "release_axis": [round(r_dir[0], 4), round(r_dir[1], 4), round(r_dir[2], 4)],
        "max_travel_mm": max_travel_mm,
        "step_mm": step_mm,
        "samples": samples,
    }


# --------------------------------------------------------------------------
# Composite runner & CLI
# --------------------------------------------------------------------------

def run_structural_check(
    wp_or_shape: Any,
    *,
    checks: Sequence[str] | None = None,
    axis: str | tuple[float, float, float] = "X",
    axes: Sequence[str | tuple[float, float, float]] | None = None,
    step: float = 2.0,
    min_ligament_mm: float = 0.9,
    min_r_over_t: float = 0.25,
    exclude_downward_chamfers: bool = True,
    min_ligament_factor: float = 1.5,
    min_pitch_factor: float = 3.0,
    min_boss_wall_ratio: float = 0.5,
    line_width: float = 0.45,
    sigma_xy: float = 45.0,
    sigma_z: float = 15.0,
    safety_factor: float = 2.0,
    process: str | None = None,
    rotate_xyz: tuple[float, float, float] | None = None,
    force_n: float | None = None,
    moment_nmm: float | None = None,
    torque_nmm: float | None = None,
    load_axes: Sequence[Any] | None = None,
    cantilever: dict[str, Any] | Sequence[dict[str, Any]] | None = None,
    mate_shape: Any = None,
    release_axis: tuple[float, float, float] | None = None,
    max_travel_mm: float = 5.0,
    manufacturing_intent: Any = None,
) -> dict[str, Any]:
    """Run selected B-Rep structural checks (SC1–SC5) on an in-memory Solid or shape."""
    from vibe_cading.tools.dfam_check import _orient_with_shift, exact_bbox
    from vibe_cading.tools.step_primitives import as_solid, rotate_xyz as _apply_rot

    # Extract ManufacturingIntent defaults when supplied
    intent_process: str | None = None
    intent_load_cases: list[Any] = []
    if manufacturing_intent is not None:
        tol_contract = getattr(manufacturing_intent, "tolerances", None)
        if tol_contract is not None and getattr(tol_contract, "process", None):
            intent_process = str(tol_contract.process)
        struct_intent = getattr(manufacturing_intent, "structural", None)
        if struct_intent is not None and getattr(struct_intent, "load_cases", None):
            intent_load_cases = list(struct_intent.load_cases)

    resolved_process = _require_process(
        process if process is not None else (intent_process or "fdm")
    )
    step = _require_pos_float("step", step)
    min_ligament_mm = _require_pos_float("min_ligament_mm", min_ligament_mm)
    min_r_over_t = _require_pos_float("min_r_over_t", min_r_over_t)
    min_ligament_factor = _require_pos_float("min_ligament_factor", min_ligament_factor)
    min_pitch_factor = _require_pos_float("min_pitch_factor", min_pitch_factor)
    min_boss_wall_ratio = _require_pos_float("min_boss_wall_ratio", min_boss_wall_ratio)
    line_width = _require_pos_float("line_width", line_width)
    sigma_xy = _require_pos_float("sigma_xy", sigma_xy)
    sigma_z = _require_pos_float("sigma_z", sigma_z)
    safety_factor = _require_pos_float("safety_factor", safety_factor)
    max_travel_mm = _require_pos_float("max_travel_mm", max_travel_mm)
    if force_n is not None:
        force_n = _require_nonneg_float("force_n", force_n)
    if moment_nmm is not None:
        moment_nmm = _require_nonneg_float("moment_nmm", moment_nmm)
    if torque_nmm is not None:
        torque_nmm = _require_nonneg_float("torque_nmm", torque_nmm)

    effective_load_axes: list[Any] = []
    if load_axes is not None:
        effective_load_axes.extend(load_axes)
    effective_load_axes.extend(intent_load_cases)

    has_interlock_inputs = mate_shape is not None and release_axis is not None
    if (mate_shape is not None) != (release_axis is not None):
        raise ValueError("mate_shape and release_axis must be supplied together")

    if checks is None:
        selected = list(DEFAULT_CHECKS)
        if cantilever is not None:
            selected.append("sc3")
        if effective_load_axes or has_interlock_inputs:
            selected.append("sc5")
    else:
        selected = [c.lower() for c in checks]
        unknown = [c for c in selected if c not in ALL_CHECKS]
        if unknown:
            raise ValueError(
                f"Unknown structural check(s): {unknown}. Valid: {list(ALL_CHECKS)}"
            )
        if not selected:
            raise ValueError("checks must be non-empty when specified")
        if "sc3" in selected and cantilever is None:
            raise ValueError("Check 'sc3' requires 'cantilever' parameters")
        if "sc5" in selected and not effective_load_axes and not has_interlock_inputs:
            raise ValueError(
                "Check 'sc5' requires 'load_axes' (or ManufacturingIntent load_cases) "
                "and/or 'mate_shape' + 'release_axis'"
            )

    solid, bed_shift_z = _orient_with_shift(
        wp_or_shape, rotate_xyz=rotate_xyz, bed_z=0.0
    )
    bbox_vals = exact_bbox(solid)

    results: dict[str, Any] = {
        "parameters": {
            "checks": selected,
            "axis": axis if isinstance(axis, str) else list(axis),
            "axes": [a if isinstance(a, str) else list(a) for a in axes] if axes is not None else None,
            "step": step,
            "min_ligament_mm": min_ligament_mm,
            "min_r_over_t": min_r_over_t,
            "exclude_downward_chamfers": exclude_downward_chamfers,
            "min_ligament_factor": min_ligament_factor,
            "min_pitch_factor": min_pitch_factor,
            "min_boss_wall_ratio": min_boss_wall_ratio,
            "line_width": line_width,
            "sigma_xy": sigma_xy,
            "sigma_z": sigma_z,
            "safety_factor": safety_factor,
            "process": resolved_process,
            "rotate_xyz": list(rotate_xyz) if rotate_xyz is not None else None,
            "bed_shift_z_mm": round(bed_shift_z, 4),
            "force_n": force_n,
            "moment_nmm": moment_nmm,
            "torque_nmm": torque_nmm,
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

    if "sc1" in selected:
        if axes is not None:
            if not axes:
                raise ValueError("axes must be non-empty when specified")
            per_axis: dict[str, Any] = {}
            for ax_item in axes:
                ax_key = ax_item.upper() if isinstance(ax_item, str) else str(list(ax_item))
                per_axis[ax_key] = check_cross_sections(
                    solid,
                    axis=ax_item,
                    step=step,
                    min_ligament_mm=min_ligament_mm,
                    force_n=force_n,
                    moment_nmm=moment_nmm,
                    torque_nmm=torque_nmm,
                    sigma_xy=sigma_xy,
                    sigma_z=sigma_z,
                    safety_factor=safety_factor,
                    process=resolved_process,
                    bed_z=0.0,
                )
            sc1_ok = all(r["ok"] for r in per_axis.values())
            sc1_res: dict[str, Any] = {
                "ok": sc1_ok,
                "axes": per_axis,
                "has_open_slit_sections": any(
                    r["has_open_slit_sections"] for r in per_axis.values()
                ),
            }
        else:
            sc1_res = check_cross_sections(
                solid,
                axis=axis,
                step=step,
                min_ligament_mm=min_ligament_mm,
                force_n=force_n,
                moment_nmm=moment_nmm,
                torque_nmm=torque_nmm,
                sigma_xy=sigma_xy,
                sigma_z=sigma_z,
                safety_factor=safety_factor,
                process=resolved_process,
                bed_z=0.0,
            )
        results["checks"]["sc1"] = sc1_res
        if not sc1_res["ok"]:
            overall_ok = False

    if "sc2" in selected:
        sc2_res = check_concave_edges(
            solid,
            min_r_over_t=min_r_over_t,
            exclude_downward_chamfers=exclude_downward_chamfers,
            bed_z=0.0,
        )
        results["checks"]["sc2"] = sc2_res
        if not sc2_res["ok"]:
            overall_ok = False

    if "sc3" in selected and cantilever is not None:
        specs = [cantilever] if isinstance(cantilever, dict) else list(cantilever)
        c_results: list[dict[str, Any]] = []
        for raw_spec in specs:
            spec = dict(raw_spec)
            spec.setdefault("process", resolved_process)
            spec.setdefault("safety_factor", safety_factor)
            if rotate_xyz is not None:
                if "arm_axis" not in spec:
                    spec["arm_axis"] = _rotate_vec3_xyz((1.0, 0.0, 0.0), rotate_xyz)
                elif spec["arm_axis"] is not None:
                    spec["arm_axis"] = _rotate_vec3_xyz(tuple(spec["arm_axis"]), rotate_xyz)
            if spec.get("root_point") is not None and spec.get("bend_normal") is not None:
                rp = tuple(spec["root_point"])
                bn = tuple(spec["bend_normal"])
                if "shape_or_wp" in spec and spec["shape_or_wp"] is not None:
                    sub_solid, sub_shift_z = _orient_with_shift(
                        as_solid(spec["shape_or_wp"]), rotate_xyz
                    )
                    spec["shape_or_wp"] = sub_solid
                else:
                    spec["shape_or_wp"] = solid
                    sub_shift_z = bed_shift_z
                if rotate_xyz is not None:
                    rp = _rotate_vec3_xyz(rp, rotate_xyz)
                    bn = _rotate_vec3_xyz(bn, rotate_xyz)
                rp = (rp[0], rp[1], rp[2] + sub_shift_z)
                spec["root_point"] = rp
                spec["bend_normal"] = bn
            c_results.append(check_cantilever_strain(**spec))
        if isinstance(cantilever, dict):
            sc3_res = c_results[0]
        else:
            sc3_res = {"ok": all(r["ok"] for r in c_results), "cantilevers": c_results}
        results["checks"]["sc3"] = sc3_res
        if not sc3_res["ok"]:
            overall_ok = False

    if "sc4" in selected:
        sc4_res = check_fastener_margins(
            solid,
            min_ligament_factor=min_ligament_factor,
            min_pitch_factor=min_pitch_factor,
            min_boss_wall_ratio=min_boss_wall_ratio,
            line_width=line_width,
        )
        results["checks"]["sc4"] = sc4_res
        if not sc4_res["ok"]:
            overall_ok = False

    if "sc5" in selected:
        sc5_res: dict[str, Any] = {}
        sc5_ok = True
        if effective_load_axes:
            la_res = check_load_axis(
                effective_load_axes,
                process=resolved_process,
                rotate_xyz=rotate_xyz,
            )
            sc5_res["load_axis"] = la_res
            if not la_res["ok"]:
                sc5_ok = False
        if has_interlock_inputs:
            mate = as_solid(mate_shape, label="mate_shape")
            if rotate_xyz is not None:
                mate = _apply_rot(mate, rotate_xyz)
            if abs(bed_shift_z) > 1e-9:
                mate = mate.translate((0.0, 0.0, bed_shift_z))
            pf_rel = _rotate_vec3_xyz(tuple(release_axis), rotate_xyz)  # type: ignore[arg-type]
            il_res = check_interlock(
                solid,
                mate,
                release_axis=pf_rel,
                max_travel_mm=max_travel_mm,
            )
            sc5_res["interlock"] = il_res
            if not il_res["ok"]:
                sc5_ok = False
        sc5_res["ok"] = sc5_ok
        results["checks"]["sc5"] = sc5_res
        if not sc5_ok:
            overall_ok = False

    results["ok"] = overall_ok
    return results


def _format_report(target: str, report: dict[str, Any]) -> str:
    p = report["parameters"]
    lines = [
        f"Structural check: {target}",
        f"Params: process={p['process']}, sigma_xy={p['sigma_xy']}MPa, "
        f"sigma_z={p['sigma_z']}MPa, SF={p['safety_factor']}, "
        f"min_r/t={p['min_r_over_t']}, min_L_s={p['min_ligament_factor']}*d_h",
        f"Verdict: {'PASS' if report['ok'] else 'FAIL'}",
        "",
    ]
    checks = report["checks"]
    if "sc1" in checks:
        sc1 = checks["sc1"]
        if "axes" in sc1:
            axes_summary = ", ".join(
                f"{k}:{'PASS' if v['ok'] else 'FAIL'}" for k, v in sc1["axes"].items()
            )
            lines.append(
                f"  [SC1 sections] {'PASS' if sc1['ok'] else 'FAIL'}  axes=[{axes_summary}]"
            )
        else:
            wz = sc1["worst_z_min"]["z_min_mm3"] if sc1.get("worst_z_min") else None
            wl = sc1["worst_ligament"]["min_ligament_mm"] if sc1.get("worst_ligament") else None
            lines.append(
                f"  [SC1 sections] {'PASS' if sc1['ok'] else 'FAIL'}  "
                f"stations={sc1['station_count']} worst_Z={wz} mm3  "
                f"worst_lig={wl} mm  open_slit={sc1['has_open_slit_sections']}"
            )
    if "sc2" in checks:
        sc2 = checks["sc2"]
        lines.append(
            f"  [SC2 corners] {'PASS' if sc2['ok'] else 'FAIL'}  "
            f"concave={sc2['concave_count']} sharp={sc2['sharp_concave_count']} "
            f"flagged={sc2['flagged_count']} worst_r/t={sc2['worst_r_over_t']}"
        )
    if "sc3" in checks:
        sc3 = checks["sc3"]
        lines.append(f"  [SC3 cantilever] {'PASS' if sc3['ok'] else 'FAIL'}")
    if "sc4" in checks:
        sc4 = checks["sc4"]
        lines.append(
            f"  [SC4 fasteners] {'PASS' if sc4['ok'] else 'FAIL'}  "
            f"holes={sc4['hole_count']} edge_fails={len(sc4['edge_violations'])} "
            f"boss_fails={len(sc4['boss_violations'])} pitch_fails={len(sc4['pitch_violations'])}"
        )
    if "sc5" in checks:
        sc5 = checks["sc5"]
        lines.append(f"  [SC5 load/interlock] {'PASS' if sc5['ok'] else 'FAIL'}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run pure-OCP B-Rep structural integrity checks (SC1–SC5) on a model or STEP file.",
    )
    parser.add_argument(
        "target", help="Dotted module.ClassName, assembly module, or .step file"
    )
    parser.add_argument(
        "--params", nargs="*", default=[], metavar="key=value",
        help="Constructor kwargs when target is a model class",
    )
    parser.add_argument(
        "--assembly", action="store_true",
        help="Treat target as an assembly module exposing assemble()",
    )
    parser.add_argument(
        "--checks", nargs="+", choices=["sc1", "sc2", "sc4", "sc5"], default=None,
        help="Subset of checks to run (default: sc1 sc2 sc4, plus sc5 when load axes/intent exist)",
    )
    parser.add_argument(
        "--axis", default="X",
        help="Primary cross-section sweep normal axis (X, Y, or Z; default: X)",
    )
    parser.add_argument(
        "--axes", nargs="+", default=None,
        help="Sweep multiple axes (e.g. --axes X Y Z); overrides --axis",
    )
    parser.add_argument(
        "--step", type=float, default=2.0,
        help="SC1 uniform cross-section sweep step mm (default: 2.0)",
    )
    parser.add_argument(
        "--min-ligament", type=float, default=0.9,
        help="SC1 minimum continuous cross-section ligament mm (default: 0.9)",
    )
    parser.add_argument(
        "--min-r-over-t", type=float, default=0.25,
        help="SC2 minimum concave fillet r/t ratio (default: 0.25)",
    )
    parser.add_argument(
        "--include-downward-chamfers", action="store_true",
        help="SC2: do not exclude narrow downward-facing overhang chamfers (default: exclude)",
    )
    parser.add_argument(
        "--min-ligament-factor", type=float, default=1.5,
        help="SC4 minimum edge ligament factor L_s / d_h (default: 1.5)",
    )
    parser.add_argument(
        "--min-pitch-factor", type=float, default=3.0,
        help="SC4 minimum hole-to-hole pitch factor p / d_h (default: 3.0)",
    )
    parser.add_argument(
        "--min-boss-wall-ratio", type=float, default=0.5,
        help="SC4 minimum boss radial wall ratio w_boss / ID (default: 0.5)",
    )
    parser.add_argument(
        "--line-width", type=float, default=0.45,
        help="Extrusion line width e mm for 3*e boss wall floor (default: 0.45)",
    )
    parser.add_argument(
        "--process", choices=sorted(_VALID_PROCESSES), default=None,
        help="Manufacturing process (default: ManufacturingIntent process or 'fdm')",
    )
    parser.add_argument(
        "--sigma-xy", type=float, default=45.0,
        help="In-plane strength sigma_xy MPa (default: 45.0)",
    )
    parser.add_argument(
        "--sigma-z", type=float, default=15.0,
        help="Inter-layer Z strength sigma_z MPa (default: 15.0)",
    )
    parser.add_argument(
        "--safety-factor", type=float, default=2.0,
        help="Design safety factor (default: 2.0)",
    )
    parser.add_argument(
        "--force", type=float, default=None,
        help="Optional axial/normal force magnitude N for SC1",
    )
    parser.add_argument(
        "--moment", type=float, default=None,
        help="Optional bending moment magnitude N*mm for SC1",
    )
    parser.add_argument(
        "--torque", type=float, default=None,
        help="Optional torque magnitude N*mm for SC1",
    )
    parser.add_argument(
        "--load-axis", action="append", nargs=3, type=float, default=None,
        metavar=("X", "Y", "Z"),
        help="Repeatable SC5 primary load axis vector in model local frame",
    )
    parser.add_argument(
        "--rotate", nargs=3, type=float, default=None, metavar=("RX", "RY", "RZ"),
        help="Rotate target (deg around X Y Z) into print frame before checking",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    try:
        params = parse_params(args.params) if args.params else {}
        intent: Any = None
        is_step = args.target.lower().endswith((".step", ".stp"))
        if not is_step and not args.assembly:
            from vibe_cading.design.protocol import get_manufacturing_intent

            label = args.target.rsplit(".", 1)[-1]
            instance, solid = load_solid(args.target, params, missing="instance")
            intent = get_manufacturing_intent(instance)
        else:
            label, solid = load_target_solid(
                args.target, params, assembly=args.assembly
            )
            if is_step:
                from vibe_cading.design.intent import discover_intent

                intent = discover_intent(Path(args.target))

        report = run_structural_check(
            solid,
            checks=args.checks,
            axis=args.axis,
            axes=args.axes,
            step=args.step,
            min_ligament_mm=args.min_ligament,
            min_r_over_t=args.min_r_over_t,
            exclude_downward_chamfers=not args.include_downward_chamfers,
            min_ligament_factor=args.min_ligament_factor,
            min_pitch_factor=args.min_pitch_factor,
            min_boss_wall_ratio=args.min_boss_wall_ratio,
            line_width=args.line_width,
            sigma_xy=args.sigma_xy,
            sigma_z=args.sigma_z,
            safety_factor=args.safety_factor,
            process=args.process,
            rotate_xyz=tuple(args.rotate) if args.rotate else None,
            force_n=args.force,
            moment_nmm=args.moment,
            torque_nmm=args.torque,
            load_axes=[tuple(v) for v in args.load_axis] if args.load_axis else None,
            manufacturing_intent=intent,
        )
    except (OSError, RuntimeError, ValueError, TypeError, AttributeError, ModuleNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps({"target": label, **report}, indent=2))
    else:
        print(_format_report(label, report))

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
