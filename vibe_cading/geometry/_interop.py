# SPDX-License-Identifier: Apache-2.0

"""Zero-copy native CAD backend interop helpers for :class:`Solid`.

This module is the sole allowlisted location in ``vibe_cading/geometry/`` that
may reference ``cadquery`` or ``build123d``, and ONLY inside function bodies
when converting outward (`to_cadquery`, `to_build123d`). Inbound conversion
(`extract_ocp_shape`) inspects ``sys.modules`` first so wrapping an already-
loaded backend object never pulls another backend into memory.
"""

from __future__ import annotations

import math
import sys
from collections.abc import Sequence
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


def extract_ocp_trsf(loc: Any) -> Any:
    """Extract an ``OCP.gp.gp_Trsf`` from a translation vector or native location.

    Accepts a 3-element ``(dx, dy, dz)`` numeric sequence, an ``OCP.gp.gp_Trsf``,
    an ``OCP.TopLoc.TopLoc_Location``, or an already-loaded ``cadquery.Location``
    / ``build123d.Location`` (including ``Pos``/``Rot``) without importing any
    CAD backend.
    """
    from OCP.gp import gp_Trsf, gp_Vec
    from OCP.TopLoc import TopLoc_Location

    # 1. Raw OCP gp_Trsf.
    if isinstance(loc, gp_Trsf):
        return loc

    # 2. Raw OCP TopLoc_Location.
    if isinstance(loc, TopLoc_Location):
        return loc.Transformation()

    # 3. 3-element translation sequence (dx, dy, dz).
    if isinstance(loc, Sequence) and not isinstance(loc, (str, bytes, bytearray)):
        if len(loc) != 3:
            raise ValueError(
                f"Translation loc must be a 3-element sequence (dx, dy, dz), got length {len(loc)}"
            )
        if any(isinstance(c, bool) or not isinstance(c, (int, float)) for c in loc):
            raise TypeError(f"Translation loc elements must be finite numbers, got {loc!r}")
        dx, dy, dz = float(loc[0]), float(loc[1]), float(loc[2])
        if not (math.isfinite(dx) and math.isfinite(dy) and math.isfinite(dz)):
            raise ValueError(f"Translation loc contains non-finite value(s): {loc!r}")
        trsf = gp_Trsf()
        trsf.SetTranslation(gp_Vec(dx, dy, dz))
        return trsf

    # 4. Already-loaded cadquery.Location.
    cq = sys.modules.get("cadquery")
    if cq is not None and isinstance(loc, cq.Location):
        wrapped = getattr(loc, "wrapped", None)
        if isinstance(wrapped, TopLoc_Location):
            return wrapped.Transformation()
        if isinstance(wrapped, gp_Trsf):
            return wrapped

    # 5. Already-loaded build123d.Location (covers Pos / Rot subclasses too).
    bd = sys.modules.get("build123d")
    if bd is not None and isinstance(loc, bd.Location):
        wrapped = getattr(loc, "wrapped", None)
        if isinstance(wrapped, TopLoc_Location):
            return wrapped.Transformation()
        if isinstance(wrapped, gp_Trsf):
            return wrapped

    # 6. Duck-typed .wrapped attribute holding TopLoc_Location or gp_Trsf.
    if hasattr(loc, "wrapped"):
        wrapped = loc.wrapped
        if isinstance(wrapped, TopLoc_Location):
            return wrapped.Transformation()
        if isinstance(wrapped, gp_Trsf):
            return wrapped

    raise TypeError(
        f"Unsupported location type {type(loc).__qualname__}; expected None, "
        "(dx, dy, dz), build123d.Location, cadquery.Location, TopLoc_Location, or gp_Trsf"
    )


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


def to_cadquery_assembly(assembly: Any) -> Any:
    """Convert a :class:`~vibe_cading.geometry.Assembly` into ``cadquery.Assembly``."""
    try:
        import cadquery as cq
    except ImportError as exc:
        raise ImportError(
            "cadquery is required for Assembly.to_cadquery(); install cadquery."
        ) from exc
    from vibe_cading.geometry._color import resolve_color

    cq_asm = cq.Assembly(name=assembly.name)
    for part in assembly.parts:
        r, g, b = resolve_color(part.color)
        cq_asm.add(
            cq.Shape.cast(part.solid.to_ocp()),
            name=part.name,
            color=cq.Color(r, g, b, 1.0),
        )
    return cq_asm


def to_build123d_assembly(assembly: Any) -> Any:
    """Convert a :class:`~vibe_cading.geometry.Assembly` into a labeled ``build123d.Compound``."""
    try:
        import build123d as bd
    except ImportError as exc:
        raise ImportError(
            "build123d is required for Assembly.to_build123d(); install build123d."
        ) from exc
    from vibe_cading.geometry._color import resolve_color

    children = []
    for part in assembly.parts:
        r, g, b = resolve_color(part.color)
        child = bd.Shape.cast(part.solid.to_ocp())
        child.label = part.name
        child.color = bd.Color(r, g, b, 1.0)
        children.append(child)
    return bd.Compound(label=assembly.name, children=children)
