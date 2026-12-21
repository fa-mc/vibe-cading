# SPDX-License-Identifier: Apache-2.0

"""Exact B-Rep ray-solid geometric probe utilities for CAD tests.

Replaces brute-force point-in-solid (``Shape.isInside``) and micro-box
``solid.intersect(box)`` linear marching loops with analytic OCCT ray-surface
intersections (``BRepIntCurveSurface_Inter``) verified by a single reused
``BRepClass3d_SolidClassifier``.

Why this exists:
- CadQuery's ``Shape.isInside()`` constructs a fresh
  ``BRepClass3d_SolidClassifier`` per call (~5 ms init on complex housings),
  so linear marching at 0.002–0.05 mm steps burns minutes per test.
- Analytic ``BRepIntCurveSurface_Inter`` finds exact face crossings in ~1 ms
  per ray, and classifying each sub-interval midpoint on a reused classifier
  takes ~0.4 ms while staying immune to tangent grazes, shared-edge double
  hits, and unoriented surface normals.
"""

from __future__ import annotations

import math
from typing import Union

from OCP.Bnd import Bnd_Box
from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.BRepIntCurveSurface import BRepIntCurveSurface_Inter
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.ShapeAnalysis import ShapeAnalysis_FreeBounds
from OCP.TopAbs import TopAbs_EDGE, TopAbs_IN, TopAbs_ON, TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.TopTools import TopTools_HSequenceOfShape
from OCP.gp import gp_Dir, gp_Lin, gp_Pln, gp_Pnt

from vibe_cading.geometry import Solid
from vibe_cading.geometry.bbox import BBox


def is_valid_solid(solid: Solid) -> bool:
    """Return True if *solid* passes OCCT ``BRepCheck_Analyzer`` validity."""
    return bool(BRepCheck_Analyzer(solid.to_ocp()).IsValid())


def box_solid(
    width: float,
    depth: float,
    height: float,
    *,
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
    centered: tuple[bool, bool, bool] = (True, True, False),
) -> Solid:
    """Build an axis-aligned box :class:`Solid` via pure OCP.

    Default ``centered=(True, True, False)`` matches ``cq_utils.rounded_box(..., corner_r=0.0)``
    (centred in X and Y, sitting on ``Z = center[2]`` extending to ``center[2] + height``).
    Pass ``centered=(True, True, True)`` to match ``cq.Workplane("XY").box(w, d, h)``.
    """
    cx, cy, cz = float(center[0]), float(center[1]), float(center[2])
    w, d, h = float(width), float(depth), float(height)
    x0 = cx - w / 2.0 if centered[0] else cx
    y0 = cy - d / 2.0 if centered[1] else cy
    z0 = cz - h / 2.0 if centered[2] else cz
    return Solid(BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), w, d, h).Shape())


def section_wire_bboxes(solid: Solid, height: float) -> list[BBox]:
    """Slice *solid* at horizontal plane ``Z = height`` and return exact wire BBoxes.

    Pure-OCP equivalent of ``solid.to_cadquery().section(height=height).wires().vals()``
    bounding boxes.
    """
    plane = gp_Pln(gp_Pnt(0.0, 0.0, float(height)), gp_Dir(0.0, 0.0, 1.0))
    section = BRepAlgoAPI_Section(solid.to_ocp(), plane, False)
    section.Approximation(True)
    section.Build()
    if not section.IsDone():
        raise RuntimeError(f"BRepAlgoAPI_Section failed at height={height}")
    edges = TopTools_HSequenceOfShape()
    exp = TopExp_Explorer(section.Shape(), TopAbs_EDGE)
    while exp.More():
        edges.Append(exp.Current())
        exp.Next()
    if edges.Length() == 0:
        return []
    wires = TopTools_HSequenceOfShape()
    ShapeAnalysis_FreeBounds.ConnectEdgesToWires_s(edges, 1e-6, False, wires)
    result: list[BBox] = []
    for idx in range(1, wires.Length() + 1):
        box = Bnd_Box()
        BRepBndLib.AddOptimal_s(wires.Value(idx), box, False, False)
        xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
        result.append(BBox(xmin, ymin, zmin, xmax, ymax, zmax))
    return result


ShapeLike = Union[Solid, "SolidProbe"]


