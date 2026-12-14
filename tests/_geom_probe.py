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

import cadquery as cq
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.BRepIntCurveSurface import BRepIntCurveSurface_Inter
from OCP.TopAbs import TopAbs_IN, TopAbs_ON
from OCP.gp import gp_Dir, gp_Lin, gp_Pnt


ShapeLike = Union[cq.Workplane, cq.Shape, "SolidProbe"]


class SolidProbe:
    """Reusable analytic ray/point probe bound to an immutable CadQuery solid."""

    def __init__(self, shape: cq.Workplane | cq.Shape) -> None:
        if isinstance(shape, cq.Workplane):
            val = shape.val()
            if not isinstance(val, cq.Shape):
                raise TypeError(f"Expected Workplane containing a Shape, got {type(val).__name__}")
            self._shape: cq.Shape = val
        elif isinstance(shape, cq.Shape):
            self._shape = shape
        else:
            raise TypeError(f"Expected cq.Workplane or cq.Shape, got {type(shape).__name__}")

        # Construct one OCCT classifier per solid (1 for contiguous parts, >1
        # for disconnected compounds such as synthetic floating-region tests)
        # so repeated point classifications amortize topology setup.
        # Keep empty for solid-less shapes (e.g. empty Compound) because
        # BRepClass3d_SolidClassifier on an empty compound classifies points as
        # TopAbs_IN/TopAbs_ON everywhere.
        solids = self._shape.Solids()
        self._classifiers = [BRepClass3d_SolidClassifier(s.wrapped) for s in solids]

    @classmethod
    def ensure(cls, obj: ShapeLike) -> "SolidProbe":
        """Return *obj* unchanged if already a ``SolidProbe``, else wrap it."""
        return obj if isinstance(obj, cls) else cls(obj)

    @property
    def shape(self) -> cq.Shape:
        return self._shape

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
        if t_max <= t_min:
            return []

        ox, oy, oz = float(origin[0]), float(origin[1]), float(origin[2])
        dx, dy, dz = float(direction[0]), float(direction[1]), float(direction[2])
        norm = math.sqrt(dx * dx + dy * dy + dz * dz)
        if norm == 0.0:
            raise ValueError("Ray direction vector must be non-zero")
        ux, uy, uz = dx / norm, dy / norm, dz / norm

        line = gp_Lin(gp_Pnt(ox, oy, oz), gp_Dir(ux, uy, uz))
        inter = BRepIntCurveSurface_Inter()
        inter.Init(self._shape.wrapped, line, tol)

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
