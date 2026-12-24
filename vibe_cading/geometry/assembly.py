# SPDX-License-Identifier: Apache-2.0

"""Backend-neutral multi-part assembly builder and exporters.

Provides :class:`AssemblyPart`, :class:`Assembly`, and :func:`as_assembly`
backed purely by :class:`~vibe_cading.geometry.Solid` and lazy OCP calls (zero
``cadquery`` or ``build123d`` imports, zero top-level ``OCP`` imports).
"""

from __future__ import annotations

import hashlib
import inspect
import math
import tempfile
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from vibe_cading.design.intent import (
    BODY_ROLES,
    MATERIAL_FAMILIES,
    BodySpec,
    MaterialIntent,
    MaterialRecommendation,
    coerce_intent,
    embed_intent_in_step_file,
    slugify_part_name,
)
from vibe_cading.geometry._color import DEFAULT_ASSEMBLY_PALETTE, resolve_color
from vibe_cading.geometry.bbox import BBox
from vibe_cading.geometry.glb import pack_glb_bytes
from vibe_cading.geometry.solid import GeometryError, Solid
from vibe_cading.geometry.threemf import pack_3mf_bytes
from vibe_cading.protocols import (
    AssemblyPiece,
    ColorSpec,
)


def _clean_zero(val: float) -> float:
    return 0.0 if val == 0.0 else val


def _validate_vec3(
    vec: Any,
    label: str,
) -> tuple[float, float, float]:
    if (
        not isinstance(vec, Sequence)
        or isinstance(vec, (str, bytes, bytearray))
        or len(vec) != 3
    ):
        raise ValueError(f"{label} must be a 3-element numeric sequence, got {vec!r}")
    out: list[float] = []
    for idx, comp in enumerate(vec):
        if isinstance(comp, bool) or not isinstance(comp, (int, float)):
            raise TypeError(
                f"{label}[{idx}] must be a finite number (not {type(comp).__name__}), got {comp!r}"
            )
        fval = float(comp)
        if not math.isfinite(fval):
            raise ValueError(f"{label}[{idx}] must be finite, got {comp!r}")
        out.append(_clean_zero(fval))
    return (out[0], out[1], out[2])


def _validate_color_spec(color: Any) -> ColorSpec:
    if isinstance(color, str):
        stripped = color.strip()
        if not stripped:
            raise ValueError("color string must not be empty")
        return stripped
    if isinstance(color, Sequence) and not isinstance(color, (bytes, bytearray)):
        if len(color) != 3:
            raise ValueError(f"RGB color must be a 3-element sequence, got {color!r}")
        return _validate_vec3(color, "color")
    raise TypeError(
        f"color must be a CSS/hex string or 3-tuple RGB, got {type(color).__name__}"
    )


def _validate_material_role(role: str | None) -> str | None:
    if role is None:
        return None
    if not isinstance(role, str) or role not in BODY_ROLES:
        raise ValueError(
            f"material_role must be one of {sorted(BODY_ROLES)} or None, got {role!r}"
        )
    return role


def _validate_material_hint(hint: str | None) -> str | None:
    if hint is None:
        return None
    if not isinstance(hint, str) or hint not in MATERIAL_FAMILIES:
        raise ValueError(
            f"material_hint must be one of {sorted(MATERIAL_FAMILIES)} or None, got {hint!r}"
        )
    return hint


def _rotate_vec3_xyz(
    vec: tuple[float, float, float],
    rx_deg: float,
    ry_deg: float,
    rz_deg: float,
) -> tuple[float, float, float]:
    """Rotate a 3D vector sequentially around X, Y, then Z (right-hand CCW, degrees)."""
    x, y, z = vec
    if rx_deg != 0.0:
        rad = math.radians(rx_deg)
        c, s = math.cos(rad), math.sin(rad)
        y, z = y * c - z * s, y * s + z * c
    if ry_deg != 0.0:
        rad = math.radians(ry_deg)
        c, s = math.cos(rad), math.sin(rad)
        x, z = x * c + z * s, -x * s + z * c
    if rz_deg != 0.0:
        rad = math.radians(rz_deg)
        c, s = math.cos(rad), math.sin(rad)
        x, y = x * c - y * s, x * s + y * c
    return (_clean_zero(x), _clean_zero(y), _clean_zero(z))