class SolidProbe:
    """Reusable analytic ray/point probe bound to an immutable :class:`Solid`."""

    def __init__(self, shape: Solid) -> None:
        if not isinstance(shape, Solid):
            raise TypeError(f"Expected Solid, got {type(shape).__name__}")
        self._solid: Solid = shape
        self._occ_shape = shape.to_ocp()

        # Construct one OCCT classifier per solid (1 for contiguous parts, >1
        # for disconnected compounds such as synthetic floating-region tests)
        # so repeated point classifications amortize topology setup.
        # Keep empty for solid-less shapes (e.g. Solid.empty()) because
        # BRepClass3d_SolidClassifier on an empty compound classifies points as
        # TopAbs_IN/TopAbs_ON everywhere.
        self._classifiers: list[BRepClass3d_SolidClassifier] = []
        if not shape.is_empty:
            exp = TopExp_Explorer(self._occ_shape, TopAbs_SOLID)
            while exp.More():
                self._classifiers.append(BRepClass3d_SolidClassifier(exp.Current()))
                exp.Next()

    @classmethod
    def ensure(cls, obj: ShapeLike) -> "SolidProbe":
        """Return *obj* unchanged if already a ``SolidProbe``, else wrap it."""
        return obj if isinstance(obj, cls) else cls(obj)

    @property
    def solid(self) -> Solid:
        return self._solid

    def contains(self, point: tuple[float, float, float], tol: float = 1e-7) -> bool:
        """Return True if *point* lies inside or on the boundary of any solid."""
        pt = gp_Pnt(float(point[0]), float(point[1]), float(point[2]))
        for clf in self._classifiers:
            clf.Perform(pt, tol)
            if clf.State() in (TopAbs_IN, TopAbs_ON):
                return True
        return False

    def ray_intervals(
        self,
        origin: tuple[float, float, float],
        direction: tuple[float, float, float],
        t_min: float,
        t_max: float,
        *,
        tol: float = 1e-6,
        merge_tol: float = 1e-4,
    ) -> list[tuple[float, float]]:
        """Return exact merged ``[(t_enter, t_exit), ...]`` solid intervals
        along the ray ``P(t) = origin + t * unit(direction)`` clamped to
        ``[t_min, t_max]``.

        All face intersections in ``[t_min, t_max]`` are found analytically via
        ``BRepIntCurveSurface_Inter``; every candidate sub-interval midpoint is
        verified with the reused ``BRepClass3d_SolidClassifier`` so grazing
        edges, tangent touches, and multi-shell intersections never cause
        parity flips.
        """
        if t_max <= t_min or self._solid.is_empty:
            return []

        ox, oy, oz = float(origin[0]), float(origin[1]), float(origin[2])
        dx, dy, dz = float(direction[0]), float(direction[1]), float(direction[2])
        norm = math.sqrt(dx * dx + dy * dy + dz * dz)
        if norm == 0.0:
            raise ValueError("Ray direction vector must be non-zero")
        ux, uy, uz = dx / norm, dy / norm, dz / norm

        line = gp_Lin(gp_Pnt(ox, oy, oz), gp_Dir(ux, uy, uz))
        inter = BRepIntCurveSurface_Inter()
        inter.Init(self._occ_shape, line, tol)

        raw_hits: list[float] = []
        pad = max(tol * 10.0, 1e-5)
        while inter.More():
            w = float(inter.W())
            if t_min - pad <= w <= t_max + pad:
                raw_hits.append(w)
            inter.Next()

        raw_hits.sort()
        # Deduplicate hits within merge_tol (e.g. a ray piercing a shared edge
        # between two adjacent faces emits two identical W values).
        deduped: list[float] = []
        for w in raw_hits:
            if not deduped or abs(w - deduped[-1]) > merge_tol:
                deduped.append(w)

        breakpoints = (
            [float(t_min)]
            + [w for w in deduped if t_min + merge_tol < w < t_max - merge_tol]
            + [float(t_max)]
        )

        intervals: list[tuple[float, float]] = []
        for a, b in zip(breakpoints, breakpoints[1:]):
            if b - a <= tol:
                continue
            mid = 0.5 * (a + b)
            px = ox + mid * ux
            py = oy + mid * uy
            pz = oz + mid * uz
            if self.contains((px, py, pz), tol=max(tol, 1e-7)):
                if intervals and abs(a - intervals[-1][1]) <= merge_tol * 2.0:
                    intervals[-1] = (intervals[-1][0], b)
                else:
                    intervals.append((a, b))

        return intervals

    def ray_gaps(
        self,
        origin: tuple[float, float, float],
        direction: tuple[float, float, float],
        t_min: float,
        t_max: float,
        *,
        tol: float = 1e-6,
        merge_tol: float = 1e-4,
    ) -> list[tuple[float, float]]:
        """Complement of :meth:`ray_intervals` within ``[t_min, t_max]``."""
        if t_max <= t_min:
            return []
        solid_ivs = self.ray_intervals(
            origin, direction, t_min, t_max, tol=tol, merge_tol=merge_tol
        )
        gaps: list[tuple[float, float]] = []
        cursor = float(t_min)
        for a, b in solid_ivs:
            if a - cursor > merge_tol:
                gaps.append((cursor, a))
            cursor = b
        if float(t_max) - cursor > merge_tol:
            gaps.append((cursor, float(t_max)))
        return gaps
