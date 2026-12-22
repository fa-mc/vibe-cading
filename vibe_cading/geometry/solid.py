# SPDX-License-Identifier: Apache-2.0

"""Immutable pure-OCP 3D geometry handle at component and tool boundaries."""

from __future__ import annotations

import math
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Literal

from vibe_cading.geometry.bbox import BBox


class GeometryError(RuntimeError):
    """Raised when an OCCT geometric operation (boolean, export, tessellation) fails."""


_AXIS_VECTORS: dict[str, tuple[float, float, float]] = {
    "X": (1.0, 0.0, 0.0),
    "Y": (0.0, 1.0, 0.0),
    "Z": (0.0, 0.0, 1.0),
}

_PLANE_NORMALS: dict[str, tuple[float, float, float]] = {
    "XY": (0.0, 0.0, 1.0),
    "YX": (0.0, 0.0, 1.0),
    "XZ": (0.0, 1.0, 0.0),
    "ZX": (0.0, 1.0, 0.0),
    "YZ": (1.0, 0.0, 0.0),
    "ZY": (1.0, 0.0, 0.0),
}


def _is_empty_occ_shape(occ_shape: Any) -> bool:
    """True iff *occ_shape* contains zero non-compound topological sub-shapes."""
    from OCP.TopAbs import (
        TopAbs_EDGE,
        TopAbs_FACE,
        TopAbs_SHELL,
        TopAbs_SOLID,
        TopAbs_VERTEX,
        TopAbs_WIRE,
    )
    from OCP.TopExp import TopExp_Explorer

    if occ_shape is None or occ_shape.IsNull():
        return True
    for shape_type in (
        TopAbs_SOLID,
        TopAbs_SHELL,
        TopAbs_FACE,
        TopAbs_WIRE,
        TopAbs_EDGE,
        TopAbs_VERTEX,
    ):
        if TopExp_Explorer(occ_shape, shape_type).More():
            return False
    return True