def _apply_ocp_trsf_to_solid(solid: Solid, trsf: Any) -> Solid:
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform

    builder = BRepBuilderAPI_Transform(solid.to_ocp(), trsf, True)
    if not builder.IsDone():
        raise GeometryError("BRepBuilderAPI_Transform failed while placing assembly part")
    return Solid(builder.Shape())


_MISSING = object()


def _has_static_to_assembly(obj: Any) -> bool:
    """True iff *obj* statically defines a callable ``to_assembly`` attribute."""
    if isinstance(obj, type):
        return False
    if inspect.getattr_static(obj, "to_assembly", _MISSING) is _MISSING:
        return False
    return callable(getattr(obj, "to_assembly", None))


def _has_static_assembly_pieces(obj: Any) -> bool:
    """True iff *obj* statically defines a callable ``assembly_pieces`` attribute.

    Uses :func:`inspect.getattr_static` so dynamic ``__getattr__`` proxies are
    never triggered on Python 3.11 (where ``Protocol.__instancecheck__`` uses
    ``hasattr``/``getattr``).
    """
    if isinstance(obj, type):
        return False
    if inspect.getattr_static(obj, "assembly_pieces", _MISSING) is _MISSING:
        return False
    return callable(getattr(obj, "assembly_pieces", None))


def _has_static_solid(obj: Any) -> bool:
    """True iff *obj* statically defines a non-callable ``solid`` property/attribute.

    Guards against both dynamic ``__getattr__`` proxies (Python 3.11) and
    native backend shapes such as ``build123d.Shape`` that expose a callable
    ``.solid()`` method rather than a ``.solid -> Solid`` property.
    """
    if isinstance(obj, type):
        return False
    raw = inspect.getattr_static(obj, "solid", _MISSING)
    if raw is _MISSING:
        return False
    return not (callable(raw) or isinstance(raw, (staticmethod, classmethod)))


def _apply_ocp_trsf_to_vec3(
    vec: tuple[float, float, float],
    trsf: Any,
) -> tuple[float, float, float]:
    from OCP.gp import gp_Vec

    transformed = gp_Vec(vec[0], vec[1], vec[2]).Transformed(trsf)
    scale = abs(float(trsf.ScaleFactor()))
    inv_scale = (1.0 / scale) if scale > 1e-12 else 1.0
    return (
        _clean_zero(float(transformed.X()) * inv_scale),
        _clean_zero(float(transformed.Y()) * inv_scale),
        _clean_zero(float(transformed.Z()) * inv_scale),
    )


def _is_translation_seq(loc: Any) -> bool:
    return isinstance(loc, Sequence) and not isinstance(loc, (str, bytes, bytearray))


@dataclass(frozen=True, slots=True)
class AssemblyPart:
    """Immutable metadata and geometry record for one piece in an :class:`Assembly`."""

    solid: Solid
    name: str
    color: ColorSpec
    explosion_vector: tuple[float, float, float] | None = None
    material_role: str | None = None
    material_hint: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.solid, Solid):
            raise TypeError(
                f"AssemblyPart.solid must be a Solid, got {type(self.solid).__name__}"
            )
        if self.solid.is_empty:
            raise ValueError("AssemblyPart.solid must not be empty")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("AssemblyPart.name must be a non-empty string")
        object.__setattr__(self, "name", self.name.strip())
        object.__setattr__(self, "color", _validate_color_spec(self.color))
        if self.explosion_vector is not None:
            object.__setattr__(
                self,
                "explosion_vector",
                _validate_vec3(self.explosion_vector, "AssemblyPart.explosion_vector"),
            )
        _validate_material_role(self.material_role)
        _validate_material_hint(self.material_hint)

    def to_piece(self) -> AssemblyPiece:
        """Return the backwards-compatible 3-tuple ``(solid, name, color)``."""
        return (self.solid, self.name, self.color)


