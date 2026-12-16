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

"""Zero-copy native CAD backend interop helpers for :class:`Solid`.

This module is the sole allowlisted location in ``vibe_cading/geometry/`` that
may reference ``cadquery`` or ``build123d``, and ONLY inside function bodies
when converting outward (`to_cadquery`, `to_build123d`). Inbound conversion
(`extract_ocp_shape`) inspects ``sys.modules`` first so wrapping an already-
loaded backend object never pulls another backend into memory.
"""

from __future__ import annotations

import sys
from typing import Any


def _pack_compound(occ_shapes: list[Any]) -> Any:
    """Pack two or more ``TopoDS_Shape`` instances into one ``TopoDS_Compound``."""
    from OCP.BRep import BRep_Builder
    from OCP.TopoDS import TopoDS_Compound

    compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(compound)
    for shp in occ_shapes:
        builder.Add(compound, shp)
    return compound


def extract_ocp_shape(obj: Any) -> Any:
    """Extract an underlying ``OCP.TopoDS.TopoDS_Shape`` without importing backends.

    Raises
    ------
    ValueError
        If *obj* is an empty ``cadquery.Workplane``, empty ``build123d.ShapeList``,
        unbuilt ``build123d.BuildPart``, or null ``TopoDS_Shape``.
    TypeError
        If *obj* is not a supported native shape type.
    """
    from OCP.TopoDS import TopoDS_Shape

    from vibe_cading.geometry.solid import Solid

    # 1. Idempotent Solid check.
    if isinstance(obj, Solid):
        return obj._shape

    # 2. CadQuery Workplane / Shape (only when cadquery is already imported).
    cq = sys.modules.get("cadquery")
    if cq is not None and isinstance(obj, cq.Workplane):
        vals = obj.vals()
        if not vals:
            raise ValueError(
                "Cannot wrap empty cadquery.Workplane; use Solid.empty() explicitly"
            )
        shapes = []
        for item in vals:
            wrapped = getattr(item, "wrapped", None)
            if not isinstance(wrapped, TopoDS_Shape):
                raise TypeError(
                    f"cadquery.Workplane contains non-shape element {type(item).__qualname__}"
                )
            if wrapped.IsNull():
                raise ValueError("Cannot wrap null TopoDS_Shape inside cadquery.Workplane")
            shapes.append(wrapped)
        return shapes[0] if len(shapes) == 1 else _pack_compound(shapes)

    # 3. build123d BuildPart / ShapeList / Shape (only when build123d is already imported).
    bd = sys.modules.get("build123d")
    if bd is not None:
        if isinstance(obj, bd.BuildPart):
            part = getattr(obj, "part", None)
            if part is None:
                raise ValueError(
                    "Cannot wrap unbuilt/empty build123d.BuildPart; use Solid.empty() explicitly"
                )
            wrapped = getattr(part, "wrapped", None)
            if not isinstance(wrapped, TopoDS_Shape) or wrapped.IsNull():
                raise ValueError("build123d.BuildPart has null underlying TopoDS_Shape")
            return wrapped
        if isinstance(obj, bd.ShapeList):
            shapes = []
            for item in obj:
                wrapped = getattr(item, "wrapped", None)
                if isinstance(wrapped, TopoDS_Shape) and not wrapped.IsNull():
                    shapes.append(wrapped)
            if not shapes:
                raise ValueError(
                    "Cannot wrap empty build123d.ShapeList; use Solid.empty() explicitly"
                )
            return shapes[0] if len(shapes) == 1 else _pack_compound(shapes)
        if isinstance(obj, bd.Shape):
            wrapped = getattr(obj, "wrapped", None)
            if not isinstance(wrapped, TopoDS_Shape) or wrapped.IsNull():
                raise ValueError("Cannot wrap null TopoDS_Shape inside build123d.Shape")
            return wrapped

    # 4. Duck-typed .wrapped attribute (e.g. cq.Shape or third-party OCCT wrapper).
    if hasattr(obj, "wrapped"):
        wrapped = obj.wrapped
        if isinstance(wrapped, TopoDS_Shape):
            if wrapped.IsNull():
                raise ValueError(f"{type(obj).__qualname__}.wrapped is a null TopoDS_Shape")
            return wrapped

    # 5. Raw OCP TopoDS_Shape.
    if isinstance(obj, TopoDS_Shape):
        if obj.IsNull():
            raise ValueError("Cannot wrap null TopoDS_Shape")
        return obj

    # 6. Unsupported type.
    raise TypeError(f"Cannot convert {type(obj).__qualname__} to Solid")


def to_cadquery(shape: Any) -> Any:
    """Zero-copy wrap an OCP ``TopoDS_Shape`` into ``cadquery.Workplane``."""
    try:
        import cadquery as cq
    except ImportError as exc:
        raise ImportError(
            "cadquery is required for Solid.to_cadquery(); install cadquery."
        ) from exc
    return cq.Workplane(cq.Shape.cast(shape))


def to_build123d(shape: Any) -> Any:
    """Zero-copy wrap an OCP ``TopoDS_Shape`` into ``build123d.Shape``."""
    try:
        import build123d as bd
    except ImportError as exc:
        raise ImportError(
            "build123d is required for Solid.to_build123d(); install build123d."
        ) from exc
    return bd.Shape.cast(shape)