def _tessellate_occ_shape(
    occ_shape: Any,
    tolerance: float = 0.03,
    angular_tolerance: float = 0.1,
) -> tuple[list[tuple[float, float, float]], list[tuple[int, int, int]]]:
    """Triangulate any ``TopoDS_Shape`` into outward-wound ``(vertices, triangles)``."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS

    if _is_empty_occ_shape(occ_shape):
        return ([], [])

    BRepMesh_IncrementalMesh(
        occ_shape, float(tolerance), True, float(angular_tolerance), True
    )

    vertices: list[tuple[float, float, float]] = []
    triangles: list[tuple[int, int, int]] = []
    offset = 0

    explorer = TopExp_Explorer(occ_shape, TopAbs_FACE)
    while explorer.More():
        face = TopoDS.Face_s(explorer.Current())
        loc = TopLoc_Location()
        poly = BRep_Tool.Triangulation_s(face, loc)
        if poly is not None:
            trsf = loc.Transformation()
            reverse = face.Orientation() == TopAbs_REVERSED
            nb_nodes = poly.NbNodes()
            for i in range(1, nb_nodes + 1):
                pt = poly.Node(i).Transformed(trsf)
                vertices.append((float(pt.X()), float(pt.Y()), float(pt.Z())))

            for i in range(1, poly.NbTriangles() + 1):
                tri = poly.Triangle(i)
                n1 = tri.Value(1) - 1 + offset
                n2 = tri.Value(2) - 1 + offset
                n3 = tri.Value(3) - 1 + offset
                triangles.append((n1, n3, n2) if reverse else (n1, n2, n3))

            offset += nb_nodes
        explorer.Next()

    return (vertices, triangles)


def _norm_vec3(
    vec: tuple[float, float, float], label: str
) -> tuple[float, float, float]:
    if not isinstance(vec, (tuple, list)) or len(vec) != 3:
        raise ValueError(f"{label} must be a 3-element tuple, got {vec!r}")
    return (float(vec[0]), float(vec[1]), float(vec[2]))


class Solid:
    """Immutable, backend-neutral 3D geometry boundary object."""

    __slots__ = ("_shape",)

    def __init__(self, shape: Any) -> None:
        from OCP.TopoDS import TopoDS_Shape

        if shape is None:
            raise ValueError("Cannot construct Solid from None")
        if not isinstance(shape, TopoDS_Shape):
            raise TypeError(
                f"Solid() expects an OCP TopoDS_Shape, got {type(shape).__qualname__}; "
                "use Solid.from_native() to wrap backend objects"
            )
        if shape.IsNull():
            raise ValueError("Cannot construct Solid from a null TopoDS_Shape")
        self._shape = shape

    def __repr__(self) -> str:
        if self.is_empty:
            return "Solid(empty=True)"
        return f"Solid(solids={self.solid_count})"

    # --- Constructors & Native Interop -------------------------------------

    @classmethod
    def empty(cls) -> Solid:
        """Return a valid empty :class:`Solid` backed by an empty ``TopoDS_Compound``."""
        from OCP.BRep import BRep_Builder
        from OCP.TopoDS import TopoDS_Compound

        compound = TopoDS_Compound()
        BRep_Builder().MakeCompound(compound)
        return cls(compound)

    @classmethod
    def compound(cls, items: Iterable[Solid]) -> Solid:
        """Combine 1+ :class:`Solid` instances into a multi-body ``TopoDS_Compound``."""
        from OCP.BRep import BRep_Builder
        from OCP.TopoDS import TopoDS_Compound

        item_list = list(items)
        if not item_list:
            raise ValueError("Solid.compound() requires at least one Solid")

        non_empty: list[Solid] = []
        for item in item_list:
            if not isinstance(item, Solid):
                raise TypeError(
                    f"Solid.compound() expects Solid items, got {type(item).__qualname__}"
                )
            if not item.is_empty:
                non_empty.append(item)

        if not non_empty:
            raise ValueError("Solid.compound() received only empty Solid instances")

        compound = TopoDS_Compound()
        builder = BRep_Builder()
        builder.MakeCompound(compound)
        for item in non_empty:
            builder.Add(compound, item._shape)
        return cls(compound)

    @classmethod
    def from_native(cls, obj: Any) -> Solid:
        """Zero-copy wrap of a ``Solid``, native backend handle, or ``TopoDS_Shape``."""
        if isinstance(obj, Solid):
            return obj
        from vibe_cading.geometry._interop import extract_ocp_shape

        return cls(extract_ocp_shape(obj))

    def to_ocp(self) -> Any:
        """Return the underlying ``OCP.TopoDS.TopoDS_Shape`` (zero-copy)."""
        return self._shape

    def to_cadquery(self) -> Any:
        """Return a ``cadquery.Workplane`` wrapping this shape (zero-copy, lazy)."""
        from vibe_cading.geometry._interop import to_cadquery

        return to_cadquery(self._shape)

    def to_build123d(self) -> Any:
        """Return a ``build123d.Shape`` wrapping this shape (zero-copy, lazy)."""
        from vibe_cading.geometry._interop import to_build123d

        return to_build123d(self._shape)

    # --- Rigid Transforms --------------------------------------------------

    def translate(self, vec: tuple[float, float, float]) -> Solid:
        """Return a translated copy shifted by ``(dx, dy, dz)`` mm."""
        dx, dy, dz = _norm_vec3(vec, "vec")
        if self.is_empty:
            return Solid.empty()

        from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
        from OCP.gp import gp_Trsf, gp_Vec

        trsf = gp_Trsf()
        trsf.SetTranslation(gp_Vec(dx, dy, dz))
        builder = BRepBuilderAPI_Transform(self._shape, trsf, True)
        if not builder.IsDone():
            raise GeometryError("BRepBuilderAPI_Transform translation failed")
        return Solid(builder.Shape())

    def rotate(
        self,
        axis: Literal["X", "Y", "Z"] | tuple[float, float, float],
        angle_deg: float,
        origin: tuple[float, float, float] = (0.0, 0.0, 0.0),
    ) -> Solid:
        """Return a rotated copy (right-hand CCW around *axis* in degrees)."""
        if isinstance(axis, str):
            key = axis.upper()
            if key not in _AXIS_VECTORS:
                raise ValueError(
                    f"Unknown rotation axis {axis!r}; expected 'X', 'Y', 'Z', or (x, y, z)"
                )
            ax, ay, az = _AXIS_VECTORS[key]
        else:
            ax, ay, az = _norm_vec3(axis, "axis")
            if math.sqrt(ax * ax + ay * ay + az * az) == 0.0:
                raise ValueError("Rotation axis vector must be non-zero")

        ox, oy, oz = _norm_vec3(origin, "origin")
        if self.is_empty:
            return Solid.empty()

        from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
        from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf

        trsf = gp_Trsf()
        trsf.SetRotation(
            gp_Ax1(gp_Pnt(ox, oy, oz), gp_Dir(ax, ay, az)),
            math.radians(float(angle_deg)),
        )
        builder = BRepBuilderAPI_Transform(self._shape, trsf, True)
        if not builder.IsDone():
            raise GeometryError("BRepBuilderAPI_Transform rotation failed")
        return Solid(builder.Shape())

    def mirror(
        self,
        plane: Literal["XY", "YX", "XZ", "ZX", "YZ", "ZY"] | tuple[float, float, float] = "XY",
        origin: tuple[float, float, float] = (0.0, 0.0, 0.0),
    ) -> Solid:
        """Return a mirrored copy across *plane* anchored at *origin*."""
        if isinstance(plane, str):
            key = plane.upper()
            if key not in _PLANE_NORMALS:
                raise ValueError(
                    f"Unknown mirror plane {plane!r}; expected 'XY'/'XZ'/'YZ' or normal vector"
                )
            nx, ny, nz = _PLANE_NORMALS[key]
        else:
            nx, ny, nz = _norm_vec3(plane, "plane")
            if math.sqrt(nx * nx + ny * ny + nz * nz) == 0.0:
                raise ValueError("Mirror plane normal vector must be non-zero")

        ox, oy, oz = _norm_vec3(origin, "origin")
        if self.is_empty:
            return Solid.empty()

        from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
        from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf

        trsf = gp_Trsf()
        trsf.SetMirror(gp_Ax2(gp_Pnt(ox, oy, oz), gp_Dir(nx, ny, nz)))
        builder = BRepBuilderAPI_Transform(self._shape, trsf, True)
        if not builder.IsDone():
            raise GeometryError("BRepBuilderAPI_Transform mirror failed")
        return Solid(builder.Shape())

    # --- CSG Booleans ------------------------------------------------------

    def _boolean_op(
        self, other: Solid, op_name: str, op_cls: Any, *, clean: bool = True
    ) -> Solid:
        from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy

        other_shape = (
            BRepBuilderAPI_Copy(other._shape).Shape()
            if self._shape.IsSame(other._shape)
            else other._shape
        )
        op = op_cls(self._shape, other_shape)
        if not op.IsDone():
            raise GeometryError(f"OCCT {op_name} boolean operation failed")
        res = op.Shape()
        if _is_empty_occ_shape(res):
            return Solid.empty()
        if clean:
            from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain

            upgrader = ShapeUpgrade_UnifySameDomain(res, True, True, True)
            upgrader.AllowInternalEdges(False)
            upgrader.Build()
            unified = upgrader.Shape()
            if unified is not None and not unified.IsNull():
                res = unified
        return Solid(res)

    def union(self, other: Solid, *, clean: bool = True) -> Solid:
        """Boolean fuse ``self ∪ other``."""
        if not isinstance(other, Solid):
            raise TypeError(
                f"Solid.union() expects a Solid, got {type(other).__qualname__}"
            )
        if self.is_empty:
            return other
        if other.is_empty:
            return self

        from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse

        return self._boolean_op(other, "union", BRepAlgoAPI_Fuse, clean=clean)

    def cut(self, other: Solid, *, clean: bool = True) -> Solid:
        """Boolean subtraction ``self \\ other``."""
        if not isinstance(other, Solid):
            raise TypeError(
                f"Solid.cut() expects a Solid, got {type(other).__qualname__}"
            )
        if self.is_empty or other.is_empty:
            return self

        from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut

        return self._boolean_op(other, "cut", BRepAlgoAPI_Cut, clean=clean)

    def intersect(self, other: Solid, *, clean: bool = True) -> Solid:
        """Boolean common ``self ∩ other``."""
        if not isinstance(other, Solid):
            raise TypeError(
                f"Solid.intersect() expects a Solid, got {type(other).__qualname__}"
            )
        if self.is_empty or other.is_empty:
            return Solid.empty()

        from OCP.BRepAlgoAPI import BRepAlgoAPI_Common

        return self._boolean_op(other, "intersect", BRepAlgoAPI_Common, clean=clean)

    # --- Inspection --------------------------------------------------------

    @property
    def is_empty(self) -> bool:
        """True iff this shape contains no non-compound geometry."""
        return _is_empty_occ_shape(self._shape)

    @property
    def solid_count(self) -> int:
        """Number of unique ``TopAbs_SOLID`` sub-shapes."""
        if self.is_empty:
            return 0
        from OCP.TopAbs import TopAbs_SOLID
        from OCP.TopExp import TopExp
        from OCP.TopTools import TopTools_IndexedMapOfShape

        shape_map = TopTools_IndexedMapOfShape()
        TopExp.MapShapes_s(self._shape, TopAbs_SOLID, shape_map)
        return shape_map.Extent()

    def solids(self) -> tuple[Solid, ...]:
        """Return a tuple of individual single-body :class:`Solid` wrappers."""
        if self.is_empty:
            return ()
        from OCP.TopAbs import TopAbs_SOLID
        from OCP.TopExp import TopExp
        from OCP.TopTools import TopTools_IndexedMapOfShape

        shape_map = TopTools_IndexedMapOfShape()
        TopExp.MapShapes_s(self._shape, TopAbs_SOLID, shape_map)
        return tuple(Solid(shape_map.FindKey(i)) for i in range(1, shape_map.Extent() + 1))

    @property
    def volume(self) -> float:
        """Total solid volume in mm³ (``0.0`` when empty)."""
        if self.is_empty:
            return 0.0
        from OCP.BRepGProp import BRepGProp
        from OCP.GProp import GProp_GProps

        props = GProp_GProps()
        BRepGProp.VolumeProperties_s(self._shape, props)
        return float(props.Mass())

    @property
    def area(self) -> float:
        """Total surface area in mm² (``0.0`` when empty)."""
        if self.is_empty:
            return 0.0
        from OCP.BRepGProp import BRepGProp
        from OCP.GProp import GProp_GProps

        props = GProp_GProps()
        BRepGProp.SurfaceProperties_s(self._shape, props)
        return float(props.Mass())

    @property
    def center_of_mass(self) -> tuple[float, float, float]:
        """Center of mass ``(x, y, z)`` in mm."""
        if self.is_empty:
            raise ValueError("Cannot compute center_of_mass of an empty Solid")
        from OCP.BRepGProp import BRepGProp
        from OCP.GProp import GProp_GProps

        props = GProp_GProps()
        BRepGProp.VolumeProperties_s(self._shape, props)
        if props.Mass() == 0.0:
            raise ValueError("Cannot compute center_of_mass when volume is 0.0")
        com = props.CentreOfMass()
        return (float(com.X()), float(com.Y()), float(com.Z()))

    def bounding_box(self) -> BBox:
        """Compute exact B-Rep axis-aligned bounding box via ``BRepBndLib.AddOptimal_s``."""
        if self.is_empty:
            raise ValueError("Cannot compute bounding box of an empty Solid")
        from OCP.Bnd import Bnd_Box
        from OCP.BRepBndLib import BRepBndLib

        bnd_box = Bnd_Box()
        BRepBndLib.AddOptimal_s(self._shape, bnd_box, False)
        if bnd_box.IsVoid():
            raise ValueError("Cannot compute bounding box of an empty Solid")
        xmin, ymin, zmin, xmax, ymax, zmax = bnd_box.Get()
        return BBox(
            xmin=float(xmin),
            ymin=float(ymin),
            zmin=float(zmin),
            xmax=float(xmax),
            ymax=float(ymax),
            zmax=float(zmax),
        )

    # --- Tessellation & Export ---------------------------------------------

    def tessellate(
        self,
        tolerance: float = 0.03,
        angular_tolerance: float = 0.1,
    ) -> tuple[list[tuple[float, float, float]], list[tuple[int, int, int]]]:
        """Return outward-wound ``(vertices, triangles)`` mesh with 0-based indices."""
        return _tessellate_occ_shape(
            self._shape,
            tolerance=tolerance,
            angular_tolerance=angular_tolerance,
        )

    def export_step(
        self,
        path: str | Path,
        *,
        intent: Any = None,
    ) -> Path:
        """Export this solid to an AP214 STEP file in millimetres."""
        from vibe_cading.geometry.io import export_step

        return export_step(self, path, intent=intent)

    def export_3mf(
        self,
        path: str | Path,
        *,
        tolerance: float = 0.03,
        angular_tolerance: float = 0.1,
        name: str | None = None,
        color: tuple[float, float, float] | None = None,
        intent: Any = None,
        embed_step: bool = False,
        group_components: bool = True,
        source_step_bytes: bytes | None = None,
    ) -> Path:
        """Export this solid to a Z-up mm 3MF archive with optional intent metadata."""
        from vibe_cading.geometry.io import export_3mf

        return export_3mf(
            self,
            path,
            tolerance=tolerance,
            angular_tolerance=angular_tolerance,
            name=name,
            color=color,
            intent=intent,
            embed_step=embed_step,
            group_components=group_components,
            source_step_bytes=source_step_bytes,
        )

    def export_stl(
        self,
        path: str | Path,
        *,
        tolerance: float = 0.03,
        angular_tolerance: float = 0.1,
        ascii: bool = False,
    ) -> Path:
        """Export this solid to an STL mesh file."""
        from vibe_cading.geometry.io import export_stl

        return export_stl(
            self,
            path,
            tolerance=tolerance,
            angular_tolerance=angular_tolerance,
            ascii=ascii,
        )

    def to_svg(
        self,
        projection_dir: tuple[float, float, float] | str = "iso_ne",
        *,
        show_hidden: bool = True,
        fix_viewport: bool = True,
        round_dp: int | None = 3,
        width: float = 400.0,
        height: float = 400.0,
        margin_left: float = 200.0,
        margin_top: float = 20.0,
        stroke_width: float = 0.25,
        stroke_color: tuple[int, int, int] = (0, 0, 0),
        hidden_color: tuple[int, int, int] = (160, 160, 160),
        show_axes: bool = False,
        focus: float | None = None,
    ) -> str:
        """Render a canonical pure-OCP HLR projection as an SVG string."""
        from vibe_cading.geometry.svg import render_svg

        return render_svg(
            self,
            projection_dir=projection_dir,
            show_hidden=show_hidden,
            fix_viewport=fix_viewport,
            round_dp=round_dp,
            width=width,
            height=height,
            margin_left=margin_left,
            margin_top=margin_top,
            stroke_width=stroke_width,
            stroke_color=stroke_color,
            hidden_color=hidden_color,
            show_axes=show_axes,
            focus=focus,
        )

    def export_svg(
        self,
        path: str | Path,
        projection_dir: tuple[float, float, float] | str = "iso_ne",
        *,
        show_hidden: bool = True,
        fix_viewport: bool = True,
        round_dp: int | None = 3,
        width: float = 400.0,
        height: float = 400.0,
        margin_left: float = 200.0,
        margin_top: float = 20.0,
        stroke_width: float = 0.25,
        stroke_color: tuple[int, int, int] = (0, 0, 0),
        hidden_color: tuple[int, int, int] = (160, 160, 160),
        show_axes: bool = False,
        focus: float | None = None,
    ) -> Path:
        """Write a canonical pure-OCP HLR projection SVG to *path*."""
        from vibe_cading.geometry.svg import export_svg

        return export_svg(
            self,
            path,
            projection_dir=projection_dir,
            show_hidden=show_hidden,
            fix_viewport=fix_viewport,
            round_dp=round_dp,
            width=width,
            height=height,
            margin_left=margin_left,
            margin_top=margin_top,
            stroke_width=stroke_width,
            stroke_color=stroke_color,
            hidden_color=hidden_color,
            show_axes=show_axes,
            focus=focus,
        )