class Assembly:
    """Fluent, backend-neutral multi-part assembly builder.

    Implements both :class:`~vibe_cading.protocols.AssemblyProtocol`
    (``assembly_pieces()``) and :class:`~vibe_cading.protocols.PartProtocol`
    (``.solid``) while carrying optional per-piece ``explosion_vector`` (CAD
    Z-up dimensionless multiplier), ``material_role``, and ``material_hint``.
    """

    def __init__(self, name: str = "assembly") -> None:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Assembly name must be a non-empty string")
        self._name: str = name.strip()
        self._parts: list[AssemblyPart] = []
        self._used_names: set[str] = set()

    @property
    def name(self) -> str:
        """Root assembly name."""
        return self._name

    @property
    def parts(self) -> tuple[AssemblyPart, ...]:
        """Ordered immutable tuple of :class:`AssemblyPart` entries."""
        return tuple(self._parts)

    @property
    def pieces(self) -> list[AssemblyPiece]:
        """Ordered list of ``(solid, name, color)`` tuples."""
        return [p.to_piece() for p in self._parts]

    def assembly_pieces(self) -> list[AssemblyPiece]:
        """Satisfy :class:`~vibe_cading.protocols.AssemblyProtocol`."""
        return self.pieces

    @property
    def solid(self) -> Solid:
        """Combined :class:`Solid` (empty, single solid, or multi-body compound)."""
        if not self._parts:
            return Solid.empty()
        if len(self._parts) == 1:
            return self._parts[0].solid
        return Solid.compound(p.solid for p in self._parts)

    def bounding_box(self) -> BBox:
        """Exact B-Rep axis-aligned bounding box of all parts in CAD Z-up mm."""
        if not self._parts:
            raise ValueError("Cannot compute bounding box of an empty Assembly")
        return self.solid.bounding_box()

    def __len__(self) -> int:
        return len(self._parts)

    def __iter__(self) -> Iterator[AssemblyPart]:
        return iter(self._parts)

    def __repr__(self) -> str:
        return f"Assembly(name={self._name!r}, parts={len(self._parts)})"

    def _allocate_unique_name(self, candidate: str, staged_names: set[str]) -> str:
        base = candidate.strip()
        if not base:
            raise ValueError("Part name must be a non-empty string")
        if base not in self._used_names and base not in staged_names:
            staged_names.add(base)
            return base
        suffix = 2
        while True:
            alt = f"{base}_{suffix}"
            if alt not in self._used_names and alt not in staged_names:
                staged_names.add(alt)
                return alt
            suffix += 1

    def add(
        self,
        obj: Any,
        name: str | None = None,
        loc: Any = None,
        color: ColorSpec | None = None,
        *,
        rotation: tuple[float, float, float] | None = None,
        explosion_vector: tuple[float, float, float] | None = None,
        material_role: str | None = None,
        material_hint: str | None = None,
    ) -> Assembly:
        """Add a part, native shape, or sub-assembly to this assembly (fluent).

        Parameters
        ----------
        obj:
            An :class:`Assembly`, :class:`Solid`, :class:`AssemblyProtocol`,
            :class:`PartProtocol`, or native backend shape wrapped lazily via
            :meth:`Solid.from_native`.
        name:
            Optional part name (or prefix ``f"{name}/{child.name}"`` when
            expanding a nested assembly). Collisions are deterministically
            disambiguated (``foo`` -> ``foo_2``, ``foo_3``, ...).
        loc:
            Optional placement applied after *rotation*: ``None``, a 3-element
            ``(dx, dy, dz)`` translation vector in mm, or a native
            ``build123d.Location`` / ``cadquery.Location`` / ``TopLoc_Location``
            / ``gp_Trsf``.
        color:
            Optional CSS3 color name, hex string, or RGB 3-tuple. Defaults to
            cycling :data:`DEFAULT_ASSEMBLY_PALETTE` (or preserving child
            colors when expanding a nested assembly).
        rotation:
            Optional ``(rx_deg, ry_deg, rz_deg)`` applied sequentially around
            X, Y, then Z at the origin before *loc*.
        explosion_vector:
            Optional CAD Z-up dimensionless explosion multiplier ``(dx, dy, dz)``
            scaled by viewer explode distance in mm. When passed explicitly, it
            is interpreted in this assembly's frame; when omitted on a nested
            assembly, each child's ``explosion_vector`` is rotated by *rotation*
            and the rotational component of *loc*.
        material_role:
            Optional role validated against ``BODY_ROLES``.
        material_hint:
            Optional polymer/resin family validated against ``MATERIAL_FAMILIES``.
        """
        if isinstance(obj, type):
            raise TypeError(
                f"Assembly.add() expects an instance, not class {obj.__name__!r}"
            )

        prefix: str | None = None
        if name is not None:
            if not isinstance(name, str) or not name.strip():
                raise ValueError("Assembly.add() name must be a non-empty string or None")
            prefix = name.strip()

        norm_color = _validate_color_spec(color) if color is not None else None
        norm_rot = _validate_vec3(rotation, "rotation") if rotation is not None else None
        norm_exp = (
            _validate_vec3(explosion_vector, "explosion_vector")
            if explosion_vector is not None
            else None
        )
        norm_role = _validate_material_role(material_role)
        norm_hint = _validate_material_hint(material_hint)

        loc_translation: tuple[float, float, float] | None = None
        loc_trsf: Any = None
        if loc is not None:
            if _is_translation_seq(loc):
                loc_translation = _validate_vec3(loc, "loc")
            else:
                from vibe_cading.geometry._interop import extract_ocp_trsf

                loc_trsf = extract_ocp_trsf(loc)

        def _transform_solid(solid: Solid) -> Solid:
            s = solid
            if norm_rot is not None:
                rx, ry, rz = norm_rot
                if rx != 0.0:
                    s = s.rotate("X", rx)
                if ry != 0.0:
                    s = s.rotate("Y", ry)
                if rz != 0.0:
                    s = s.rotate("Z", rz)
            if loc_translation is not None:
                dx, dy, dz = loc_translation
                if dx != 0.0 or dy != 0.0 or dz != 0.0:
                    s = s.translate((dx, dy, dz))
            elif loc_trsf is not None:
                s = _apply_ocp_trsf_to_solid(s, loc_trsf)
            return s

        def _transform_child_exp(
            child_exp: tuple[float, float, float] | None,
        ) -> tuple[float, float, float] | None:
            if norm_exp is not None:
                return norm_exp
            if child_exp is None:
                return None
            vec = child_exp
            if norm_rot is not None:
                vec = _rotate_vec3_xyz(vec, norm_rot[0], norm_rot[1], norm_rot[2])
            if loc_trsf is not None:
                vec = _apply_ocp_trsf_to_vec3(vec, loc_trsf)
            return vec

        staged_parts: list[AssemblyPart] = []
        staged_names: set[str] = set()

        def _stage_from_assembly(sub: Assembly) -> None:
            children = list(sub.parts)
            if not children:
                raise ValueError("Cannot add an empty Assembly")
            for child in children:
                raw_name = f"{prefix}/{child.name}" if prefix is not None else child.name
                unique_name = self._allocate_unique_name(raw_name, staged_names)
                staged_parts.append(
                    AssemblyPart(
                        solid=_transform_solid(child.solid),
                        name=unique_name,
                        color=norm_color if norm_color is not None else child.color,
                        explosion_vector=_transform_child_exp(child.explosion_vector),
                        material_role=(
                            norm_role if norm_role is not None else child.material_role
                        ),
                        material_hint=(
                            norm_hint if norm_hint is not None else child.material_hint
                        ),
                    )
                )

        # 1. Nested Assembly.
        if isinstance(obj, Assembly):
            _stage_from_assembly(obj)
        # 2. Direct Solid.
        elif isinstance(obj, Solid):
            if obj.is_empty:
                raise ValueError("Cannot add an empty Solid to Assembly")
            cand = prefix if prefix is not None else f"part_{len(self._parts) + 1}"
            unique_name = self._allocate_unique_name(cand, staged_names)
            part_color = (
                norm_color
                if norm_color is not None
                else DEFAULT_ASSEMBLY_PALETTE[len(self._parts) % len(DEFAULT_ASSEMBLY_PALETTE)]
            )
            staged_parts.append(
                AssemblyPart(
                    solid=_transform_solid(obj),
                    name=unique_name,
                    color=part_color,
                    explosion_vector=norm_exp,
                    material_role=norm_role,
                    material_hint=norm_hint,
                )
            )
        # 3. Static to_assembly() or AssemblyProtocol (prefer rich .to_assembly() when present).
        elif _has_static_to_assembly(obj) or _has_static_assembly_pieces(obj):
            if _has_static_to_assembly(obj):
                sub_asm = obj.to_assembly()
                if not isinstance(sub_asm, Assembly):
                    raise TypeError(
                        f"{type(obj).__name__}.to_assembly() must return an Assembly, "
                        f"got {type(sub_asm).__name__}"
                    )
                _stage_from_assembly(sub_asm)
            else:
                raw_pieces = list(obj.assembly_pieces())
                if not raw_pieces:
                    raise ValueError(
                        f"{type(obj).__name__}.assembly_pieces() returned no pieces"
                    )
                for idx, item in enumerate(raw_pieces):
                    if not (isinstance(item, (tuple, list)) and len(item) == 3):
                        raise ValueError(
                            f"{type(obj).__name__}.assembly_pieces()[{idx}] must be "
                            f"(solid, name, color), got {item!r}"
                        )
                    p_solid, p_name, p_color = item
                    if not isinstance(p_solid, Solid):
                        raise TypeError(
                            f"{type(obj).__name__}.assembly_pieces()[{idx}][0] must be Solid, "
                            f"got {type(p_solid).__name__}"
                        )
                    if p_solid.is_empty:
                        raise ValueError(
                            f"{type(obj).__name__}.assembly_pieces()[{idx}] solid is empty"
                        )
                    if not isinstance(p_name, str) or not p_name.strip():
                        raise ValueError(
                            f"{type(obj).__name__}.assembly_pieces()[{idx}] name must be "
                            f"a non-empty string, got {p_name!r}"
                        )
                    piece_name = p_name.strip()
                    raw_name = f"{prefix}/{piece_name}" if prefix is not None else piece_name
                    unique_name = self._allocate_unique_name(raw_name, staged_names)
                    staged_parts.append(
                        AssemblyPart(
                            solid=_transform_solid(p_solid),
                            name=unique_name,
                            color=norm_color if norm_color is not None else p_color,
                            explosion_vector=norm_exp,
                            material_role=norm_role,
                            material_hint=norm_hint,
                        )
                    )
        # 4. PartProtocol (static non-callable .solid property/attribute).
        elif _has_static_solid(obj):
            p_solid = obj.solid
            if not isinstance(p_solid, Solid):
                raise TypeError(
                    f"Expected {type(obj).__name__}.solid to be a Solid, "
                    f"got {type(p_solid).__name__}"
                )
            if p_solid.is_empty:
                raise ValueError(f"{type(obj).__name__}.solid is empty")
            cand = prefix if prefix is not None else type(obj).__name__
            unique_name = self._allocate_unique_name(cand, staged_names)
            part_color = (
                norm_color
                if norm_color is not None
                else DEFAULT_ASSEMBLY_PALETTE[len(self._parts) % len(DEFAULT_ASSEMBLY_PALETTE)]
            )
            staged_parts.append(
                AssemblyPart(
                    solid=_transform_solid(p_solid),
                    name=unique_name,
                    color=part_color,
                    explosion_vector=norm_exp,
                    material_role=norm_role,
                    material_hint=norm_hint,
                )
            )
        # 5. Native CAD backend shape fallback.
        else:
            wrapped = Solid.from_native(obj)
            if wrapped.is_empty:
                raise ValueError("Cannot add an empty native shape to Assembly")
            cand = prefix if prefix is not None else f"part_{len(self._parts) + 1}"
            unique_name = self._allocate_unique_name(cand, staged_names)
            part_color = (
                norm_color
                if norm_color is not None
                else DEFAULT_ASSEMBLY_PALETTE[len(self._parts) % len(DEFAULT_ASSEMBLY_PALETTE)]
            )
            staged_parts.append(
                AssemblyPart(
                    solid=_transform_solid(wrapped),
                    name=unique_name,
                    color=part_color,
                    explosion_vector=norm_exp,
                    material_role=norm_role,
                    material_hint=norm_hint,
                )
            )

        # Commit atomically once every part has validated and transformed.
        self._parts.extend(staged_parts)
        self._used_names.update(staged_names)
        return self

    def explode(self, distance_mm: float) -> Assembly:
        """Return a new :class:`Assembly` with parts translated along ``explosion_vector``."""
        if isinstance(distance_mm, bool) or not isinstance(distance_mm, (int, float)):
            raise TypeError(
                f"distance_mm must be a finite number, got {type(distance_mm).__name__}"
            )
        dist = float(distance_mm)
        if not math.isfinite(dist):
            raise ValueError(f"distance_mm must be finite, got {distance_mm!r}")

        exploded = Assembly(name=self._name)
        for part in self._parts:
            moved = part.solid
            if part.explosion_vector is not None and dist != 0.0:
                vx, vy, vz = part.explosion_vector
                dx, dy, dz = vx * dist, vy * dist, vz * dist
                if dx != 0.0 or dy != 0.0 or dz != 0.0:
                    moved = part.solid.translate((dx, dy, dz))
            exploded._parts.append(
                AssemblyPart(
                    solid=moved,
                    name=part.name,
                    color=part.color,
                    explosion_vector=part.explosion_vector,
                    material_role=part.material_role,
                    material_hint=part.material_hint,
                )
            )
            exploded._used_names.add(part.name)
        return exploded

    def to_glb_bytes(
        self,
        *,
        tolerance: float = 0.03,
        angular_tolerance: float = 0.1,
        generator: str = "vibe-cading assembly",
    ) -> tuple[bytes, dict[str, Any]]:
        """Tessellate all parts into a multi-node binary glTF 2.0 (``.glb``) payload.

        Attaches per-part metadata under ``node.extras["vibe_cading"]`` when
        any of ``explosion_vector``, ``material_role``, or ``material_hint``
        is set. ``explosion_vector`` is rotated from CAD Z-up ``(dx, dy, dz)``
        into glTF Y-up ``[dx, dz, -dy]`` to match node vertex coordinates.
        """
        if not self._parts:
            raise ValueError("Cannot export empty Assembly to GLB")

        packed_parts: list[
            tuple[
                list[tuple[float, float, float]],
                list[tuple[int, int, int]],
                str,
                tuple[float, float, float],
                BBox,
            ]
        ] = []
        extras_list: list[dict[str, Any] | None] = []
        has_any_extras = False

        for part in self._parts:
            verts, tris = part.solid.tessellate(
                tolerance=tolerance,
                angular_tolerance=angular_tolerance,
            )
            if not verts or not tris:
                raise ValueError(
                    f"Assembly part {part.name!r} tessellated to an empty mesh"
                )
            rgb = resolve_color(part.color)
            bb = part.solid.bounding_box()
            packed_parts.append((verts, tris, part.name, rgb, bb))

            vibe_meta: dict[str, Any] = {}
            if part.explosion_vector is not None:
                dx, dy, dz = part.explosion_vector
                vibe_meta["explosion_vector"] = [
                    _clean_zero(float(dx)),
                    _clean_zero(float(dz)),
                    _clean_zero(float(-dy)),
                ]
            if part.material_role is not None:
                vibe_meta["material_role"] = part.material_role
            if part.material_hint is not None:
                vibe_meta["material_hint"] = part.material_hint

            if vibe_meta:
                extras_list.append({"vibe_cading": vibe_meta})
                has_any_extras = True
            else:
                extras_list.append(None)

        return pack_glb_bytes(
            packed_parts,
            generator=generator,
            part_extras=extras_list if has_any_extras else None,
        )

    def export_glb(
        self,
        path: str | Path,
        *,
        tolerance: float = 0.03,
        angular_tolerance: float = 0.1,
    ) -> Path:
        """Write this assembly as a multi-node binary glTF 2.0 (``.glb``) file."""
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        glb_bytes, _meta = self.to_glb_bytes(
            tolerance=tolerance,
            angular_tolerance=angular_tolerance,
        )
        out.write_bytes(glb_bytes)
        return out

    def export_3mf(
        self,
        path: str | Path,
        *,
        tolerance: float = 0.03,
        angular_tolerance: float = 0.1,
        intent: Any = None,
        embed_step: bool = False,
        group_components: bool = True,
        source_step_bytes: bytes | None = None,
    ) -> Path:
        """Export this assembly to a Z-up mm ``.3mf`` archive preserving part names & colors."""
        if not self._parts:
            raise ValueError("Cannot export empty Assembly to 3MF")

        validated_intent = coerce_intent(intent) if intent is not None else None
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)

        packed_parts: list[
            tuple[
                list[tuple[float, float, float]],
                list[tuple[int, int, int]],
                str,
                tuple[float, float, float],
                BBox,
            ]
        ] = []
        for part in self._parts:
            verts, tris = part.solid.tessellate(
                tolerance=tolerance,
                angular_tolerance=angular_tolerance,
            )
            if not verts or not tris:
                raise ValueError(
                    f"Assembly part {part.name!r} tessellated to an empty mesh"
                )
            packed_parts.append(
                (verts, tris, part.name, resolve_color(part.color), part.solid.bounding_box())
            )

        step_bytes: bytes | None = (
            bytes(source_step_bytes) if source_step_bytes is not None else None
        )
        if embed_step and step_bytes is None:
            step_intent = validated_intent
            if (
                step_intent is not None
                and step_intent.geometry_ref is not None
                and step_intent.geometry_ref.source_sha256 is not None
            ):
                step_intent = replace(
                    step_intent,
                    geometry_ref=replace(step_intent.geometry_ref, source_sha256=None),
                )
            with tempfile.TemporaryDirectory() as tmp_dir:
                tmp_step = Path(tmp_dir) / "source.step"
                self.export_step(tmp_step, intent=step_intent)
                step_bytes = tmp_step.read_bytes()

        threemf_intent = validated_intent
        if (
            step_bytes is not None
            and threemf_intent is not None
            and threemf_intent.geometry_ref is not None
        ):
            step_sha = hashlib.sha256(step_bytes).hexdigest()
            threemf_intent = replace(
                threemf_intent,
                geometry_ref=replace(threemf_intent.geometry_ref, source_sha256=step_sha),
            )

        archive_bytes, _meta = pack_3mf_bytes(
            packed_parts,
            intent=threemf_intent,
            source_step_bytes=step_bytes,
            group_components=group_components,
            assembly_name=self._name,
        )
        out.write_bytes(archive_bytes)
        return out

    def export_step(
        self,
        path: str | Path,
        *,
        intent: Any = None,
    ) -> Path:
        """Write an AP214 XCAF STEP assembly in millimetres preserving names & colors."""
        if not self._parts:
            raise ValueError("Cannot export empty Assembly to STEP")

        validated_intent = coerce_intent(intent) if intent is not None else None
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)

        from OCP import Quantity as _ocp_quantity
        from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
        from OCP.IFSelect import IFSelect_RetDone
        from OCP.Interface import Interface_Static
        from OCP.Quantity import Quantity_Color, Quantity_TOC_RGB
        from OCP.STEPCAFControl import STEPCAFControl_Writer
        from OCP.STEPControl import STEPControl_AsIs
        from OCP.TCollection import TCollection_ExtendedString
        from OCP.TDataStd import TDataStd_Name
        from OCP.TDocStd import TDocStd_Document
        from OCP.TopLoc import TopLoc_Location
        from OCP.XCAFDoc import (
            XCAFDoc_ColorGen,
            XCAFDoc_ColorSurf,
            XCAFDoc_DocumentTool,
        )

        from vibe_cading.geometry.io import _silence_occt_messenger

        _silence_occt_messenger()
        Interface_Static.SetCVal_s("xstep.cascade.unit", "MM")
        Interface_Static.SetCVal_s("write.step.unit", "MM")

        # Prefer sRGB so CSS/hex RGB tuples round-trip without OCCT gamma skew.
        color_type = getattr(_ocp_quantity, "Quantity_TOC_sRGB", Quantity_TOC_RGB)

        doc = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
        shape_tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
        color_tool = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())

        asm_label = shape_tool.NewShape()
        TDataStd_Name.Set_s(asm_label, TCollection_ExtendedString(self._name))

        for part in self._parts:
            r, g, b = resolve_color(part.color)
            # Copy underlying shape so duplicate Solid instances still get distinct
            # named/colored product entries inside the XCAF document.
            copied_shape = BRepBuilderAPI_Copy(part.solid.to_ocp()).Shape()
            part_label = shape_tool.AddShape(copied_shape, False)
            TDataStd_Name.Set_s(part_label, TCollection_ExtendedString(part.name))
            qcolor = Quantity_Color(r, g, b, color_type)
            color_tool.SetColor(part_label, qcolor, XCAFDoc_ColorSurf)
            color_tool.SetColor(part_label, qcolor, XCAFDoc_ColorGen)

            comp_label = shape_tool.AddComponent(asm_label, part_label, TopLoc_Location())
            TDataStd_Name.Set_s(comp_label, TCollection_ExtendedString(part.name))
            color_tool.SetColor(comp_label, qcolor, XCAFDoc_ColorSurf)
            color_tool.SetColor(comp_label, qcolor, XCAFDoc_ColorGen)

        shape_tool.UpdateAssemblies()

        writer = STEPCAFControl_Writer()
        writer.SetNameMode(True)
        writer.SetColorMode(True)
        if not writer.Transfer(doc, STEPControl_AsIs):
            raise GeometryError(f"STEPCAFControl_Writer.Transfer failed for {out}")
        write_status = writer.Write(str(out))
        if write_status != IFSelect_RetDone:
            raise GeometryError(
                f"STEPCAFControl_Writer.Write failed for {out} (status={write_status})"
            )

        if validated_intent is not None:
            embed_intent_in_step_file(out, validated_intent)
        return out

    def export_stl(
        self,
        path: str | Path,
        *,
        tolerance: float = 0.03,
        angular_tolerance: float = 0.1,
        ascii: bool = False,
    ) -> Path:
        """Export this assembly's combined geometry to an STL mesh file."""
        if not self._parts:
            raise ValueError("Cannot export empty Assembly to STL")
        return self.solid.export_stl(
            path,
            tolerance=tolerance,
            angular_tolerance=angular_tolerance,
            ascii=ascii,
        )

    def to_cadquery(self) -> Any:
        """Convert this assembly to a ``cadquery.Assembly`` (lazy import)."""
        from vibe_cading.geometry._interop import to_cadquery_assembly

        return to_cadquery_assembly(self)

    def to_build123d(self) -> Any:
        """Convert this assembly to a labeled ``build123d.Compound`` (lazy import)."""
        from vibe_cading.geometry._interop import to_build123d_assembly

        return to_build123d_assembly(self)

    def to_body_specs(self) -> tuple[BodySpec, ...]:
        """Synthesize :class:`~vibe_cading.design.intent.BodySpec` entries for each part."""
        specs: list[BodySpec] = []
        seen_ids: set[str] = set()
        for part in self._parts:
            base_slug = slugify_part_name(part.name)
            slug = base_slug
            if slug in seen_ids:
                suffix = 2
                while f"{base_slug}_{suffix}" in seen_ids:
                    suffix += 1
                slug = f"{base_slug}_{suffix}"
            seen_ids.add(slug)

            role = part.material_role or "structural"
            mat_override: MaterialIntent | None = None
            if part.material_hint is not None:
                mat_override = MaterialIntent(
                    recommended=(
                        MaterialRecommendation(
                            family=part.material_hint,
                            reason=(
                                f"Assembly part {part.name!r} specifies "
                                f"material hint {part.material_hint}."
                            ),
                            strength="prefer",
                        ),
                    )
                )
            specs.append(
                BodySpec(
                    id=slug,
                    name=part.name,
                    role=role,  # type: ignore[arg-type]
                    material_override=mat_override,
                )
            )
        return tuple(specs)


def as_assembly(obj: Any, *, name: str | None = None) -> Assembly | None:
    """Coerce an assembly-capable instance to :class:`Assembly`, or return ``None``."""
    if isinstance(obj, type):
        return None
    if isinstance(obj, Assembly):
        return obj
    if _has_static_to_assembly(obj):
        result = obj.to_assembly()
        if not isinstance(result, Assembly):
            raise TypeError(
                f"{type(obj).__name__}.to_assembly() must return an Assembly, "
                f"got {type(result).__name__}"
            )
        return result
    if _has_static_assembly_pieces(obj):
        asm_name = name.strip() if isinstance(name, str) and name.strip() else type(obj).__name__
        asm = Assembly(name=asm_name)
        asm.add(obj)
        return asm
    return None


__all__ = [
    "Assembly",
    "AssemblyPart",
    "as_assembly",
]
