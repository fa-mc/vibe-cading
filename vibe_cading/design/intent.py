# SPDX-License-Identifier: Apache-2.0

"""Pure-stdlib Manufacturing Intent Contract (v1.0), JSON Schema, and carriers.

Defines the CAD-agnostic, slicer-agnostic ``ManufacturingIntent`` data model
for transferring baked-in tolerance profiles, service environment, material
recommendations, build orientation, structural load paths, functional features,
and advisory slicing hints to an intelligent slicer.

Zero CAD kernel imports (no ``cadquery``, ``build123d``, ``OCP``, ``trimesh``,
or ``manifold3d``) so lightweight hosts, slicers, and static analyzers can
import this module without installing OpenCASCADE.
"""

from __future__ import annotations

import io
import json
import math
import re
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

INTENT_SCHEMA_VERSION: str = "1.0"
COORDINATE_FRAME: str = "cad_z_up_mm"
THREEMF_INTENT_PATH: str = "Metadata/manufacturing_intent.json"
THREEMF_SOURCE_STEP_PATH: str = "Metadata/source.step"
STEP_INTENT_BEGIN: str = "/* MANUFACTURING_INTENT_V1_BEGIN"
STEP_INTENT_END: str = "MANUFACTURING_INTENT_V1_END */"

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*\Z")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}\Z")
_EXT_KEY_RE = re.compile(r"^x-[a-z0-9][a-z0-9_-]*\Z")

STRENGTHS: frozenset[str] = frozenset({"must", "prefer", "avoid", "forbid"})
POSITIVE_STRENGTHS: frozenset[str] = frozenset({"must", "prefer"})
NEGATIVE_STRENGTHS: frozenset[str] = frozenset({"forbid", "avoid"})
PROCESS_TYPES: frozenset[str] = frozenset({"fdm", "sla", "sls", "cnc", "other"})
XY_COMPENSATION_POLICIES: frozenset[str] = frozenset(
    {"preserve_zero", "slicer_managed", "delta_only"}
)
SOURCE_FORMATS: frozenset[str] = frozenset({"3mf", "step", "stl", "other"})
BODY_ROLES: frozenset[str] = frozenset(
    {"structural", "cosmetic", "flexible", "hardware_clearance", "other"}
)
LOAD_TYPES: frozenset[str] = frozenset(
    {"static", "cyclic", "impact", "sustained_clamp"}
)
MOISTURE_EXPOSURES: frozenset[str] = frozenset(
    {"indoor_dry", "humid", "splash", "immersed"}
)
MATERIAL_FAMILIES: frozenset[str] = frozenset(
    {
        "PLA",
        "PLA+",
        "PETG",
        "PETG-CF",
        "ABS",
        "ASA",
        "TPU",
        "PA",
        "PA-CF",
        "PA-GF",
        "PC",
        "PC-CF",
        "Resin-Standard",
        "Resin-Tough",
        "Resin-Engineering",
        "custom",
    }
)
NOZZLE_HARDNESSES: frozenset[str] = frozenset({"brass", "hardened"})
ADHESION_HINTS: frozenset[str] = frozenset(
    {"none", "skirt", "brim_outer", "brim_full", "mouse_ears", "raft"}
)
LOAD_CASE_KINDS: frozenset[str] = frozenset(
    {
        "tension",
        "compression",
        "bending",
        "shear",
        "torsion",
        "snap_flex",
        "clamp_preload",
    }
)
INFILL_PATTERNS: frozenset[str] = frozenset(
    {
        "gyroid",
        "cubic",
        "adaptive_cubic",
        "crosshatch",
        "lightning",
        "grid",
        "rectilinear",
        "triangles",
        "honeycomb",
        "concentric",
        "aligned_rectilinear",
    }
)
FIT_GRADES: frozenset[str] = frozenset({"free", "slip", "press", "nominal"})
FEATURE_KINDS: frozenset[str] = frozenset(
    {
        "mating_bore",
        "mating_shaft",
        "mating_slot",
        "mating_plane",
        "thread",
        "snap_fit",
        "living_hinge",
        "print_in_place_gap",
        "heat_set_insert",
        "captive_nut",
        "screw_hole",
        "bearing_seat",
        "cosmetic_surface",
        "fluid_or_air_channel",
        "sacrificial_bridge",
        "text_or_emboss",
    }
)
CONSTRAINT_RULES: frozenset[str] = frozenset(
    {
        "no_seam",
        "seam_here",
        "no_supports",
        "require_supports",
        "outer_walls_first",
        "precise_wall",
        "extra_perimeters",
        "solid_region",
        "fine_layers",
        "slow_speed",
        "ironing",
        "bridging_flow",
    }
)
SUPPORT_POLICIES: frozenset[str] = frozenset(
    {
        "none",
        "build_plate_only",
        "everywhere",
        "soluble_interface",
        "manual_enforcers_only",
    }
)
SUPPORT_TYPES: frozenset[str] = frozenset({"auto", "normal", "tree"})
SEAM_POLICIES: frozenset[str] = frozenset(
    {"aligned", "rear", "nearest", "random", "avoid_mating_surfaces"}
)
WALL_GENERATORS: frozenset[str] = frozenset({"arachne", "classic", "auto"})
WALL_ORDERS: frozenset[str] = frozenset(
    {"inner_outer", "outer_inner", "inner_outer_inner", "auto"}
)
PRINT_SEQUENCES: frozenset[str] = frozenset({"by_layer", "by_object"})
SCARF_SEAM_POLICIES: frozenset[str] = frozenset({"auto", "prefer", "forbid"})
POST_PROCESSING_KINDS: frozenset[str] = frozenset(
    {
        "pause_for_hardware",
        "heat_set_insert",
        "drill_sacrificial_bridge",
        "remove_support",
        "anneal",
        "moisture_condition",
        "deburr",
        "other",
    }
)


class IntentValidationError(ValueError):
    """Structured validation failure for :class:`ManufacturingIntent` payloads."""

    def __init__(self, message: str, *, field: str | None = None) -> None:
        super().__init__(message)
        self.field: str | None = field


# ---------------------------------------------------------------------------
# Internal validation helpers
# ---------------------------------------------------------------------------


def _is_real_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_real_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _require_mapping(value: Any, field: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise IntentValidationError(
            f"{field} must be an object/mapping, got {type(value).__name__}",
            field=field,
        )
    return value


def _check_allowed_keys(
    raw: Mapping[str, Any],
    allowed: frozenset[str],
    field: str,
) -> None:
    extra = sorted(k for k in raw.keys() if k not in allowed)
    if extra:
        raise IntentValidationError(
            f"{field}: unexpected key(s) {extra} (allowed: {sorted(allowed)})",
            field=f"{field}.{extra[0]}" if field else extra[0],
        )


def _check_bool(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise IntentValidationError(
            f"{field} must be a bool, got {type(value).__name__}",
            field=field,
        )
    return value


def _check_int(
    value: Any,
    field: str,
    *,
    min_val: int | None = None,
    max_val: int | None = None,
) -> int:
    if not _is_real_int(value):
        raise IntentValidationError(
            f"{field} must be an int, got {type(value).__name__}",
            field=field,
        )
    if min_val is not None and value < min_val:
        raise IntentValidationError(
            f"{field} must be >= {min_val}, got {value}",
            field=field,
        )
    if max_val is not None and value > max_val:
        raise IntentValidationError(
            f"{field} must be <= {max_val}, got {value}",
            field=field,
        )
    return int(value)


def _check_float(
    value: Any,
    field: str,
    *,
    min_val: float | None = None,
    max_val: float | None = None,
    strict_min: bool = False,
) -> float:
    if not _is_real_number(value) or not math.isfinite(float(value)):
        raise IntentValidationError(
            f"{field} must be a finite number, got {value!r}",
            field=field,
        )
    fval = float(value)
    if min_val is not None:
        if strict_min and fval <= min_val:
            raise IntentValidationError(
                f"{field} must be > {min_val}, got {fval}",
                field=field,
            )
        if not strict_min and fval < min_val:
            raise IntentValidationError(
                f"{field} must be >= {min_val}, got {fval}",
                field=field,
            )
    if max_val is not None and fval > max_val:
        raise IntentValidationError(
            f"{field} must be <= {max_val}, got {fval}",
            field=field,
        )
    return fval


def _check_str(value: Any, field: str, *, non_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise IntentValidationError(
            f"{field} must be a str, got {type(value).__name__}",
            field=field,
        )
    if non_empty and not value.strip():
        raise IntentValidationError(
            f"{field} must be a non-empty string",
            field=field,
        )
    return value


def _check_enum(value: Any, allowed: frozenset[str], field: str) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise IntentValidationError(
            f"{field} must be one of {sorted(allowed)}, got {value!r}",
            field=field,
        )
    return value


def _check_vec3(
    value: Any,
    field: str,
    *,
    non_zero: bool = False,
) -> tuple[float, float, float]:
    if not isinstance(value, (tuple, list)) or len(value) != 3:
        raise IntentValidationError(
            f"{field} must be a 3-element numeric vector, got {value!r}",
            field=field,
        )
    coords = tuple(
        _check_float(c, f"{field}[{idx}]") for idx, c in enumerate(value)
    )
    if non_zero:
        norm_sq = coords[0] ** 2 + coords[1] ** 2 + coords[2] ** 2
        if not math.isfinite(norm_sq) or norm_sq <= 1e-18:
            raise IntentValidationError(
                f"{field} must be a non-zero vector, got {coords!r}",
                field=field,
            )
    return (coords[0], coords[1], coords[2])


def _check_str_tuple(
    value: Any,
    field: str,
    *,
    non_empty_items: bool = False,
    allowed: frozenset[str] | None = None,
) -> tuple[str, ...]:
    if not isinstance(value, (tuple, list)):
        raise IntentValidationError(
            f"{field} must be a sequence of strings, got {type(value).__name__}",
            field=field,
        )
    items: list[str] = []
    for idx, elem in enumerate(value):
        if allowed is not None:
            items.append(_check_enum(elem, allowed, f"{field}[{idx}]"))
        else:
            items.append(_check_str(elem, f"{field}[{idx}]", non_empty=non_empty_items))
    return tuple(items)


def _check_json_finite(value: Any, field: str) -> None:
    if value is None or isinstance(value, (bool, str)):
        return
    if _is_real_int(value):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise IntentValidationError(
                f"{field} contains non-finite float {value!r}",
                field=field,
            )
        return
    if isinstance(value, (list, tuple)):
        for idx, item in enumerate(value):
            _check_json_finite(item, f"{field}[{idx}]")
        return
    if isinstance(value, Mapping):
        for k, v in value.items():
            if not isinstance(k, str):
                raise IntentValidationError(
                    f"{field} keys must be strings, got {type(k).__name__}",
                    field=field,
                )
            _check_json_finite(v, f"{field}.{k}")
        return
    raise IntentValidationError(
        f"{field} must be JSON-serializable, got {type(value).__name__}",
        field=field,
    )


def slugify_part_name(raw: str) -> str:
    """Convert a class or preset name into a valid ``PartIdentity.name`` slug."""
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", raw)
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", s)
    s = re.sub(r"[^a-z0-9_-]+", "_", s.lower()).strip("-_")
    return s or "part"


# ---------------------------------------------------------------------------
# Spatial Selectors
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WholePartSelector:
    """Selects the entire exported part."""

    def to_dict(self) -> dict[str, Any]:
        return {"type": "whole_part"}


@dataclass(frozen=True, slots=True)
class BodySelector:
    """Selects a named body inside a multi-body 3MF or STEP export."""

    name: str

    def __post_init__(self) -> None:
        _check_str(self.name, "BodySelector.name", non_empty=True)

    def to_dict(self) -> dict[str, Any]:
        return {"type": "body", "name": self.name}


@dataclass(frozen=True, slots=True)
class BBoxSelector:
    """Axis-aligned box selector in ``cad_z_up_mm`` local coordinates."""

    min_mm: tuple[float, float, float]
    max_mm: tuple[float, float, float]

    def __post_init__(self) -> None:
        lo = _check_vec3(self.min_mm, "BBoxSelector.min_mm")
        hi = _check_vec3(self.max_mm, "BBoxSelector.max_mm")
        for axis_name, a, b in zip(("x", "y", "z"), lo, hi):
            if a > b:
                raise IntentValidationError(
                    f"BBoxSelector.{axis_name}: min_mm ({a}) > max_mm ({b})",
                    field="BBoxSelector",
                )

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "bbox",
            "min_mm": [float(c) for c in self.min_mm],
            "max_mm": [float(c) for c in self.max_mm],
        }


@dataclass(frozen=True, slots=True)
class CylinderSelector:
    """Cylindrical region selector (base center + axis + radius + length)."""

    origin_mm: tuple[float, float, float]
    axis: tuple[float, float, float]
    radius_mm: float
    length_mm: float
    margin_mm: float = 0.0

    def __post_init__(self) -> None:
        _check_vec3(self.origin_mm, "CylinderSelector.origin_mm")
        _check_vec3(self.axis, "CylinderSelector.axis", non_zero=True)
        _check_float(self.radius_mm, "CylinderSelector.radius_mm", min_val=0.0, strict_min=True)
        _check_float(self.length_mm, "CylinderSelector.length_mm", min_val=0.0, strict_min=True)
        _check_float(self.margin_mm, "CylinderSelector.margin_mm", min_val=0.0)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "type": "cylinder",
            "origin_mm": [float(c) for c in self.origin_mm],
            "axis": [float(c) for c in self.axis],
            "radius_mm": float(self.radius_mm),
            "length_mm": float(self.length_mm),
        }
        if float(self.margin_mm) > 0.0:
            out["margin_mm"] = float(self.margin_mm)
        return out


@dataclass(frozen=True, slots=True)
class PlaneFaceSelector:
    """Planar face selector defined by point, outward normal, and tolerance."""

    point_mm: tuple[float, float, float]
    normal: tuple[float, float, float]
    tolerance_mm: float = 0.25

    def __post_init__(self) -> None:
        _check_vec3(self.point_mm, "PlaneFaceSelector.point_mm")
        _check_vec3(self.normal, "PlaneFaceSelector.normal", non_zero=True)
        _check_float(
            self.tolerance_mm,
            "PlaneFaceSelector.tolerance_mm",
            min_val=0.0,
            strict_min=True,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "plane_face",
            "point_mm": [float(c) for c in self.point_mm],
            "normal": [float(c) for c in self.normal],
            "tolerance_mm": float(self.tolerance_mm),
        }


Selector = (
    WholePartSelector
    | BodySelector
    | BBoxSelector
    | CylinderSelector
    | PlaneFaceSelector
)
_SELECTOR_TYPES = (
    WholePartSelector,
    BodySelector,
    BBoxSelector,
    CylinderSelector,
    PlaneFaceSelector,
)


def selector_from_dict(raw: Any, *, field: str = "selector") -> Selector:
    """Parse and validate a :data:`Selector` mapping."""
    obj = _require_mapping(raw, field)
    stype = obj.get("type")
    if stype == "whole_part":
        _check_allowed_keys(obj, frozenset({"type"}), field)
        return WholePartSelector()
    if stype == "body":
        _check_allowed_keys(obj, frozenset({"type", "name"}), field)
        return BodySelector(name=_check_str(obj.get("name"), f"{field}.name", non_empty=True))
    if stype == "bbox":
        _check_allowed_keys(obj, frozenset({"type", "min_mm", "max_mm"}), field)
        return BBoxSelector(
            min_mm=_check_vec3(obj.get("min_mm"), f"{field}.min_mm"),
            max_mm=_check_vec3(obj.get("max_mm"), f"{field}.max_mm"),
        )
    if stype == "cylinder":
        _check_allowed_keys(
            obj,
            frozenset({"type", "origin_mm", "axis", "radius_mm", "length_mm", "margin_mm"}),
            field,
        )
        return CylinderSelector(
            origin_mm=_check_vec3(obj.get("origin_mm"), f"{field}.origin_mm"),
            axis=_check_vec3(obj.get("axis"), f"{field}.axis", non_zero=True),
            radius_mm=_check_float(
                obj.get("radius_mm"), f"{field}.radius_mm", min_val=0.0, strict_min=True
            ),
            length_mm=_check_float(
                obj.get("length_mm"), f"{field}.length_mm", min_val=0.0, strict_min=True
            ),
            margin_mm=_check_float(
                obj.get("margin_mm", 0.0), f"{field}.margin_mm", min_val=0.0
            ),
        )
    if stype == "plane_face":
        _check_allowed_keys(
            obj,
            frozenset({"type", "point_mm", "normal", "tolerance_mm"}),
            field,
        )
        return PlaneFaceSelector(
            point_mm=_check_vec3(obj.get("point_mm"), f"{field}.point_mm"),
            normal=_check_vec3(obj.get("normal"), f"{field}.normal", non_zero=True),
            tolerance_mm=_check_float(
                obj.get("tolerance_mm", 0.25),
                f"{field}.tolerance_mm",
                min_val=0.0,
                strict_min=True,
            ),
        )
    raise IntentValidationError(
        f"{field}.type must be one of ['bbox', 'body', 'cylinder', 'plane_face', 'whole_part'], "
        f"got {stype!r}",
        field=f"{field}.type",
    )


# ---------------------------------------------------------------------------
# Environment & Material Intent (defined before BodySpec for forward typing)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ServiceEnvironment:
    """Physical service environment governing material & thermal choices."""

    service_temp_continuous_c: float | None = None
    service_temp_peak_c: float | None = None
    load_type: Literal["static", "cyclic", "impact", "sustained_clamp"] | None = None
    uv_outdoor: bool = False
    moisture_exposure: Literal["indoor_dry", "humid", "splash", "immersed"] = "indoor_dry"
    chemical_exposure: tuple[str, ...] = ("none",)
    flex_required: bool = False
    target_shore_hardness: str | None = None

    def __post_init__(self) -> None:
        if self.service_temp_continuous_c is not None:
            _check_float(
                self.service_temp_continuous_c,
                "environment.service_temp_continuous_c",
                min_val=-273.15,
            )
        if self.service_temp_peak_c is not None:
            _check_float(
                self.service_temp_peak_c,
                "environment.service_temp_peak_c",
                min_val=-273.15,
            )
        if (
            self.service_temp_continuous_c is not None
            and self.service_temp_peak_c is not None
            and float(self.service_temp_peak_c) < float(self.service_temp_continuous_c)
        ):
            raise IntentValidationError(
                "environment.service_temp_peak_c must be >= service_temp_continuous_c",
                field="environment.service_temp_peak_c",
            )
        if self.load_type is not None:
            _check_enum(self.load_type, LOAD_TYPES, "environment.load_type")
        _check_bool(self.uv_outdoor, "environment.uv_outdoor")
        _check_enum(
            self.moisture_exposure, MOISTURE_EXPOSURES, "environment.moisture_exposure"
        )
        if not isinstance(self.chemical_exposure, tuple):
            raise IntentValidationError(
                "environment.chemical_exposure must be a tuple of strings",
                field="environment.chemical_exposure",
            )
        _check_str_tuple(
            self.chemical_exposure, "environment.chemical_exposure", non_empty_items=True
        )
        _check_bool(self.flex_required, "environment.flex_required")
        if self.target_shore_hardness is not None:
            _check_str(
                self.target_shore_hardness,
                "environment.target_shore_hardness",
                non_empty=True,
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "service_temp_continuous_c": (
                float(self.service_temp_continuous_c)
                if self.service_temp_continuous_c is not None
                else None
            ),
            "service_temp_peak_c": (
                float(self.service_temp_peak_c)
                if self.service_temp_peak_c is not None
                else None
            ),
            "load_type": self.load_type,
            "uv_outdoor": self.uv_outdoor,
            "moisture_exposure": self.moisture_exposure,
            "chemical_exposure": list(self.chemical_exposure),
            "flex_required": self.flex_required,
            "target_shore_hardness": self.target_shore_hardness,
        }

    @classmethod
    def from_dict(cls, raw: Any, *, field: str = "environment") -> ServiceEnvironment:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(
            obj,
            frozenset(
                {
                    "service_temp_continuous_c",
                    "service_temp_peak_c",
                    "load_type",
                    "uv_outdoor",
                    "moisture_exposure",
                    "chemical_exposure",
                    "flex_required",
                    "target_shore_hardness",
                }
            ),
            field,
        )
        cont = obj.get("service_temp_continuous_c")
        peak = obj.get("service_temp_peak_c")
        lt = obj.get("load_type")
        shore = obj.get("target_shore_hardness")
        return cls(
            service_temp_continuous_c=(
                _check_float(cont, f"{field}.service_temp_continuous_c", min_val=-273.15)
                if cont is not None
                else None
            ),
            service_temp_peak_c=(
                _check_float(peak, f"{field}.service_temp_peak_c", min_val=-273.15)
                if peak is not None
                else None
            ),
            load_type=_check_enum(lt, LOAD_TYPES, f"{field}.load_type") if lt is not None else None,  # type: ignore[arg-type]
            uv_outdoor=_check_bool(obj.get("uv_outdoor", False), f"{field}.uv_outdoor"),
            moisture_exposure=_check_enum(
                obj.get("moisture_exposure", "indoor_dry"),
                MOISTURE_EXPOSURES,
                f"{field}.moisture_exposure",
            ),  # type: ignore[arg-type]
            chemical_exposure=_check_str_tuple(
                obj.get("chemical_exposure", ("none",)),
                f"{field}.chemical_exposure",
                non_empty_items=True,
            ),
            flex_required=_check_bool(obj.get("flex_required", False), f"{field}.flex_required"),
            target_shore_hardness=(
                _check_str(shore, f"{field}.target_shore_hardness", non_empty=True)
                if shore is not None
                else None
            ),
        )


@dataclass(frozen=True, slots=True)
class MaterialRecommendation:
    """Recommended polymer/resin family with rationale."""

    family: str
    reason: str
    strength: Literal["must", "prefer"] = "prefer"
    grade_hint: str | None = None
    rule_ref: str | None = None

    def __post_init__(self) -> None:
        _check_enum(self.family, MATERIAL_FAMILIES, "material.recommended.family")
        _check_str(self.reason, "material.recommended.reason", non_empty=True)
        _check_enum(self.strength, POSITIVE_STRENGTHS, "material.recommended.strength")
        if self.grade_hint is not None:
            _check_str(self.grade_hint, "material.recommended.grade_hint", non_empty=True)
        if self.rule_ref is not None:
            _check_str(self.rule_ref, "material.recommended.rule_ref", non_empty=True)

    def to_dict(self) -> dict[str, Any]:
        return {
            "family": self.family,
            "grade_hint": self.grade_hint,
            "strength": self.strength,
            "reason": self.reason,
            "rule_ref": self.rule_ref,
        }

    @classmethod
    def from_dict(cls, raw: Any, *, field: str = "material.recommended") -> MaterialRecommendation:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(
            obj,
            frozenset({"family", "grade_hint", "strength", "reason", "rule_ref"}),
            field,
        )
        return cls(
            family=_check_enum(obj.get("family"), MATERIAL_FAMILIES, f"{field}.family"),
            reason=_check_str(obj.get("reason"), f"{field}.reason", non_empty=True),
            strength=_check_enum(
                obj.get("strength", "prefer"), POSITIVE_STRENGTHS, f"{field}.strength"
            ),  # type: ignore[arg-type]
            grade_hint=(
                _check_str(obj["grade_hint"], f"{field}.grade_hint", non_empty=True)
                if obj.get("grade_hint") is not None
                else None
            ),
            rule_ref=(
                _check_str(obj["rule_ref"], f"{field}.rule_ref", non_empty=True)
                if obj.get("rule_ref") is not None
                else None
            ),
        )


@dataclass(frozen=True, slots=True)
class MaterialExclusion:
    """Disqualified or discouraged material family with rationale."""

    family: str
    reason: str
    strength: Literal["forbid", "avoid"] = "forbid"
    rule_ref: str | None = None

    def __post_init__(self) -> None:
        _check_enum(self.family, MATERIAL_FAMILIES, "material.excluded.family")
        _check_str(self.reason, "material.excluded.reason", non_empty=True)
        _check_enum(self.strength, NEGATIVE_STRENGTHS, "material.excluded.strength")
        if self.rule_ref is not None:
            _check_str(self.rule_ref, "material.excluded.rule_ref", non_empty=True)

    def to_dict(self) -> dict[str, Any]:
        return {
            "family": self.family,
            "strength": self.strength,
            "reason": self.reason,
            "rule_ref": self.rule_ref,
        }

    @classmethod
    def from_dict(cls, raw: Any, *, field: str = "material.excluded") -> MaterialExclusion:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(
            obj,
            frozenset({"family", "strength", "reason", "rule_ref"}),
            field,
        )
        return cls(
            family=_check_enum(obj.get("family"), MATERIAL_FAMILIES, f"{field}.family"),
            reason=_check_str(obj.get("reason"), f"{field}.reason", non_empty=True),
            strength=_check_enum(
                obj.get("strength", "forbid"), NEGATIVE_STRENGTHS, f"{field}.strength"
            ),  # type: ignore[arg-type]
            rule_ref=(
                _check_str(obj["rule_ref"], f"{field}.rule_ref", non_empty=True)
                if obj.get("rule_ref") is not None
                else None
            ),
        )


@dataclass(frozen=True, slots=True)
class PrinterGates:
    """Hardware and handling gates required by the chosen material family."""

    nozzle_hardness: Literal["brass", "hardened"] = "brass"
    enclosure_required: bool = False
    ventilation_required: bool = False
    drying_recommended: bool = False

    def __post_init__(self) -> None:
        _check_enum(
            self.nozzle_hardness, NOZZLE_HARDNESSES, "material.printer_gates.nozzle_hardness"
        )
        _check_bool(self.enclosure_required, "material.printer_gates.enclosure_required")
        _check_bool(
            self.ventilation_required, "material.printer_gates.ventilation_required"
        )
        _check_bool(self.drying_recommended, "material.printer_gates.drying_recommended")

    def to_dict(self) -> dict[str, Any]:
        return {
            "nozzle_hardness": self.nozzle_hardness,
            "enclosure_required": self.enclosure_required,
            "ventilation_required": self.ventilation_required,
            "drying_recommended": self.drying_recommended,
        }

    @classmethod
    def from_dict(cls, raw: Any, *, field: str = "material.printer_gates") -> PrinterGates:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(
            obj,
            frozenset(
                {
                    "nozzle_hardness",
                    "enclosure_required",
                    "ventilation_required",
                    "drying_recommended",
                }
            ),
            field,
        )
        return cls(
            nozzle_hardness=_check_enum(
                obj.get("nozzle_hardness", "brass"),
                NOZZLE_HARDNESSES,
                f"{field}.nozzle_hardness",
            ),  # type: ignore[arg-type]
            enclosure_required=_check_bool(
                obj.get("enclosure_required", False), f"{field}.enclosure_required"
            ),
            ventilation_required=_check_bool(
                obj.get("ventilation_required", False), f"{field}.ventilation_required"
            ),
            drying_recommended=_check_bool(
                obj.get("drying_recommended", False), f"{field}.drying_recommended"
            ),
        )


@dataclass(frozen=True, slots=True)
class MaterialIntent:
    """Ranked material recommendations, exclusions, and printer hardware gates."""

    recommended: tuple[MaterialRecommendation, ...] = ()
    excluded: tuple[MaterialExclusion, ...] = ()
    printer_gates: PrinterGates | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.recommended, tuple) or any(
            not isinstance(r, MaterialRecommendation) for r in self.recommended
        ):
            raise IntentValidationError(
                "material.recommended must be a tuple of MaterialRecommendation",
                field="material.recommended",
            )
        if not isinstance(self.excluded, tuple) or any(
            not isinstance(e, MaterialExclusion) for e in self.excluded
        ):
            raise IntentValidationError(
                "material.excluded must be a tuple of MaterialExclusion",
                field="material.excluded",
            )
        if self.printer_gates is not None and not isinstance(
            self.printer_gates, PrinterGates
        ):
            raise IntentValidationError(
                "material.printer_gates must be PrinterGates or None",
                field="material.printer_gates",
            )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "recommended": [r.to_dict() for r in self.recommended],
            "excluded": [e.to_dict() for e in self.excluded],
        }
        if self.printer_gates is not None:
            out["printer_gates"] = self.printer_gates.to_dict()
        return out

    @classmethod
    def from_dict(cls, raw: Any, *, field: str = "material") -> MaterialIntent:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(
            obj,
            frozenset({"recommended", "excluded", "printer_gates"}),
            field,
        )
        rec_raw = obj.get("recommended", ())
        exc_raw = obj.get("excluded", ())
        if not isinstance(rec_raw, (list, tuple)):
            raise IntentValidationError(
                f"{field}.recommended must be a list", field=f"{field}.recommended"
            )
        if not isinstance(exc_raw, (list, tuple)):
            raise IntentValidationError(
                f"{field}.excluded must be a list", field=f"{field}.excluded"
            )
        return cls(
            recommended=tuple(
                MaterialRecommendation.from_dict(r, field=f"{field}.recommended[{i}]")
                for i, r in enumerate(rec_raw)
            ),
            excluded=tuple(
                MaterialExclusion.from_dict(e, field=f"{field}.excluded[{i}]")
                for i, e in enumerate(exc_raw)
            ),
            printer_gates=(
                PrinterGates.from_dict(
                    obj["printer_gates"], field=f"{field}.printer_gates"
                )
                if "printer_gates" in obj
                else None
            ),
        )


# ---------------------------------------------------------------------------
# Part Identity & Geometry Reference
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BodySpec:
    """Named body metadata inside a multi-body export (e.g., 3MF assembly)."""

    id: str
    name: str
    role: Literal["structural", "cosmetic", "flexible", "hardware_clearance", "other"] = (
        "structural"
    )
    material_override: MaterialIntent | None = None

    def __post_init__(self) -> None:
        _check_str(self.id, "part.bodies.id", non_empty=True)
        _check_str(self.name, "part.bodies.name", non_empty=True)
        _check_enum(self.role, BODY_ROLES, "part.bodies.role")
        if self.material_override is not None and not isinstance(
            self.material_override, MaterialIntent
        ):
            raise IntentValidationError(
                "part.bodies.material_override must be MaterialIntent or None",
                field="part.bodies.material_override",
            )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id,
            "name": self.name,
            "role": self.role,
        }
        if self.material_override is not None:
            out["material_override"] = self.material_override.to_dict()
        return out

    @classmethod
    def from_dict(cls, raw: Any, *, field: str = "part.bodies") -> BodySpec:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(
            obj,
            frozenset({"id", "name", "role", "material_override"}),
            field,
        )
        mat_raw = obj.get("material_override")
        return cls(
            id=_check_str(obj.get("id"), f"{field}.id", non_empty=True),
            name=_check_str(obj.get("name"), f"{field}.name", non_empty=True),
            role=_check_enum(
                obj.get("role", "structural"), BODY_ROLES, f"{field}.role"
            ),  # type: ignore[arg-type]
            material_override=(
                MaterialIntent.from_dict(mat_raw, field=f"{field}.material_override")
                if mat_raw is not None
                else None
            ),
        )


@dataclass(frozen=True, slots=True)
class PartIdentity:
    """Machine and human identity of the exported part."""

    name: str
    title: str = ""
    summary: str = ""
    tags: tuple[str, ...] = ()
    bodies: tuple[BodySpec, ...] = ()

    def __post_init__(self) -> None:
        _check_str(self.name, "part.name", non_empty=True)
        if not _SLUG_RE.match(self.name):
            raise IntentValidationError(
                f"part.name must match {_SLUG_RE.pattern}, got {self.name!r}",
                field="part.name",
            )
        _check_str(self.title, "part.title")
        _check_str(self.summary, "part.summary")
        if not isinstance(self.tags, tuple):
            raise IntentValidationError(
                "part.tags must be a tuple of strings", field="part.tags"
            )
        _check_str_tuple(self.tags, "part.tags", non_empty_items=True)
        if not isinstance(self.bodies, tuple) or any(
            not isinstance(b, BodySpec) for b in self.bodies
        ):
            raise IntentValidationError(
                "part.bodies must be a tuple of BodySpec", field="part.bodies"
            )
        seen_ids: set[str] = set()
        seen_names: set[str] = set()
        for body in self.bodies:
            if body.id in seen_ids:
                raise IntentValidationError(
                    f"Duplicate body id {body.id!r} in part.bodies",
                    field="part.bodies",
                )
            if body.name in seen_names:
                raise IntentValidationError(
                    f"Duplicate body name {body.name!r} in part.bodies",
                    field="part.bodies",
                )
            seen_ids.add(body.id)
            seen_names.add(body.name)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "name": self.name,
            "title": self.title,
            "summary": self.summary,
            "tags": list(self.tags),
        }
        if self.bodies:
            out["bodies"] = [b.to_dict() for b in self.bodies]
        return out

    @classmethod
    def from_dict(cls, raw: Any, *, field: str = "part") -> PartIdentity:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(
            obj,
            frozenset({"name", "title", "summary", "tags", "bodies"}),
            field,
        )
        bodies_raw = obj.get("bodies", ())
        if not isinstance(bodies_raw, (list, tuple)):
            raise IntentValidationError(
                f"{field}.bodies must be a list", field=f"{field}.bodies"
            )
        return cls(
            name=_check_str(obj.get("name"), f"{field}.name", non_empty=True),
            title=_check_str(obj.get("title", ""), f"{field}.title"),
            summary=_check_str(obj.get("summary", ""), f"{field}.summary"),
            tags=_check_str_tuple(
                obj.get("tags", ()), f"{field}.tags", non_empty_items=True
            ),
            bodies=tuple(
                BodySpec.from_dict(b, field=f"{field}.bodies[{i}]")
                for i, b in enumerate(bodies_raw)
            ),
        )


@dataclass(frozen=True, slots=True)
class GeometryRef:
    """Exported geometry reference for scale-invalidation and provenance checks."""

    bbox_min_mm: tuple[float, float, float]
    bbox_max_mm: tuple[float, float, float]
    body_count: int = 1
    source_format: Literal["3mf", "step", "stl", "other"] | None = None
    source_sha256: str | None = None

    def __post_init__(self) -> None:
        lo = _check_vec3(self.bbox_min_mm, "geometry_ref.bbox_mm.min")
        hi = _check_vec3(self.bbox_max_mm, "geometry_ref.bbox_mm.max")
        for axis_name, a, b in zip(("x", "y", "z"), lo, hi):
            if a > b:
                raise IntentValidationError(
                    f"geometry_ref.bbox_mm.{axis_name}: min ({a}) > max ({b})",
                    field="geometry_ref.bbox_mm",
                )
        _check_int(self.body_count, "geometry_ref.body_count", min_val=1)
        if self.source_format is not None:
            _check_enum(
                self.source_format, SOURCE_FORMATS, "geometry_ref.source_format"
            )
        if self.source_sha256 is not None:
            _check_str(self.source_sha256, "geometry_ref.source_sha256", non_empty=True)
            if not _SHA256_RE.match(self.source_sha256):
                raise IntentValidationError(
                    "geometry_ref.source_sha256 must be 64 lowercase hex characters",
                    field="geometry_ref.source_sha256",
                )

    def to_dict(self) -> dict[str, Any]:
        return {
            "bbox_mm": {
                "min": [float(c) for c in self.bbox_min_mm],
                "max": [float(c) for c in self.bbox_max_mm],
            },
            "body_count": self.body_count,
            "source_format": self.source_format,
            "source_sha256": self.source_sha256,
        }

    @classmethod
    def from_dict(cls, raw: Any, *, field: str = "geometry_ref") -> GeometryRef:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(
            obj,
            frozenset({"bbox_mm", "body_count", "source_format", "source_sha256"}),
            field,
        )
        bbox_raw = _require_mapping(obj.get("bbox_mm"), f"{field}.bbox_mm")
        _check_allowed_keys(bbox_raw, frozenset({"min", "max"}), f"{field}.bbox_mm")
        src_fmt = obj.get("source_format")
        src_sha = obj.get("source_sha256")
        return cls(
            bbox_min_mm=_check_vec3(bbox_raw.get("min"), f"{field}.bbox_mm.min"),
            bbox_max_mm=_check_vec3(bbox_raw.get("max"), f"{field}.bbox_mm.max"),
            body_count=_check_int(obj.get("body_count", 1), f"{field}.body_count", min_val=1),
            source_format=(
                _check_enum(src_fmt, SOURCE_FORMATS, f"{field}.source_format")
                if src_fmt is not None
                else None
            ),  # type: ignore[arg-type]
            source_sha256=(
                _check_str(src_sha, f"{field}.source_sha256", non_empty=True)
                if src_sha is not None
                else None
            ),
        )


# ---------------------------------------------------------------------------
# Tolerance Contract (zero double-compensation)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FitGradeSpec:
    """Single fit-grade allowance triple (radial, axial, narrow-slot) in mm."""

    radial_mm: float
    axial_mm: float
    slot_mm: float = 0.0

    def __post_init__(self) -> None:
        _check_float(self.radial_mm, "FitGradeSpec.radial_mm")
        _check_float(self.axial_mm, "FitGradeSpec.axial_mm")
        _check_float(self.slot_mm, "FitGradeSpec.slot_mm")

    def to_dict(self) -> dict[str, float]:
        return {
            "radial_mm": float(self.radial_mm),
            "axial_mm": float(self.axial_mm),
            "slot_mm": float(self.slot_mm),
        }

    @classmethod
    def from_dict(cls, raw: Any, *, field: str = "grade") -> FitGradeSpec:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(
            obj, frozenset({"radial_mm", "axial_mm", "slot_mm"}), field
        )
        return cls(
            radial_mm=_check_float(obj.get("radial_mm"), f"{field}.radial_mm"),
            axial_mm=_check_float(obj.get("axial_mm"), f"{field}.axial_mm"),
            slot_mm=_check_float(obj.get("slot_mm", 0.0), f"{field}.slot_mm"),
        )


@dataclass(frozen=True, slots=True)
class ToleranceGradesSpec:
    """Three-grade tolerance table mirroring ``ToleranceProfile``."""

    free: FitGradeSpec
    slip: FitGradeSpec
    press: FitGradeSpec

    def __post_init__(self) -> None:
        for attr in ("free", "slip", "press"):
            if not isinstance(getattr(self, attr), FitGradeSpec):
                raise IntentValidationError(
                    f"tolerances.grades.{attr} must be FitGradeSpec",
                    field=f"tolerances.grades.{attr}",
                )

    def to_dict(self) -> dict[str, dict[str, float]]:
        return {
            "free": self.free.to_dict(),
            "slip": self.slip.to_dict(),
            "press": self.press.to_dict(),
        }

    @classmethod
    def from_dict(cls, raw: Any, *, field: str = "tolerances.grades") -> ToleranceGradesSpec:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(obj, frozenset({"free", "slip", "press"}), field)
        return cls(
            free=FitGradeSpec.from_dict(obj.get("free"), field=f"{field}.free"),
            slip=FitGradeSpec.from_dict(obj.get("slip"), field=f"{field}.slip"),
            press=FitGradeSpec.from_dict(obj.get("press"), field=f"{field}.press"),
        )

    @classmethod
    def from_profile(cls, profile: Any) -> ToleranceGradesSpec:
        """Convert a :class:`vibe_cading.print_settings.ToleranceProfile` or grade dict."""
        if isinstance(profile, Mapping):
            def _grade(entry: Any, gname: str) -> FitGradeSpec:
                gmap = _require_mapping(entry, f"tolerances.grades.{gname}")
                if "radial_mm" in gmap:
                    radial_raw = gmap["radial_mm"]
                elif "radial" in gmap:
                    radial_raw = gmap["radial"]
                else:
                    raise IntentValidationError(
                        f"Missing 'radial_mm'/'radial' in tolerances.grades.{gname}",
                        field=f"tolerances.grades.{gname}.radial_mm",
                    )
                if "axial_mm" in gmap:
                    axial_raw = gmap["axial_mm"]
                elif "axial" in gmap:
                    axial_raw = gmap["axial"]
                else:
                    raise IntentValidationError(
                        f"Missing 'axial_mm'/'axial' in tolerances.grades.{gname}",
                        field=f"tolerances.grades.{gname}.axial_mm",
                    )
                if "slot_mm" in gmap:
                    slot_raw = gmap["slot_mm"]
                elif "slot" in gmap:
                    slot_raw = gmap["slot"]
                else:
                    slot_raw = 0.0
                return FitGradeSpec(
                    radial_mm=_check_float(
                        radial_raw, f"tolerances.grades.{gname}.radial_mm"
                    ),
                    axial_mm=_check_float(
                        axial_raw, f"tolerances.grades.{gname}.axial_mm"
                    ),
                    slot_mm=_check_float(
                        slot_raw, f"tolerances.grades.{gname}.slot_mm"
                    ),
                )

            for gname in ("free", "slip", "press"):
                if gname not in profile:
                    raise IntentValidationError(
                        f"Missing required grade {gname!r} in tolerances.grades",
                        field=f"tolerances.grades.{gname}",
                    )
            return cls(
                free=_grade(profile["free"], "free"),
                slip=_grade(profile["slip"], "slip"),
                press=_grade(profile["press"], "press"),
            )
        return cls(
            free=FitGradeSpec(
                radial_mm=_check_float(profile.free.radial, "tolerances.grades.free.radial_mm"),
                axial_mm=_check_float(profile.free.axial, "tolerances.grades.free.axial_mm"),
                slot_mm=_check_float(profile.free.slot, "tolerances.grades.free.slot_mm"),
            ),
            slip=FitGradeSpec(
                radial_mm=_check_float(profile.slip.radial, "tolerances.grades.slip.radial_mm"),
                axial_mm=_check_float(profile.slip.axial, "tolerances.grades.slip.axial_mm"),
                slot_mm=_check_float(profile.slip.slot, "tolerances.grades.slip.slot_mm"),
            ),
            press=FitGradeSpec(
                radial_mm=_check_float(profile.press.radial, "tolerances.grades.press.radial_mm"),
                axial_mm=_check_float(profile.press.axial, "tolerances.grades.press.axial_mm"),
                slot_mm=_check_float(profile.press.slot, "tolerances.grades.press.slot_mm"),
            ),
        )


@dataclass(frozen=True, slots=True)
class DesignAssumptions:
    """Process baseline assumed during DfAM sizing."""

    nozzle_mm: float = 0.40
    line_width_mm: float = 0.45
    layer_height_mm: float = 0.20
    max_overhang_deg: float = 45.0
    max_bridge_mm: float = 10.0

    def __post_init__(self) -> None:
        _check_float(
            self.nozzle_mm, "tolerances.design_assumptions.nozzle_mm", min_val=0.0, strict_min=True
        )
        _check_float(
            self.line_width_mm,
            "tolerances.design_assumptions.line_width_mm",
            min_val=0.0,
            strict_min=True,
        )
        _check_float(
            self.layer_height_mm,
            "tolerances.design_assumptions.layer_height_mm",
            min_val=0.0,
            strict_min=True,
        )
        _check_float(
            self.max_overhang_deg,
            "tolerances.design_assumptions.max_overhang_deg",
            min_val=0.0,
            max_val=90.0,
        )
        _check_float(
            self.max_bridge_mm,
            "tolerances.design_assumptions.max_bridge_mm",
            min_val=0.0,
        )

    def to_dict(self) -> dict[str, float]:
        return {
            "nozzle_mm": float(self.nozzle_mm),
            "line_width_mm": float(self.line_width_mm),
            "layer_height_mm": float(self.layer_height_mm),
            "max_overhang_deg": float(self.max_overhang_deg),
            "max_bridge_mm": float(self.max_bridge_mm),
        }

    @classmethod
    def from_dict(
        cls, raw: Any, *, field: str = "tolerances.design_assumptions"
    ) -> DesignAssumptions:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(
            obj,
            frozenset(
                {
                    "nozzle_mm",
                    "line_width_mm",
                    "layer_height_mm",
                    "max_overhang_deg",
                    "max_bridge_mm",
                }
            ),
            field,
        )
        return cls(
            nozzle_mm=_check_float(
                obj.get("nozzle_mm", 0.40), f"{field}.nozzle_mm", min_val=0.0, strict_min=True
            ),
            line_width_mm=_check_float(
                obj.get("line_width_mm", 0.45),
                f"{field}.line_width_mm",
                min_val=0.0,
                strict_min=True,
            ),
            layer_height_mm=_check_float(
                obj.get("layer_height_mm", 0.20),
                f"{field}.layer_height_mm",
                min_val=0.0,
                strict_min=True,
            ),
            max_overhang_deg=_check_float(
                obj.get("max_overhang_deg", 45.0),
                f"{field}.max_overhang_deg",
                min_val=0.0,
                max_val=90.0,
            ),
            max_bridge_mm=_check_float(
                obj.get("max_bridge_mm", 10.0), f"{field}.max_bridge_mm", min_val=0.0
            ),
        )


@dataclass(frozen=True, slots=True)
class ToleranceContract:
    """Declares baked-in tolerances and slicer XY compensation policy."""

    baked_in: bool = True
    process: Literal["fdm", "sla", "sls", "cnc", "other"] = "fdm"
    profile_name: str | None = None
    applied: bool | None = None
    grades: ToleranceGradesSpec | None = None
    design_assumptions: DesignAssumptions | None = None
    xy_compensation_policy: Literal["preserve_zero", "slicer_managed", "delta_only"] = (
        "preserve_zero"
    )
    elephant_foot_relief_modeled: bool = False

    def __post_init__(self) -> None:
        _check_bool(self.baked_in, "tolerances.baked_in")
        _check_enum(self.process, PROCESS_TYPES, "tolerances.process")
        if self.profile_name is not None:
            _check_str(self.profile_name, "tolerances.profile_name", non_empty=True)
        if self.applied is not None:
            _check_bool(self.applied, "tolerances.applied")
        if self.grades is not None and not isinstance(self.grades, ToleranceGradesSpec):
            raise IntentValidationError(
                "tolerances.grades must be ToleranceGradesSpec or None",
                field="tolerances.grades",
            )
        if self.design_assumptions is not None and not isinstance(
            self.design_assumptions, DesignAssumptions
        ):
            raise IntentValidationError(
                "tolerances.design_assumptions must be DesignAssumptions or None",
                field="tolerances.design_assumptions",
            )
        _check_enum(
            self.xy_compensation_policy,
            XY_COMPENSATION_POLICIES,
            "tolerances.xy_compensation_policy",
        )
        _check_bool(
            self.elephant_foot_relief_modeled,
            "tolerances.elephant_foot_relief_modeled",
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "baked_in": self.baked_in,
            "process": self.process,
            "profile_name": self.profile_name,
            "applied": self.applied,
            "grades": self.grades.to_dict() if self.grades is not None else None,
            "xy_compensation_policy": self.xy_compensation_policy,
            "elephant_foot_relief_modeled": self.elephant_foot_relief_modeled,
        }
        if self.design_assumptions is not None:
            out["design_assumptions"] = self.design_assumptions.to_dict()
        return out

    @classmethod
    def from_dict(cls, raw: Any, *, field: str = "tolerances") -> ToleranceContract:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(
            obj,
            frozenset(
                {
                    "baked_in",
                    "process",
                    "profile_name",
                    "applied",
                    "grades",
                    "design_assumptions",
                    "xy_compensation_policy",
                    "elephant_foot_relief_modeled",
                }
            ),
            field,
        )
        if "baked_in" not in obj:
            raise IntentValidationError(
                f"Missing required field '{field}.baked_in'",
                field=f"{field}.baked_in",
            )
        baked_in = _check_bool(obj["baked_in"], f"{field}.baked_in")
        default_policy = "preserve_zero" if baked_in else "slicer_managed"
        prof_name = obj.get("profile_name")
        applied_raw = obj.get("applied")
        grades_raw = obj.get("grades")
        return cls(
            baked_in=baked_in,
            process=_check_enum(
                obj.get("process", "fdm"), PROCESS_TYPES, f"{field}.process"
            ),  # type: ignore[arg-type]
            profile_name=(
                _check_str(prof_name, f"{field}.profile_name", non_empty=True)
                if prof_name is not None
                else None
            ),
            applied=(
                _check_bool(applied_raw, f"{field}.applied")
                if applied_raw is not None
                else None
            ),
            grades=(
                ToleranceGradesSpec.from_dict(grades_raw, field=f"{field}.grades")
                if grades_raw is not None
                else None
            ),
            design_assumptions=(
                DesignAssumptions.from_dict(
                    obj["design_assumptions"], field=f"{field}.design_assumptions"
                )
                if "design_assumptions" in obj
                else None
            ),
            xy_compensation_policy=_check_enum(
                obj.get("xy_compensation_policy", default_policy),
                XY_COMPENSATION_POLICIES,
                f"{field}.xy_compensation_policy",
            ),  # type: ignore[arg-type]
            elephant_foot_relief_modeled=_check_bool(
                obj.get("elephant_foot_relief_modeled", False),
                f"{field}.elephant_foot_relief_modeled",
            ),
        )

    @classmethod
    def from_profile(
        cls,
        profile: Any,
        *,
        baked_in: bool = True,
        applied: bool | None = None,
        process: Literal["fdm", "sla", "sls", "cnc", "other"] | None = None,
        design_assumptions: DesignAssumptions | None = None,
        xy_compensation_policy: Literal[
            "preserve_zero", "slicer_managed", "delta_only"
        ]
        | None = None,
        elephant_foot_relief_modeled: bool = False,
    ) -> ToleranceContract:
        """Build a :class:`ToleranceContract` from a ``ToleranceProfile`` object or mapping."""
        if isinstance(profile, Mapping):
            name = profile.get("name")
        else:
            name = getattr(profile, "name", None)
        resolved_process: Literal["fdm", "sla", "sls", "cnc", "other"]
        if process is not None:
            resolved_process = _check_enum(
                process, PROCESS_TYPES, "tolerances.process"
            )  # type: ignore[assignment]
        elif profile is not None:
            _missing = object()
            if isinstance(profile, Mapping):
                raw_proc = profile["process"] if "process" in profile else _missing
            else:
                raw_proc = getattr(profile, "process", _missing)
            if raw_proc is not _missing:
                resolved_process = _check_enum(
                    raw_proc, PROCESS_TYPES, "tolerances.process"
                )  # type: ignore[assignment]
            else:
                resolved_process = "fdm"
        else:
            resolved_process = "fdm"
        policy = xy_compensation_policy or (
            "preserve_zero" if baked_in else "slicer_managed"
        )
        return cls(
            baked_in=baked_in,
            process=resolved_process,
            profile_name=str(name) if isinstance(name, str) and name.strip() else None,
            applied=applied,
            grades=ToleranceGradesSpec.from_profile(profile) if profile is not None else None,
            design_assumptions=design_assumptions,
            xy_compensation_policy=policy,
            elephant_foot_relief_modeled=elephant_foot_relief_modeled,
        )


# ---------------------------------------------------------------------------
# Orientation, Structural, Features, Slicing Hints, Post-Processing, Provenance
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class OrientationCandidate:
    """Single preferred build orientation with rationale."""

    up_axis: tuple[float, float, float]
    reason: str
    strength: Literal["must", "prefer", "avoid", "forbid"] = "prefer"
    bed_face: Selector | None = None
    rule_ref: str | None = None

    def __post_init__(self) -> None:
        _check_vec3(self.up_axis, "orientation.candidates.up_axis", non_zero=True)
        _check_str(self.reason, "orientation.candidates.reason", non_empty=True)
        _check_enum(self.strength, STRENGTHS, "orientation.candidates.strength")
        if self.bed_face is not None and not isinstance(self.bed_face, _SELECTOR_TYPES):
            raise IntentValidationError(
                "orientation.candidates.bed_face must be a Selector or None",
                field="orientation.candidates.bed_face",
            )
        if self.rule_ref is not None:
            _check_str(self.rule_ref, "orientation.candidates.rule_ref", non_empty=True)

    def to_dict(self) -> dict[str, Any]:
        return {
            "up_axis": [float(c) for c in self.up_axis],
            "bed_face": self.bed_face.to_dict() if self.bed_face is not None else None,
            "strength": self.strength,
            "reason": self.reason,
            "rule_ref": self.rule_ref,
        }

    @classmethod
    def from_dict(cls, raw: Any, *, field: str = "orientation.candidates") -> OrientationCandidate:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(
            obj,
            frozenset({"up_axis", "bed_face", "strength", "reason", "rule_ref"}),
            field,
        )
        bf_raw = obj.get("bed_face")
        return cls(
            up_axis=_check_vec3(obj.get("up_axis"), f"{field}.up_axis", non_zero=True),
            reason=_check_str(obj.get("reason"), f"{field}.reason", non_empty=True),
            strength=_check_enum(
                obj.get("strength", "prefer"), STRENGTHS, f"{field}.strength"
            ),  # type: ignore[arg-type]
            bed_face=(
                selector_from_dict(bf_raw, field=f"{field}.bed_face")
                if bf_raw is not None
                else None
            ),
            rule_ref=(
                _check_str(obj["rule_ref"], f"{field}.rule_ref", non_empty=True)
                if obj.get("rule_ref") is not None
                else None
            ),
        )


@dataclass(frozen=True, slots=True)
class OrientationIntent:
    """Build-plate orientation candidates and adhesion preference."""

    candidates: tuple[OrientationCandidate, ...] = ()
    allow_auto_reorient: bool = True
    adhesion_hint: Literal[
        "none", "skirt", "brim_outer", "brim_full", "mouse_ears", "raft"
    ] = "none"

    def __post_init__(self) -> None:
        if not isinstance(self.candidates, tuple) or any(
            not isinstance(c, OrientationCandidate) for c in self.candidates
        ):
            raise IntentValidationError(
                "orientation.candidates must be a tuple of OrientationCandidate",
                field="orientation.candidates",
            )
        _check_bool(self.allow_auto_reorient, "orientation.allow_auto_reorient")
        _check_enum(self.adhesion_hint, ADHESION_HINTS, "orientation.adhesion_hint")

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidates": [c.to_dict() for c in self.candidates],
            "allow_auto_reorient": self.allow_auto_reorient,
            "adhesion_hint": self.adhesion_hint,
        }

    @classmethod
    def from_dict(cls, raw: Any, *, field: str = "orientation") -> OrientationIntent:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(
            obj,
            frozenset({"candidates", "allow_auto_reorient", "adhesion_hint"}),
            field,
        )
        cands = obj.get("candidates", ())
        if not isinstance(cands, (list, tuple)):
            raise IntentValidationError(
                f"{field}.candidates must be a list", field=f"{field}.candidates"
            )
        return cls(
            candidates=tuple(
                OrientationCandidate.from_dict(c, field=f"{field}.candidates[{i}]")
                for i, c in enumerate(cands)
            ),
            allow_auto_reorient=_check_bool(
                obj.get("allow_auto_reorient", True), f"{field}.allow_auto_reorient"
            ),
            adhesion_hint=_check_enum(
                obj.get("adhesion_hint", "none"),
                ADHESION_HINTS,
                f"{field}.adhesion_hint",
            ),  # type: ignore[arg-type]
        )


@dataclass(frozen=True, slots=True)
class LoadCase:
    """Declared mechanical load path in the exported model's local frame."""

    label: str
    kind: Literal[
        "tension",
        "compression",
        "bending",
        "shear",
        "torsion",
        "snap_flex",
        "clamp_preload",
    ]
    axis: tuple[float, float, float]
    reason: str
    duty: Literal["static", "cyclic", "impact", "sustained_clamp"] = "static"
    rule_ref: str | None = None

    def __post_init__(self) -> None:
        _check_str(self.label, "structural.load_cases.label", non_empty=True)
        _check_enum(self.kind, LOAD_CASE_KINDS, "structural.load_cases.kind")
        _check_vec3(self.axis, "structural.load_cases.axis", non_zero=True)
        _check_str(self.reason, "structural.load_cases.reason", non_empty=True)
        _check_enum(self.duty, LOAD_TYPES, "structural.load_cases.duty")
        if self.rule_ref is not None:
            _check_str(self.rule_ref, "structural.load_cases.rule_ref", non_empty=True)

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "kind": self.kind,
            "axis": [float(c) for c in self.axis],
            "duty": self.duty,
            "reason": self.reason,
            "rule_ref": self.rule_ref,
        }

    @classmethod
    def from_dict(cls, raw: Any, *, field: str = "structural.load_cases") -> LoadCase:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(
            obj,
            frozenset({"label", "kind", "axis", "duty", "reason", "rule_ref"}),
            field,
        )
        return cls(
            label=_check_str(obj.get("label"), f"{field}.label", non_empty=True),
            kind=_check_enum(obj.get("kind"), LOAD_CASE_KINDS, f"{field}.kind"),  # type: ignore[arg-type]
            axis=_check_vec3(obj.get("axis"), f"{field}.axis", non_zero=True),
            reason=_check_str(obj.get("reason"), f"{field}.reason", non_empty=True),
            duty=_check_enum(
                obj.get("duty", "static"), LOAD_TYPES, f"{field}.duty"
            ),  # type: ignore[arg-type]
            rule_ref=(
                _check_str(obj["rule_ref"], f"{field}.rule_ref", non_empty=True)
                if obj.get("rule_ref") is not None
                else None
            ),
        )


@dataclass(frozen=True, slots=True)
class RegionRequirement:
    """Local reinforcement parameters for a slicer modifier volume."""

    min_wall_loops: int | None = None
    min_wall_thickness_mm: float | None = None
    min_infill_pct: float | None = None
    solid: bool | None = None

    def __post_init__(self) -> None:
        if self.min_wall_loops is not None:
            _check_int(self.min_wall_loops, "requirement.min_wall_loops", min_val=1)
        if self.min_wall_thickness_mm is not None:
            _check_float(
                self.min_wall_thickness_mm,
                "requirement.min_wall_thickness_mm",
                min_val=0.0,
                strict_min=True,
            )
        if self.min_infill_pct is not None:
            _check_float(
                self.min_infill_pct,
                "requirement.min_infill_pct",
                min_val=0.0,
                max_val=100.0,
            )
        if self.solid is not None:
            _check_bool(self.solid, "requirement.solid")
        if (
            self.min_wall_loops is None
            and self.min_wall_thickness_mm is None
            and self.min_infill_pct is None
            and self.solid is None
        ):
            raise IntentValidationError(
                "RegionRequirement must specify at least one reinforcement parameter",
                field="requirement",
            )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.min_wall_loops is not None:
            out["min_wall_loops"] = self.min_wall_loops
        if self.min_wall_thickness_mm is not None:
            out["min_wall_thickness_mm"] = float(self.min_wall_thickness_mm)
        if self.min_infill_pct is not None:
            out["min_infill_pct"] = float(self.min_infill_pct)
        if self.solid is not None:
            out["solid"] = self.solid
        return out

    @classmethod
    def from_dict(cls, raw: Any, *, field: str = "requirement") -> RegionRequirement:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(
            obj,
            frozenset(
                {"min_wall_loops", "min_wall_thickness_mm", "min_infill_pct", "solid"}
            ),
            field,
        )
        return cls(
            min_wall_loops=(
                _check_int(obj["min_wall_loops"], f"{field}.min_wall_loops", min_val=1)
                if "min_wall_loops" in obj
                else None
            ),
            min_wall_thickness_mm=(
                _check_float(
                    obj["min_wall_thickness_mm"],
                    f"{field}.min_wall_thickness_mm",
                    min_val=0.0,
                    strict_min=True,
                )
                if "min_wall_thickness_mm" in obj
                else None
            ),
            min_infill_pct=(
                _check_float(
                    obj["min_infill_pct"],
                    f"{field}.min_infill_pct",
                    min_val=0.0,
                    max_val=100.0,
                )
                if "min_infill_pct" in obj
                else None
            ),
            solid=(
                _check_bool(obj["solid"], f"{field}.solid")
                if "solid" in obj
                else None
            ),
        )


@dataclass(frozen=True, slots=True)
class ReinforcedRegion:
    """High-stress zone mapping onto a slicer modifier volume."""

    label: str
    selector: Selector
    requirement: RegionRequirement
    reason: str
    strength: Literal["must", "prefer", "avoid", "forbid"] = "prefer"

    def __post_init__(self) -> None:
        _check_str(self.label, "structural.reinforced_regions.label", non_empty=True)
        if not isinstance(self.selector, _SELECTOR_TYPES):
            raise IntentValidationError(
                "structural.reinforced_regions.selector must be a Selector",
                field="structural.reinforced_regions.selector",
            )
        if not isinstance(self.requirement, RegionRequirement):
            raise IntentValidationError(
                "structural.reinforced_regions.requirement must be RegionRequirement",
                field="structural.reinforced_regions.requirement",
            )
        _check_str(self.reason, "structural.reinforced_regions.reason", non_empty=True)
        _check_enum(
            self.strength, STRENGTHS, "structural.reinforced_regions.strength"
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "selector": self.selector.to_dict(),
            "strength": self.strength,
            "requirement": self.requirement.to_dict(),
            "reason": self.reason,
        }

    @classmethod
    def from_dict(
        cls, raw: Any, *, field: str = "structural.reinforced_regions"
    ) -> ReinforcedRegion:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(
            obj,
            frozenset({"label", "selector", "strength", "requirement", "reason"}),
            field,
        )
        return cls(
            label=_check_str(obj.get("label"), f"{field}.label", non_empty=True),
            selector=selector_from_dict(obj.get("selector"), field=f"{field}.selector"),
            requirement=RegionRequirement.from_dict(
                obj.get("requirement"), field=f"{field}.requirement"
            ),
            reason=_check_str(obj.get("reason"), f"{field}.reason", non_empty=True),
            strength=_check_enum(
                obj.get("strength", "prefer"), STRENGTHS, f"{field}.strength"
            ),  # type: ignore[arg-type]
        )


@dataclass(frozen=True, slots=True)
class StructuralIntent:
    """Global shell/infill floors, load cases, and high-stress modifier zones."""

    safety_factor: float | None = None
    min_wall_thickness_mm: float | None = None
    min_wall_loops: int | None = None
    min_top_bottom_thickness_mm: float | None = None
    min_infill_pct: float | None = None
    preferred_infill_patterns: tuple[str, ...] = ()
    load_cases: tuple[LoadCase, ...] = ()
    reinforced_regions: tuple[ReinforcedRegion, ...] = ()

    def __post_init__(self) -> None:
        if self.safety_factor is not None:
            _check_float(self.safety_factor, "structural.safety_factor", min_val=1.0)
        if self.min_wall_thickness_mm is not None:
            _check_float(
                self.min_wall_thickness_mm,
                "structural.min_wall_thickness_mm",
                min_val=0.0,
                strict_min=True,
            )
        if self.min_wall_loops is not None:
            _check_int(self.min_wall_loops, "structural.min_wall_loops", min_val=1)
        if self.min_top_bottom_thickness_mm is not None:
            _check_float(
                self.min_top_bottom_thickness_mm,
                "structural.min_top_bottom_thickness_mm",
                min_val=0.0,
                strict_min=True,
            )
        if self.min_infill_pct is not None:
            _check_float(
                self.min_infill_pct,
                "structural.min_infill_pct",
                min_val=0.0,
                max_val=100.0,
            )
        if not isinstance(self.preferred_infill_patterns, tuple):
            raise IntentValidationError(
                "structural.preferred_infill_patterns must be a tuple of pattern names",
                field="structural.preferred_infill_patterns",
            )
        _check_str_tuple(
            self.preferred_infill_patterns,
            "structural.preferred_infill_patterns",
            allowed=INFILL_PATTERNS,
        )
        if not isinstance(self.load_cases, tuple) or any(
            not isinstance(lc, LoadCase) for lc in self.load_cases
        ):
            raise IntentValidationError(
                "structural.load_cases must be a tuple of LoadCase",
                field="structural.load_cases",
            )
        if not isinstance(self.reinforced_regions, tuple) or any(
            not isinstance(rr, ReinforcedRegion) for rr in self.reinforced_regions
        ):
            raise IntentValidationError(
                "structural.reinforced_regions must be a tuple of ReinforcedRegion",
                field="structural.reinforced_regions",
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "safety_factor": (
                float(self.safety_factor) if self.safety_factor is not None else None
            ),
            "min_wall_thickness_mm": (
                float(self.min_wall_thickness_mm)
                if self.min_wall_thickness_mm is not None
                else None
            ),
            "min_wall_loops": self.min_wall_loops,
            "min_top_bottom_thickness_mm": (
                float(self.min_top_bottom_thickness_mm)
                if self.min_top_bottom_thickness_mm is not None
                else None
            ),
            "min_infill_pct": (
                float(self.min_infill_pct) if self.min_infill_pct is not None else None
            ),
            "preferred_infill_patterns": list(self.preferred_infill_patterns),
            "load_cases": [lc.to_dict() for lc in self.load_cases],
            "reinforced_regions": [rr.to_dict() for rr in self.reinforced_regions],
        }

    @classmethod
    def from_dict(cls, raw: Any, *, field: str = "structural") -> StructuralIntent:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(
            obj,
            frozenset(
                {
                    "safety_factor",
                    "min_wall_thickness_mm",
                    "min_wall_loops",
                    "min_top_bottom_thickness_mm",
                    "min_infill_pct",
                    "preferred_infill_patterns",
                    "load_cases",
                    "reinforced_regions",
                }
            ),
            field,
        )
        lc_raw = obj.get("load_cases", ())
        rr_raw = obj.get("reinforced_regions", ())
        if not isinstance(lc_raw, (list, tuple)):
            raise IntentValidationError(
                f"{field}.load_cases must be a list", field=f"{field}.load_cases"
            )
        if not isinstance(rr_raw, (list, tuple)):
            raise IntentValidationError(
                f"{field}.reinforced_regions must be a list",
                field=f"{field}.reinforced_regions",
            )
        return cls(
            safety_factor=(
                _check_float(obj["safety_factor"], f"{field}.safety_factor", min_val=1.0)
                if obj.get("safety_factor") is not None
                else None
            ),
            min_wall_thickness_mm=(
                _check_float(
                    obj["min_wall_thickness_mm"],
                    f"{field}.min_wall_thickness_mm",
                    min_val=0.0,
                    strict_min=True,
                )
                if obj.get("min_wall_thickness_mm") is not None
                else None
            ),
            min_wall_loops=(
                _check_int(obj["min_wall_loops"], f"{field}.min_wall_loops", min_val=1)
                if obj.get("min_wall_loops") is not None
                else None
            ),
            min_top_bottom_thickness_mm=(
                _check_float(
                    obj["min_top_bottom_thickness_mm"],
                    f"{field}.min_top_bottom_thickness_mm",
                    min_val=0.0,
                    strict_min=True,
                )
                if obj.get("min_top_bottom_thickness_mm") is not None
                else None
            ),
            min_infill_pct=(
                _check_float(
                    obj["min_infill_pct"],
                    f"{field}.min_infill_pct",
                    min_val=0.0,
                    max_val=100.0,
                )
                if obj.get("min_infill_pct") is not None
                else None
            ),
            preferred_infill_patterns=_check_str_tuple(
                obj.get("preferred_infill_patterns", ()),
                f"{field}.preferred_infill_patterns",
                allowed=INFILL_PATTERNS,
            ),
            load_cases=tuple(
                LoadCase.from_dict(lc, field=f"{field}.load_cases[{i}]")
                for i, lc in enumerate(lc_raw)
            ),
            reinforced_regions=tuple(
                ReinforcedRegion.from_dict(rr, field=f"{field}.reinforced_regions[{i}]")
                for i, rr in enumerate(rr_raw)
            ),
        )


@dataclass(frozen=True, slots=True)
class FeatureConstraint:
    """Single regional slicer constraint attached to a functional feature."""

    rule: str
    reason: str
    strength: Literal["must", "prefer", "avoid", "forbid"] = "prefer"
    value: Any = None

    def __post_init__(self) -> None:
        _check_enum(self.rule, CONSTRAINT_RULES, "features.constraints.rule")
        _check_str(self.reason, "features.constraints.reason", non_empty=True)
        _check_enum(self.strength, STRENGTHS, "features.constraints.strength")
        if self.value is not None:
            _check_json_finite(self.value, "features.constraints.value")

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "rule": self.rule,
            "strength": self.strength,
            "reason": self.reason,
        }
        if self.value is not None:
            out["value"] = self.value
        return out

    @classmethod
    def from_dict(
        cls, raw: Any, *, field: str = "features.constraints"
    ) -> FeatureConstraint:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(
            obj, frozenset({"rule", "value", "strength", "reason"}), field
        )
        return cls(
            rule=_check_enum(obj.get("rule"), CONSTRAINT_RULES, f"{field}.rule"),
            reason=_check_str(obj.get("reason"), f"{field}.reason", non_empty=True),
            strength=_check_enum(
                obj.get("strength", "prefer"), STRENGTHS, f"{field}.strength"
            ),  # type: ignore[arg-type]
            value=obj.get("value"),
        )


@dataclass(frozen=True, slots=True)
class FeatureIntent:
    """Functional CAD feature paired with a spatial selector and slicer rules."""

    id: str
    label: str
    kind: str
    selector: Selector
    constraints: tuple[FeatureConstraint, ...] = ()
    fit_grade: Literal["free", "slip", "press", "nominal"] | None = None

    def __post_init__(self) -> None:
        _check_str(self.id, "features.id", non_empty=True)
        _check_str(self.label, "features.label", non_empty=True)
        _check_enum(self.kind, FEATURE_KINDS, "features.kind")
        if not isinstance(self.selector, _SELECTOR_TYPES):
            raise IntentValidationError(
                "features.selector must be a Selector", field="features.selector"
            )
        if not isinstance(self.constraints, tuple) or any(
            not isinstance(c, FeatureConstraint) for c in self.constraints
        ):
            raise IntentValidationError(
                "features.constraints must be a tuple of FeatureConstraint",
                field="features.constraints",
            )
        if self.fit_grade is not None:
            _check_enum(self.fit_grade, FIT_GRADES, "features.fit_grade")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "kind": self.kind,
            "fit_grade": self.fit_grade,
            "selector": self.selector.to_dict(),
            "constraints": [c.to_dict() for c in self.constraints],
        }

    @classmethod
    def from_dict(cls, raw: Any, *, field: str = "features") -> FeatureIntent:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(
            obj,
            frozenset({"id", "label", "kind", "fit_grade", "selector", "constraints"}),
            field,
        )
        cs_raw = obj.get("constraints", ())
        if not isinstance(cs_raw, (list, tuple)):
            raise IntentValidationError(
                f"{field}.constraints must be a list", field=f"{field}.constraints"
            )
        fg = obj.get("fit_grade")
        return cls(
            id=_check_str(obj.get("id"), f"{field}.id", non_empty=True),
            label=_check_str(obj.get("label"), f"{field}.label", non_empty=True),
            kind=_check_enum(obj.get("kind"), FEATURE_KINDS, f"{field}.kind"),
            selector=selector_from_dict(obj.get("selector"), field=f"{field}.selector"),
            constraints=tuple(
                FeatureConstraint.from_dict(c, field=f"{field}.constraints[{i}]")
                for i, c in enumerate(cs_raw)
            ),
            fit_grade=(
                _check_enum(fg, FIT_GRADES, f"{field}.fit_grade")
                if fg is not None
                else None
            ),  # type: ignore[arg-type]
        )


@dataclass(frozen=True, slots=True)
class LayerHeightRange:
    """Advisory layer height bounds in mm."""

    min_mm: float | None = None
    target_mm: float | None = None
    max_mm: float | None = None

    def __post_init__(self) -> None:
        lo = (
            _check_float(
                self.min_mm, "slicing_hints.layer_height_mm.min", min_val=0.0, strict_min=True
            )
            if self.min_mm is not None
            else None
        )
        tgt = (
            _check_float(
                self.target_mm,
                "slicing_hints.layer_height_mm.target",
                min_val=0.0,
                strict_min=True,
            )
            if self.target_mm is not None
            else None
        )
        hi = (
            _check_float(
                self.max_mm, "slicing_hints.layer_height_mm.max", min_val=0.0, strict_min=True
            )
            if self.max_mm is not None
            else None
        )
        if lo is not None and hi is not None and lo > hi:
            raise IntentValidationError(
                f"slicing_hints.layer_height_mm: min ({lo}) > max ({hi})",
                field="slicing_hints.layer_height_mm",
            )
        if lo is not None and tgt is not None and tgt < lo:
            raise IntentValidationError(
                f"slicing_hints.layer_height_mm: target ({tgt}) < min ({lo})",
                field="slicing_hints.layer_height_mm",
            )
        if hi is not None and tgt is not None and tgt > hi:
            raise IntentValidationError(
                f"slicing_hints.layer_height_mm: target ({tgt}) > max ({hi})",
                field="slicing_hints.layer_height_mm",
            )

    def to_dict(self) -> dict[str, float]:
        out: dict[str, float] = {}
        if self.min_mm is not None:
            out["min"] = float(self.min_mm)
        if self.target_mm is not None:
            out["target"] = float(self.target_mm)
        if self.max_mm is not None:
            out["max"] = float(self.max_mm)
        return out

    @classmethod
    def from_dict(
        cls, raw: Any, *, field: str = "slicing_hints.layer_height_mm"
    ) -> LayerHeightRange:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(obj, frozenset({"min", "target", "max"}), field)
        return cls(
            min_mm=(
                _check_float(obj["min"], f"{field}.min", min_val=0.0, strict_min=True)
                if "min" in obj
                else None
            ),
            target_mm=(
                _check_float(
                    obj["target"], f"{field}.target", min_val=0.0, strict_min=True
                )
                if "target" in obj
                else None
            ),
            max_mm=(
                _check_float(obj["max"], f"{field}.max", min_val=0.0, strict_min=True)
                if "max" in obj
                else None
            ),
        )


@dataclass(frozen=True, slots=True)
class SupportHint:
    """Declarative support generation policy."""

    policy: Literal[
        "none",
        "build_plate_only",
        "everywhere",
        "soluble_interface",
        "manual_enforcers_only",
    ] = "none"
    type: Literal["auto", "normal", "tree"] = "auto"
    interface_material: str | None = None
    reason: str = ""

    def __post_init__(self) -> None:
        _check_enum(self.policy, SUPPORT_POLICIES, "slicing_hints.supports.policy")
        _check_enum(self.type, SUPPORT_TYPES, "slicing_hints.supports.type")
        if self.interface_material is not None:
            _check_enum(
                self.interface_material,
                MATERIAL_FAMILIES,
                "slicing_hints.supports.interface_material",
            )
        _check_str(self.reason, "slicing_hints.supports.reason")

    def to_dict(self) -> dict[str, Any]:
        return {
            "policy": self.policy,
            "type": self.type,
            "interface_material": self.interface_material,
            "reason": self.reason,
        }

    @classmethod
    def from_dict(cls, raw: Any, *, field: str = "slicing_hints.supports") -> SupportHint:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(
            obj,
            frozenset({"policy", "type", "interface_material", "reason"}),
            field,
        )
        iface = obj.get("interface_material")
        return cls(
            policy=_check_enum(
                obj.get("policy", "none"), SUPPORT_POLICIES, f"{field}.policy"
            ),  # type: ignore[arg-type]
            type=_check_enum(
                obj.get("type", "auto"), SUPPORT_TYPES, f"{field}.type"
            ),  # type: ignore[arg-type]
            interface_material=(
                _check_enum(iface, MATERIAL_FAMILIES, f"{field}.interface_material")
                if iface is not None
                else None
            ),
            reason=_check_str(obj.get("reason", ""), f"{field}.reason"),
        )


@dataclass(frozen=True, slots=True)
class SlicingHints:
    """Declarative, printer-independent slicing preferences and resolution bounds."""

    max_nozzle_mm: float | None = None
    layer_height_mm: LayerHeightRange | None = None
    supports: SupportHint | None = None
    seam_policy: Literal[
        "aligned", "rear", "nearest", "random", "avoid_mating_surfaces"
    ] | None = None
    scarf_seam: Literal["auto", "prefer", "forbid"] | None = None
    wall_generator: Literal["arachne", "classic", "auto"] | None = None
    wall_order: Literal[
        "inner_outer", "outer_inner", "inner_outer_inner", "auto"
    ] | None = None
    max_volumetric_speed_mm3_s: float | None = None
    avoid_crossing_walls: bool | None = None
    print_sequence: Literal["by_layer", "by_object"] | None = None
    cooling_note: str | None = None

    def __post_init__(self) -> None:
        if self.max_nozzle_mm is not None:
            _check_float(
                self.max_nozzle_mm,
                "slicing_hints.max_nozzle_mm",
                min_val=0.0,
                strict_min=True,
            )
        if self.layer_height_mm is not None and not isinstance(
            self.layer_height_mm, LayerHeightRange
        ):
            raise IntentValidationError(
                "slicing_hints.layer_height_mm must be LayerHeightRange or None",
                field="slicing_hints.layer_height_mm",
            )
        if self.supports is not None and not isinstance(self.supports, SupportHint):
            raise IntentValidationError(
                "slicing_hints.supports must be SupportHint or None",
                field="slicing_hints.supports",
            )
        if self.seam_policy is not None:
            _check_enum(self.seam_policy, SEAM_POLICIES, "slicing_hints.seam_policy")
        if self.scarf_seam is not None:
            _check_enum(
                self.scarf_seam, SCARF_SEAM_POLICIES, "slicing_hints.scarf_seam"
            )
        if self.wall_generator is not None:
            _check_enum(
                self.wall_generator, WALL_GENERATORS, "slicing_hints.wall_generator"
            )
        if self.wall_order is not None:
            _check_enum(self.wall_order, WALL_ORDERS, "slicing_hints.wall_order")
        if self.max_volumetric_speed_mm3_s is not None:
            _check_float(
                self.max_volumetric_speed_mm3_s,
                "slicing_hints.max_volumetric_speed_mm3_s",
                min_val=0.0,
                strict_min=True,
            )
        if self.avoid_crossing_walls is not None:
            _check_bool(
                self.avoid_crossing_walls, "slicing_hints.avoid_crossing_walls"
            )
        if self.print_sequence is not None:
            _check_enum(
                self.print_sequence, PRINT_SEQUENCES, "slicing_hints.print_sequence"
            )
        if self.cooling_note is not None:
            _check_str(self.cooling_note, "slicing_hints.cooling_note")

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.max_nozzle_mm is not None:
            out["max_nozzle_mm"] = float(self.max_nozzle_mm)
        if self.layer_height_mm is not None:
            out["layer_height_mm"] = self.layer_height_mm.to_dict()
        if self.supports is not None:
            out["supports"] = self.supports.to_dict()
        if self.seam_policy is not None:
            out["seam_policy"] = self.seam_policy
        if self.scarf_seam is not None:
            out["scarf_seam"] = self.scarf_seam
        if self.wall_generator is not None:
            out["wall_generator"] = self.wall_generator
        if self.wall_order is not None:
            out["wall_order"] = self.wall_order
        if self.max_volumetric_speed_mm3_s is not None:
            out["max_volumetric_speed_mm3_s"] = float(self.max_volumetric_speed_mm3_s)
        if self.avoid_crossing_walls is not None:
            out["avoid_crossing_walls"] = self.avoid_crossing_walls
        if self.print_sequence is not None:
            out["print_sequence"] = self.print_sequence
        if self.cooling_note is not None:
            out["cooling_note"] = self.cooling_note
        return out

    @classmethod
    def from_dict(cls, raw: Any, *, field: str = "slicing_hints") -> SlicingHints:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(
            obj,
            frozenset(
                {
                    "max_nozzle_mm",
                    "layer_height_mm",
                    "supports",
                    "seam_policy",
                    "scarf_seam",
                    "wall_generator",
                    "wall_order",
                    "max_volumetric_speed_mm3_s",
                    "avoid_crossing_walls",
                    "print_sequence",
                    "cooling_note",
                }
            ),
            field,
        )
        return cls(
            max_nozzle_mm=(
                _check_float(
                    obj["max_nozzle_mm"],
                    f"{field}.max_nozzle_mm",
                    min_val=0.0,
                    strict_min=True,
                )
                if "max_nozzle_mm" in obj
                else None
            ),
            layer_height_mm=(
                LayerHeightRange.from_dict(
                    obj["layer_height_mm"], field=f"{field}.layer_height_mm"
                )
                if "layer_height_mm" in obj
                else None
            ),
            supports=(
                SupportHint.from_dict(obj["supports"], field=f"{field}.supports")
                if "supports" in obj
                else None
            ),
            seam_policy=(
                _check_enum(
                    obj["seam_policy"], SEAM_POLICIES, f"{field}.seam_policy"
                )
                if "seam_policy" in obj
                else None
            ),  # type: ignore[arg-type]
            scarf_seam=(
                _check_enum(
                    obj["scarf_seam"], SCARF_SEAM_POLICIES, f"{field}.scarf_seam"
                )
                if "scarf_seam" in obj
                else None
            ),  # type: ignore[arg-type]
            wall_generator=(
                _check_enum(
                    obj["wall_generator"], WALL_GENERATORS, f"{field}.wall_generator"
                )
                if "wall_generator" in obj
                else None
            ),  # type: ignore[arg-type]
            wall_order=(
                _check_enum(obj["wall_order"], WALL_ORDERS, f"{field}.wall_order")
                if "wall_order" in obj
                else None
            ),  # type: ignore[arg-type]
            max_volumetric_speed_mm3_s=(
                _check_float(
                    obj["max_volumetric_speed_mm3_s"],
                    f"{field}.max_volumetric_speed_mm3_s",
                    min_val=0.0,
                    strict_min=True,
                )
                if "max_volumetric_speed_mm3_s" in obj
                else None
            ),
            avoid_crossing_walls=(
                _check_bool(
                    obj["avoid_crossing_walls"], f"{field}.avoid_crossing_walls"
                )
                if "avoid_crossing_walls" in obj
                else None
            ),
            print_sequence=(
                _check_enum(
                    obj["print_sequence"], PRINT_SEQUENCES, f"{field}.print_sequence"
                )
                if "print_sequence" in obj
                else None
            ),  # type: ignore[arg-type]
            cooling_note=(
                _check_str(obj["cooling_note"], f"{field}.cooling_note")
                if "cooling_note" in obj
                else None
            ),
        )


@dataclass(frozen=True, slots=True)
class PostProcessingStep:
    """In-print pause or post-print finishing / hardware installation step."""

    kind: str
    description: str
    z_mm: float | None = None
    selector: Selector | None = None

    def __post_init__(self) -> None:
        _check_enum(self.kind, POST_PROCESSING_KINDS, "post_processing.kind")
        _check_str(self.description, "post_processing.description", non_empty=True)
        if self.z_mm is not None:
            _check_float(self.z_mm, "post_processing.z_mm")
        if self.selector is not None and not isinstance(self.selector, _SELECTOR_TYPES):
            raise IntentValidationError(
                "post_processing.selector must be a Selector or None",
                field="post_processing.selector",
            )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "kind": self.kind,
            "description": self.description,
        }
        if self.z_mm is not None:
            out["z_mm"] = float(self.z_mm)
        if self.selector is not None:
            out["selector"] = self.selector.to_dict()
        return out

    @classmethod
    def from_dict(cls, raw: Any, *, field: str = "post_processing") -> PostProcessingStep:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(
            obj, frozenset({"kind", "description", "z_mm", "selector"}), field
        )
        return cls(
            kind=_check_enum(obj.get("kind"), POST_PROCESSING_KINDS, f"{field}.kind"),
            description=_check_str(
                obj.get("description"), f"{field}.description", non_empty=True
            ),
            z_mm=(
                _check_float(obj["z_mm"], f"{field}.z_mm")
                if "z_mm" in obj
                else None
            ),
            selector=(
                selector_from_dict(obj["selector"], field=f"{field}.selector")
                if "selector" in obj
                else None
            ),
        )


@dataclass(frozen=True, slots=True)
class Provenance:
    """Generator and parameter provenance for reproducibility."""

    generator: str = "vibe-cading"
    generator_version: str | None = None
    model_fqn: str | None = None
    preset_id: str | None = None
    params_sha256: str | None = None
    notes: str | None = None

    def __post_init__(self) -> None:
        _check_str(self.generator, "provenance.generator", non_empty=True)
        if self.generator_version is not None:
            _check_str(
                self.generator_version, "provenance.generator_version", non_empty=True
            )
        if self.model_fqn is not None:
            _check_str(self.model_fqn, "provenance.model_fqn", non_empty=True)
        if self.preset_id is not None:
            _check_str(self.preset_id, "provenance.preset_id", non_empty=True)
        if self.params_sha256 is not None:
            _check_str(self.params_sha256, "provenance.params_sha256", non_empty=True)
            if not _SHA256_RE.match(self.params_sha256):
                raise IntentValidationError(
                    "provenance.params_sha256 must be 64 lowercase hex characters",
                    field="provenance.params_sha256",
                )
        if self.notes is not None:
            _check_str(self.notes, "provenance.notes")

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "generator": self.generator,
            "generator_version": self.generator_version,
            "model_fqn": self.model_fqn,
            "preset_id": self.preset_id,
            "params_sha256": self.params_sha256,
        }
        if self.notes is not None:
            out["notes"] = self.notes
        return out

    @classmethod
    def from_dict(cls, raw: Any, *, field: str = "provenance") -> Provenance:
        obj = _require_mapping(raw, field)
        _check_allowed_keys(
            obj,
            frozenset(
                {
                    "generator",
                    "generator_version",
                    "model_fqn",
                    "preset_id",
                    "params_sha256",
                    "notes",
                }
            ),
            field,
        )
        return cls(
            generator=_check_str(
                obj.get("generator", "vibe-cading"),
                f"{field}.generator",
                non_empty=True,
            ),
            generator_version=(
                _check_str(
                    obj["generator_version"],
                    f"{field}.generator_version",
                    non_empty=True,
                )
                if obj.get("generator_version") is not None
                else None
            ),
            model_fqn=(
                _check_str(obj["model_fqn"], f"{field}.model_fqn", non_empty=True)
                if obj.get("model_fqn") is not None
                else None
            ),
            preset_id=(
                _check_str(obj["preset_id"], f"{field}.preset_id", non_empty=True)
                if obj.get("preset_id") is not None
                else None
            ),
            params_sha256=(
                _check_str(
                    obj["params_sha256"], f"{field}.params_sha256", non_empty=True
                )
                if obj.get("params_sha256") is not None
                else None
            ),
            notes=(
                _check_str(obj["notes"], f"{field}.notes")
                if "notes" in obj
                else None
            ),
        )


# ---------------------------------------------------------------------------
# Root ManufacturingIntent Contract
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ManufacturingIntent:
    """Root CAD-to-Intelligent-Slicer Manufacturing Intent Contract (v1.0)."""

    part: PartIdentity
    tolerances: ToleranceContract
    schema_version: str = INTENT_SCHEMA_VERSION
    coordinate_frame: str = COORDINATE_FRAME
    geometry_ref: GeometryRef | None = None
    environment: ServiceEnvironment | None = None
    material: MaterialIntent | None = None
    orientation: OrientationIntent | None = None
    structural: StructuralIntent | None = None
    features: tuple[FeatureIntent, ...] = ()
    slicing_hints: SlicingHints | None = None
    post_processing: tuple[PostProcessingStep, ...] = ()
    provenance: Provenance | None = None
    extensions: tuple[tuple[str, dict[str, Any]], ...] = ()

    def __post_init__(self) -> None:
        if self.schema_version != INTENT_SCHEMA_VERSION:
            raise IntentValidationError(
                f"schema_version must be {INTENT_SCHEMA_VERSION!r}, got {self.schema_version!r}",
                field="schema_version",
            )
        if self.coordinate_frame != COORDINATE_FRAME:
            raise IntentValidationError(
                f"coordinate_frame must be {COORDINATE_FRAME!r}, got {self.coordinate_frame!r}",
                field="coordinate_frame",
            )
        if not isinstance(self.part, PartIdentity):
            raise IntentValidationError(
                "part must be PartIdentity", field="part"
            )
        if not isinstance(self.tolerances, ToleranceContract):
            raise IntentValidationError(
                "tolerances must be ToleranceContract", field="tolerances"
            )
        if self.geometry_ref is not None and not isinstance(
            self.geometry_ref, GeometryRef
        ):
            raise IntentValidationError(
                "geometry_ref must be GeometryRef or None", field="geometry_ref"
            )
        if self.environment is not None and not isinstance(
            self.environment, ServiceEnvironment
        ):
            raise IntentValidationError(
                "environment must be ServiceEnvironment or None", field="environment"
            )
        if self.material is not None and not isinstance(self.material, MaterialIntent):
            raise IntentValidationError(
                "material must be MaterialIntent or None", field="material"
            )
        if self.orientation is not None and not isinstance(
            self.orientation, OrientationIntent
        ):
            raise IntentValidationError(
                "orientation must be OrientationIntent or None", field="orientation"
            )
        if self.structural is not None and not isinstance(
            self.structural, StructuralIntent
        ):
            raise IntentValidationError(
                "structural must be StructuralIntent or None", field="structural"
            )
        if not isinstance(self.features, tuple) or any(
            not isinstance(f, FeatureIntent) for f in self.features
        ):
            raise IntentValidationError(
                "features must be a tuple of FeatureIntent", field="features"
            )
        seen_feat_ids: set[str] = set()
        for feat in self.features:
            if feat.id in seen_feat_ids:
                raise IntentValidationError(
                    f"Duplicate feature id {feat.id!r} in features",
                    field="features",
                )
            seen_feat_ids.add(feat.id)
        if self.slicing_hints is not None and not isinstance(
            self.slicing_hints, SlicingHints
        ):
            raise IntentValidationError(
                "slicing_hints must be SlicingHints or None", field="slicing_hints"
            )
        if not isinstance(self.post_processing, tuple) or any(
            not isinstance(p, PostProcessingStep) for p in self.post_processing
        ):
            raise IntentValidationError(
                "post_processing must be a tuple of PostProcessingStep",
                field="post_processing",
            )
        if self.provenance is not None and not isinstance(self.provenance, Provenance):
            raise IntentValidationError(
                "provenance must be Provenance or None", field="provenance"
            )
        if not isinstance(self.extensions, tuple):
            raise IntentValidationError(
                "extensions must be a tuple of (x-key, dict) pairs",
                field="extensions",
            )
        seen_ext: set[str] = set()
        for pair in self.extensions:
            if not (isinstance(pair, tuple) and len(pair) == 2):
                raise IntentValidationError(
                    "extensions entries must be (key, object) 2-tuples",
                    field="extensions",
                )
            key, val = pair
            if not isinstance(key, str) or not _EXT_KEY_RE.match(key):
                raise IntentValidationError(
                    f"Extension key {key!r} must match {_EXT_KEY_RE.pattern}",
                    field=f"extensions.{key}",
                )
            if key in seen_ext:
                raise IntentValidationError(
                    f"Duplicate extension key {key!r}",
                    field=f"extensions.{key}",
                )
            if not isinstance(val, Mapping):
                raise IntentValidationError(
                    f"extensions.{key} must be an object/mapping",
                    field=f"extensions.{key}",
                )
            _check_json_finite(val, f"extensions.{key}")
            seen_ext.add(key)

    def extensions_dict(self) -> dict[str, dict[str, Any]]:
        """Return a deterministically key-sorted dict view of :attr:`extensions`."""
        def _sort_obj(val: Any) -> Any:
            if isinstance(val, Mapping):
                return {k: _sort_obj(val[k]) for k in sorted(val.keys())}
            if isinstance(val, (list, tuple)):
                return [_sort_obj(item) for item in val]
            return val

        return {
            k: _sort_obj(v)
            for k, v in sorted(self.extensions, key=lambda pair: pair[0])
        }

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "schema_version": self.schema_version,
            "coordinate_frame": self.coordinate_frame,
            "part": self.part.to_dict(),
        }
        if self.geometry_ref is not None:
            out["geometry_ref"] = self.geometry_ref.to_dict()
        out["tolerances"] = self.tolerances.to_dict()
        if self.environment is not None:
            out["environment"] = self.environment.to_dict()
        if self.material is not None:
            out["material"] = self.material.to_dict()
        if self.orientation is not None:
            out["orientation"] = self.orientation.to_dict()
        if self.structural is not None:
            out["structural"] = self.structural.to_dict()
        if self.features:
            out["features"] = [f.to_dict() for f in self.features]
        if self.slicing_hints is not None:
            out["slicing_hints"] = self.slicing_hints.to_dict()
        if self.post_processing:
            out["post_processing"] = [p.to_dict() for p in self.post_processing]
        if self.provenance is not None:
            out["provenance"] = self.provenance.to_dict()
        if self.extensions:
            out["extensions"] = self.extensions_dict()
        return out

    def to_json(self, *, indent: int = 2) -> str:
        """Serialize to canonical UTF-8 JSON with ``allow_nan=False``."""
        return json.dumps(self.to_dict(), indent=indent, allow_nan=False) + "\n"

    @classmethod
    def from_dict(cls, raw: Any) -> ManufacturingIntent:
        """Validate and parse a raw JSON mapping into :class:`ManufacturingIntent`."""
        obj = _require_mapping(raw, "ManufacturingIntent")
        _check_allowed_keys(
            obj,
            frozenset(
                {
                    "schema_version",
                    "coordinate_frame",
                    "part",
                    "geometry_ref",
                    "tolerances",
                    "environment",
                    "material",
                    "orientation",
                    "structural",
                    "features",
                    "slicing_hints",
                    "post_processing",
                    "provenance",
                    "extensions",
                }
            ),
            "",
        )
        if "schema_version" not in obj:
            raise IntentValidationError(
                "Missing required field 'schema_version'", field="schema_version"
            )
        if "coordinate_frame" not in obj:
            raise IntentValidationError(
                "Missing required field 'coordinate_frame'", field="coordinate_frame"
            )
        if "part" not in obj:
            raise IntentValidationError("Missing required field 'part'", field="part")
        if "tolerances" not in obj:
            raise IntentValidationError(
                "Missing required field 'tolerances'", field="tolerances"
            )

        feats_raw = obj.get("features", ())
        if not isinstance(feats_raw, (list, tuple)):
            raise IntentValidationError("features must be a list", field="features")
        pp_raw = obj.get("post_processing", ())
        if not isinstance(pp_raw, (list, tuple)):
            raise IntentValidationError(
                "post_processing must be a list", field="post_processing"
            )
        ext_pairs: tuple[tuple[str, dict[str, Any]], ...] = ()
        if "extensions" in obj:
            ext_map = _require_mapping(obj["extensions"], "extensions")
            pairs: list[tuple[str, dict[str, Any]]] = []
            for k, v in ext_map.items():
                if not isinstance(k, str):
                    raise IntentValidationError(
                        "extensions keys must be strings", field="extensions"
                    )
                if not isinstance(v, Mapping):
                    raise IntentValidationError(
                        f"extensions.{k} must be an object", field=f"extensions.{k}"
                    )
                pairs.append((k, dict(v)))
            ext_pairs = tuple(pairs)

        return cls(
            schema_version=_check_str(
                obj["schema_version"], "schema_version", non_empty=True
            ),
            coordinate_frame=_check_str(
                obj["coordinate_frame"],
                "coordinate_frame",
                non_empty=True,
            ),
            part=PartIdentity.from_dict(obj["part"], field="part"),
            geometry_ref=(
                GeometryRef.from_dict(obj["geometry_ref"], field="geometry_ref")
                if "geometry_ref" in obj
                else None
            ),
            tolerances=ToleranceContract.from_dict(obj["tolerances"], field="tolerances"),
            environment=(
                ServiceEnvironment.from_dict(obj["environment"], field="environment")
                if "environment" in obj
                else None
            ),
            material=(
                MaterialIntent.from_dict(obj["material"], field="material")
                if "material" in obj
                else None
            ),
            orientation=(
                OrientationIntent.from_dict(obj["orientation"], field="orientation")
                if "orientation" in obj
                else None
            ),
            structural=(
                StructuralIntent.from_dict(obj["structural"], field="structural")
                if "structural" in obj
                else None
            ),
            features=tuple(
                FeatureIntent.from_dict(f, field=f"features[{i}]")
                for i, f in enumerate(feats_raw)
            ),
            slicing_hints=(
                SlicingHints.from_dict(obj["slicing_hints"], field="slicing_hints")
                if "slicing_hints" in obj
                else None
            ),
            post_processing=tuple(
                PostProcessingStep.from_dict(p, field=f"post_processing[{i}]")
                for i, p in enumerate(pp_raw)
            ),
            provenance=(
                Provenance.from_dict(obj["provenance"], field="provenance")
                if "provenance" in obj
                else None
            ),
            extensions=ext_pairs,
        )

    @classmethod
    def from_json(cls, text: str) -> ManufacturingIntent:
        """Parse and validate a JSON string into :class:`ManufacturingIntent`."""
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise IntentValidationError(f"Invalid JSON: {exc}") from exc
        return cls.from_dict(parsed)


def _serialize_observed_profiles(
    profiles_observed: Sequence[Any] | None,
) -> list[dict[str, Any]] | None:
    if not profiles_observed or len(profiles_observed) <= 1:
        return None
    _missing = object()
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in profiles_observed:
        if isinstance(entry, Mapping):
            name = entry.get("name")
            proc = entry["process"] if "process" in entry else _missing
            grades_raw = entry.get("grades")
            grades = (
                ToleranceGradesSpec.from_profile(grades_raw).to_dict()
                if grades_raw is not None
                else None
            )
            item: dict[str, Any] = {
                "name": str(name) if name is not None else None,
            }
            if proc is not _missing:
                item["process"] = _check_enum(
                    proc, PROCESS_TYPES, "profiles_observed.process"
                )
            item["grades"] = grades
        else:
            name = getattr(entry, "name", None)
            proc = getattr(entry, "process", _missing)
            item = {
                "name": str(name) if isinstance(name, str) else None,
            }
            if proc is not _missing:
                item["process"] = _check_enum(
                    proc, PROCESS_TYPES, "profiles_observed.process"
                )
            item["grades"] = ToleranceGradesSpec.from_profile(entry).to_dict()
        key = json.dumps(item, sort_keys=True, separators=(",", ":"), allow_nan=False)
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out if len(out) > 1 else None


def _merge_vibe_extensions(
    base_extensions: tuple[tuple[str, dict[str, Any]], ...],
    extra_vibe_data: Mapping[str, Any] | None,
) -> tuple[tuple[str, dict[str, Any]], ...]:
    if not extra_vibe_data:
        return base_extensions
    ext_map = {k: dict(v) for k, v in base_extensions}
    vibe_ext = dict(ext_map.get("x-vibe-cading", {}))
    for k, v in extra_vibe_data.items():
        vibe_ext[k] = v
    ext_map["x-vibe-cading"] = vibe_ext
    return tuple((k, ext_map[k]) for k in sorted(ext_map.keys()))


def synthesize_intent(
    *,
    declared: ManufacturingIntent | None = None,
    part_name: str,
    title: str = "",
    summary: str = "",
    tags: Sequence[str] = (),
    bbox_mm: tuple[tuple[float, float, float], tuple[float, float, float]] | None = None,
    body_count: int = 1,
    source_format: Literal["3mf", "step", "stl", "other"] | None = None,
    source_sha256: str | None = None,
    profile_name: str | None = None,
    profile_process: Literal["fdm", "sla", "sls", "cnc", "other"] | None = None,
    profile_applied: bool | None = None,
    profile_grades: ToleranceGradesSpec | Any | None = None,
    profiles_observed: Sequence[Any] | None = None,
    generator: str = "vibe-cading",
    generator_version: str | None = None,
    model_fqn: str | None = None,
    preset_id: str | None = None,
    params_sha256: str | None = None,
    notes: str | None = None,
) -> ManufacturingIntent:
    """Merge runtime export facts with an optional model-declared intent.

    Model-authored intent fields (``environment``, ``material``, ``orientation``,
    ``structural``, ``features``, ``slicing_hints``, ``post_processing``,
    ``extensions``, and explicit tolerance policies) are preserved verbatim;
    missing runtime facts (actual ``ToleranceProfile`` grades, exported
    bounding box, ``source_sha256``, and provenance) are filled in cleanly.
    When multiple tolerance profiles are observed in a composite build,
    ``profiles_observed`` is preserved under ``extensions["x-vibe-cading"]``.
    """
    resolved_grades: ToleranceGradesSpec | None = None
    if isinstance(profile_grades, ToleranceGradesSpec):
        resolved_grades = profile_grades
    elif profile_grades is not None:
        resolved_grades = ToleranceGradesSpec.from_profile(profile_grades)

    _missing = object()
    raw_process: Any = profile_process if profile_process is not None else _missing
    if raw_process is _missing and profile_grades is not None:
        if isinstance(profile_grades, Mapping):
            if "process" in profile_grades:
                raw_process = profile_grades["process"]
        else:
            raw_process = getattr(profile_grades, "process", _missing)
    validated_runtime_process: Literal["fdm", "sla", "sls", "cnc", "other"] | None = (
        _check_enum(raw_process, PROCESS_TYPES, "tolerances.process")  # type: ignore[assignment]
        if raw_process is not _missing
        else None
    )

    obs_list = _serialize_observed_profiles(profiles_observed)
    extra_vibe = {"profiles_observed": obs_list} if obs_list is not None else None

    runtime_geom = (
        GeometryRef(
            bbox_min_mm=bbox_mm[0],
            bbox_max_mm=bbox_mm[1],
            body_count=max(1, int(body_count)),
            source_format=source_format,
            source_sha256=source_sha256,
        )
        if bbox_mm is not None
        else None
    )

    runtime_prov = Provenance(
        generator=generator,
        generator_version=generator_version,
        model_fqn=model_fqn,
        preset_id=preset_id,
        params_sha256=params_sha256,
        notes=notes if notes else None,
    )

    if declared is None:
        slug = slugify_part_name(part_name)
        baked_in = True if profile_applied is not False else False
        process: Literal["fdm", "sla", "sls", "cnc", "other"] = (
            validated_runtime_process
            if validated_runtime_process is not None
            else "fdm"
        )
        return ManufacturingIntent(
            part=PartIdentity(
                name=slug,
                title=title or part_name,
                summary=summary,
                tags=tuple(t for t in tags if isinstance(t, str) and t.strip()),
            ),
            geometry_ref=runtime_geom,
            tolerances=ToleranceContract(
                baked_in=baked_in,
                process=process,
                profile_name=profile_name,
                applied=profile_applied,
                grades=resolved_grades if baked_in else None,
                xy_compensation_policy=(
                    "preserve_zero" if baked_in else "slicer_managed"
                ),
            ),
            provenance=runtime_prov,
            extensions=_merge_vibe_extensions((), extra_vibe),
        )

    # Merge runtime facts onto model-declared intent without clobbering author intent.
    merged_geom = runtime_geom if runtime_geom is not None else declared.geometry_ref
    if declared.geometry_ref is not None and runtime_geom is not None:
        same_geom = (
            declared.geometry_ref.bbox_min_mm == runtime_geom.bbox_min_mm
            and declared.geometry_ref.bbox_max_mm == runtime_geom.bbox_max_mm
            and declared.geometry_ref.body_count == runtime_geom.body_count
            and (
                runtime_geom.source_format is None
                or declared.geometry_ref.source_format == runtime_geom.source_format
            )
        )
        resolved_sha = (
            runtime_geom.source_sha256
            if runtime_geom.source_sha256 is not None
            else (declared.geometry_ref.source_sha256 if same_geom else None)
        )
        merged_geom = GeometryRef(
            bbox_min_mm=runtime_geom.bbox_min_mm,
            bbox_max_mm=runtime_geom.bbox_max_mm,
            body_count=runtime_geom.body_count,
            source_format=runtime_geom.source_format or declared.geometry_ref.source_format,
            source_sha256=resolved_sha,
        )
    elif declared.geometry_ref is not None and source_sha256 is not None:
        merged_geom = GeometryRef(
            bbox_min_mm=declared.geometry_ref.bbox_min_mm,
            bbox_max_mm=declared.geometry_ref.bbox_max_mm,
            body_count=declared.geometry_ref.body_count,
            source_format=source_format or declared.geometry_ref.source_format,
            source_sha256=source_sha256,
        )

    dt = declared.tolerances
    if dt.baked_in:
        if profile_applied is True:
            merged_prof_name = profile_name if profile_name is not None else dt.profile_name
            merged_process = (
                validated_runtime_process
                if validated_runtime_process is not None
                else dt.process
            )
            if resolved_grades is not None:
                merged_grades = resolved_grades
            elif profile_name is not None and profile_name != dt.profile_name:
                # Never pair a new runtime profile_name with stale declared grades.
                merged_grades = None
            else:
                merged_grades = dt.grades
            merged_applied: bool | None = True
        else:
            # Never overwrite a model's declared baked-in profile/grades with an
            # unread ambient profile when runtime observed zero profile reads.
            merged_prof_name = dt.profile_name
            merged_process = dt.process
            merged_grades = dt.grades
            if dt.applied is not None or dt.grades is not None or dt.profile_name is not None:
                merged_applied = dt.applied
            else:
                merged_applied = profile_applied
    else:
        # Nominal CAD model (baked_in=False): never stamp runtime applied=True or grades.
        merged_prof_name = dt.profile_name
        merged_process = dt.process
        merged_grades = dt.grades
        merged_applied = dt.applied if dt.applied is not None else False

    merged_tol = ToleranceContract(
        baked_in=dt.baked_in,
        process=merged_process,
        profile_name=merged_prof_name,
        applied=merged_applied,
        grades=merged_grades,
        design_assumptions=dt.design_assumptions,
        xy_compensation_policy=dt.xy_compensation_policy,
        elephant_foot_relief_modeled=dt.elephant_foot_relief_modeled,
    )

    dp = declared.provenance
    merged_prov = Provenance(
        generator=dp.generator if dp is not None else runtime_prov.generator,
        generator_version=(
            runtime_prov.generator_version
            if runtime_prov.generator_version is not None
            else (dp.generator_version if dp is not None else None)
        ),
        model_fqn=(
            runtime_prov.model_fqn
            if runtime_prov.model_fqn is not None
            else (dp.model_fqn if dp is not None else None)
        ),
        preset_id=(
            runtime_prov.preset_id
            if runtime_prov.preset_id is not None
            else (dp.preset_id if dp is not None else None)
        ),
        params_sha256=(
            runtime_prov.params_sha256
            if runtime_prov.params_sha256 is not None
            else (dp.params_sha256 if dp is not None else None)
        ),
        notes=(
            dp.notes
            if (dp is not None and dp.notes)
            else runtime_prov.notes
        ),
    )

    return ManufacturingIntent(
        schema_version=declared.schema_version,
        coordinate_frame=declared.coordinate_frame,
        part=declared.part,
        geometry_ref=merged_geom,
        tolerances=merged_tol,
        environment=declared.environment,
        material=declared.material,
        orientation=declared.orientation,
        structural=declared.structural,
        features=declared.features,
        slicing_hints=declared.slicing_hints,
        post_processing=declared.post_processing,
        provenance=merged_prov,
        extensions=_merge_vibe_extensions(declared.extensions, extra_vibe),
    )


# ---------------------------------------------------------------------------
# JSON Schema Draft 2020-12 Emitter
# ---------------------------------------------------------------------------


def manufacturing_intent_json_schema() -> dict[str, Any]:
    """Return the canonical JSON Schema Draft 2020-12 for ``ManufacturingIntent`` v1.0."""
    vec3_schema: dict[str, Any] = {
        "type": "array",
        "prefixItems": [{"type": "number"}, {"type": "number"}, {"type": "number"}],
        "minItems": 3,
        "maxItems": 3,
        "items": False,
    }
    sha256_schema: dict[str, Any] = {
        "type": ["string", "null"],
        "pattern": "^[0-9a-f]{64}$",
    }
    non_empty_str: dict[str, Any] = {
        "type": "string",
        "minLength": 1,
        "pattern": r"\S",
    }
    nullable_non_empty_str: dict[str, Any] = {
        "type": ["string", "null"],
        "minLength": 1,
        "pattern": r"\S",
    }
    strength_enum = sorted(STRENGTHS)
    material_enum = sorted(MATERIAL_FAMILIES)

    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://vibe-cading.org/schemas/manufacturing_intent/v1.0.json",
        "title": "ManufacturingIntent",
        "description": (
            "Shared CAD-to-Intelligent-Slicer Manufacturing Intent Contract (v1.0). "
            "Separates immutable design intent and baked-in tolerances from advisory slicing hints."
        ),
        "type": "object",
        "additionalProperties": False,
        "required": ["schema_version", "coordinate_frame", "part", "tolerances"],
        "properties": {
            "schema_version": {"const": INTENT_SCHEMA_VERSION},
            "coordinate_frame": {"const": COORDINATE_FRAME},
            "part": {"$ref": "#/$defs/PartIdentity"},
            "geometry_ref": {"$ref": "#/$defs/GeometryRef"},
            "tolerances": {"$ref": "#/$defs/ToleranceContract"},
            "environment": {"$ref": "#/$defs/ServiceEnvironment"},
            "material": {"$ref": "#/$defs/MaterialIntent"},
            "orientation": {"$ref": "#/$defs/OrientationIntent"},
            "structural": {"$ref": "#/$defs/StructuralIntent"},
            "features": {
                "type": "array",
                "items": {"$ref": "#/$defs/FeatureIntent"},
            },
            "slicing_hints": {"$ref": "#/$defs/SlicingHints"},
            "post_processing": {
                "type": "array",
                "items": {"$ref": "#/$defs/PostProcessingStep"},
            },
            "provenance": {"$ref": "#/$defs/Provenance"},
            "extensions": {
                "type": "object",
                "additionalProperties": False,
                "patternProperties": {
                    "^x-[a-z0-9][a-z0-9_-]*$": {"type": "object"}
                },
            },
        },
        "$defs": {
            "Vec3": vec3_schema,
            "Selector": {
                "oneOf": [
                    {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["type"],
                        "properties": {"type": {"const": "whole_part"}},
                    },
                    {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["type", "name"],
                        "properties": {
                            "type": {"const": "body"},
                            "name": dict(non_empty_str),
                        },
                    },
                    {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["type", "min_mm", "max_mm"],
                        "properties": {
                            "type": {"const": "bbox"},
                            "min_mm": {"$ref": "#/$defs/Vec3"},
                            "max_mm": {"$ref": "#/$defs/Vec3"},
                        },
                    },
                    {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["type", "origin_mm", "axis", "radius_mm", "length_mm"],
                        "properties": {
                            "type": {"const": "cylinder"},
                            "origin_mm": {"$ref": "#/$defs/Vec3"},
                            "axis": {"$ref": "#/$defs/Vec3"},
                            "radius_mm": {"type": "number", "exclusiveMinimum": 0},
                            "length_mm": {"type": "number", "exclusiveMinimum": 0},
                            "margin_mm": {"type": "number", "minimum": 0},
                        },
                    },
                    {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["type", "point_mm", "normal"],
                        "properties": {
                            "type": {"const": "plane_face"},
                            "point_mm": {"$ref": "#/$defs/Vec3"},
                            "normal": {"$ref": "#/$defs/Vec3"},
                            "tolerance_mm": {"type": "number", "exclusiveMinimum": 0},
                        },
                    },
                ]
            },
            "BodySpec": {
                "type": "object",
                "additionalProperties": False,
                "required": ["id", "name"],
                "properties": {
                    "id": dict(non_empty_str),
                    "name": dict(non_empty_str),
                    "role": {"type": "string", "enum": sorted(BODY_ROLES)},
                    "material_override": {
                        "oneOf": [{"$ref": "#/$defs/MaterialIntent"}, {"type": "null"}]
                    },
                },
            },
            "PartIdentity": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name"],
                "properties": {
                    "name": {"type": "string", "pattern": "^[a-z0-9][a-z0-9_-]*$"},
                    "title": {"type": "string"},
                    "summary": {"type": "string"},
                    "tags": {
                        "type": "array",
                        "items": dict(non_empty_str),
                    },
                    "bodies": {
                        "type": "array",
                        "items": {"$ref": "#/$defs/BodySpec"},
                    },
                },
            },
            "GeometryRef": {
                "type": "object",
                "additionalProperties": False,
                "required": ["bbox_mm"],
                "properties": {
                    "bbox_mm": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["min", "max"],
                        "properties": {
                            "min": {"$ref": "#/$defs/Vec3"},
                            "max": {"$ref": "#/$defs/Vec3"},
                        },
                    },
                    "body_count": {"type": "integer", "minimum": 1},
                    "source_format": {
                        "type": ["string", "null"],
                        "enum": sorted(SOURCE_FORMATS) + [None],
                    },
                    "source_sha256": sha256_schema,
                },
            },
            "FitGradeSpec": {
                "type": "object",
                "additionalProperties": False,
                "required": ["radial_mm", "axial_mm"],
                "properties": {
                    "radial_mm": {"type": "number"},
                    "axial_mm": {"type": "number"},
                    "slot_mm": {"type": "number"},
                },
            },
            "ToleranceGradesSpec": {
                "type": "object",
                "additionalProperties": False,
                "required": ["free", "slip", "press"],
                "properties": {
                    "free": {"$ref": "#/$defs/FitGradeSpec"},
                    "slip": {"$ref": "#/$defs/FitGradeSpec"},
                    "press": {"$ref": "#/$defs/FitGradeSpec"},
                },
            },
            "DesignAssumptions": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "nozzle_mm": {"type": "number", "exclusiveMinimum": 0},
                    "line_width_mm": {"type": "number", "exclusiveMinimum": 0},
                    "layer_height_mm": {"type": "number", "exclusiveMinimum": 0},
                    "max_overhang_deg": {"type": "number", "minimum": 0, "maximum": 90},
                    "max_bridge_mm": {"type": "number", "minimum": 0},
                },
            },
            "ToleranceContract": {
                "type": "object",
                "additionalProperties": False,
                "required": ["baked_in"],
                "properties": {
                    "baked_in": {"type": "boolean"},
                    "process": {"type": "string", "enum": sorted(PROCESS_TYPES)},
                    "profile_name": dict(nullable_non_empty_str),
                    "applied": {"type": ["boolean", "null"]},
                    "grades": {
                        "oneOf": [
                            {"$ref": "#/$defs/ToleranceGradesSpec"},
                            {"type": "null"},
                        ]
                    },
                    "design_assumptions": {"$ref": "#/$defs/DesignAssumptions"},
                    "xy_compensation_policy": {
                        "type": "string",
                        "enum": sorted(XY_COMPENSATION_POLICIES),
                    },
                    "elephant_foot_relief_modeled": {"type": "boolean"},
                },
            },
            "ServiceEnvironment": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "service_temp_continuous_c": {
                        "type": ["number", "null"],
                        "minimum": -273.15,
                    },
                    "service_temp_peak_c": {
                        "type": ["number", "null"],
                        "minimum": -273.15,
                    },
                    "load_type": {
                        "type": ["string", "null"],
                        "enum": sorted(LOAD_TYPES) + [None],
                    },
                    "uv_outdoor": {"type": "boolean"},
                    "moisture_exposure": {
                        "type": "string",
                        "enum": sorted(MOISTURE_EXPOSURES),
                    },
                    "chemical_exposure": {
                        "type": "array",
                        "items": dict(non_empty_str),
                    },
                    "flex_required": {"type": "boolean"},
                    "target_shore_hardness": dict(nullable_non_empty_str),
                },
            },
            "MaterialRecommendation": {
                "type": "object",
                "additionalProperties": False,
                "required": ["family", "reason"],
                "properties": {
                    "family": {"type": "string", "enum": material_enum},
                    "grade_hint": dict(nullable_non_empty_str),
                    "strength": {"type": "string", "enum": sorted(POSITIVE_STRENGTHS)},
                    "reason": dict(non_empty_str),
                    "rule_ref": dict(nullable_non_empty_str),
                },
            },
            "MaterialExclusion": {
                "type": "object",
                "additionalProperties": False,
                "required": ["family", "reason"],
                "properties": {
                    "family": {"type": "string", "enum": material_enum},
                    "strength": {"type": "string", "enum": sorted(NEGATIVE_STRENGTHS)},
                    "reason": dict(non_empty_str),
                    "rule_ref": dict(nullable_non_empty_str),
                },
            },
            "PrinterGates": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "nozzle_hardness": {
                        "type": "string",
                        "enum": sorted(NOZZLE_HARDNESSES),
                    },
                    "enclosure_required": {"type": "boolean"},
                    "ventilation_required": {"type": "boolean"},
                    "drying_recommended": {"type": "boolean"},
                },
            },
            "MaterialIntent": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "recommended": {
                        "type": "array",
                        "items": {"$ref": "#/$defs/MaterialRecommendation"},
                    },
                    "excluded": {
                        "type": "array",
                        "items": {"$ref": "#/$defs/MaterialExclusion"},
                    },
                    "printer_gates": {"$ref": "#/$defs/PrinterGates"},
                },
            },
            "OrientationCandidate": {
                "type": "object",
                "additionalProperties": False,
                "required": ["up_axis", "reason"],
                "properties": {
                    "up_axis": {"$ref": "#/$defs/Vec3"},
                    "bed_face": {
                        "oneOf": [{"$ref": "#/$defs/Selector"}, {"type": "null"}]
                    },
                    "strength": {"type": "string", "enum": strength_enum},
                    "reason": dict(non_empty_str),
                    "rule_ref": dict(nullable_non_empty_str),
                },
            },
            "OrientationIntent": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "candidates": {
                        "type": "array",
                        "items": {"$ref": "#/$defs/OrientationCandidate"},
                    },
                    "allow_auto_reorient": {"type": "boolean"},
                    "adhesion_hint": {
                        "type": "string",
                        "enum": sorted(ADHESION_HINTS),
                    },
                },
            },
            "LoadCase": {
                "type": "object",
                "additionalProperties": False,
                "required": ["label", "kind", "axis", "reason"],
                "properties": {
                    "label": dict(non_empty_str),
                    "kind": {"type": "string", "enum": sorted(LOAD_CASE_KINDS)},
                    "axis": {"$ref": "#/$defs/Vec3"},
                    "duty": {"type": "string", "enum": sorted(LOAD_TYPES)},
                    "reason": dict(non_empty_str),
                    "rule_ref": dict(nullable_non_empty_str),
                },
            },
            "RegionRequirement": {
                "type": "object",
                "additionalProperties": False,
                "minProperties": 1,
                "properties": {
                    "min_wall_loops": {"type": "integer", "minimum": 1},
                    "min_wall_thickness_mm": {"type": "number", "exclusiveMinimum": 0},
                    "min_infill_pct": {"type": "number", "minimum": 0, "maximum": 100},
                    "solid": {"type": "boolean"},
                },
            },
            "ReinforcedRegion": {
                "type": "object",
                "additionalProperties": False,
                "required": ["label", "selector", "requirement", "reason"],
                "properties": {
                    "label": dict(non_empty_str),
                    "selector": {"$ref": "#/$defs/Selector"},
                    "strength": {"type": "string", "enum": strength_enum},
                    "requirement": {"$ref": "#/$defs/RegionRequirement"},
                    "reason": dict(non_empty_str),
                },
            },
            "StructuralIntent": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "safety_factor": {"type": ["number", "null"], "minimum": 1.0},
                    "min_wall_thickness_mm": {
                        "type": ["number", "null"],
                        "exclusiveMinimum": 0,
                    },
                    "min_wall_loops": {"type": ["integer", "null"], "minimum": 1},
                    "min_top_bottom_thickness_mm": {
                        "type": ["number", "null"],
                        "exclusiveMinimum": 0,
                    },
                    "min_infill_pct": {
                        "type": ["number", "null"],
                        "minimum": 0,
                        "maximum": 100,
                    },
                    "preferred_infill_patterns": {
                        "type": "array",
                        "items": {"type": "string", "enum": sorted(INFILL_PATTERNS)},
                    },
                    "load_cases": {
                        "type": "array",
                        "items": {"$ref": "#/$defs/LoadCase"},
                    },
                    "reinforced_regions": {
                        "type": "array",
                        "items": {"$ref": "#/$defs/ReinforcedRegion"},
                    },
                },
            },
            "FeatureConstraint": {
                "type": "object",
                "additionalProperties": False,
                "required": ["rule", "reason"],
                "properties": {
                    "rule": {"type": "string", "enum": sorted(CONSTRAINT_RULES)},
                    "value": {},
                    "strength": {"type": "string", "enum": strength_enum},
                    "reason": dict(non_empty_str),
                },
            },
            "FeatureIntent": {
                "type": "object",
                "additionalProperties": False,
                "required": ["id", "label", "kind", "selector"],
                "properties": {
                    "id": dict(non_empty_str),
                    "label": dict(non_empty_str),
                    "kind": {"type": "string", "enum": sorted(FEATURE_KINDS)},
                    "fit_grade": {
                        "type": ["string", "null"],
                        "enum": sorted(FIT_GRADES) + [None],
                    },
                    "selector": {"$ref": "#/$defs/Selector"},
                    "constraints": {
                        "type": "array",
                        "items": {"$ref": "#/$defs/FeatureConstraint"},
                    },
                },
            },
            "LayerHeightRange": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "min": {"type": "number", "exclusiveMinimum": 0},
                    "target": {"type": "number", "exclusiveMinimum": 0},
                    "max": {"type": "number", "exclusiveMinimum": 0},
                },
            },
            "SupportHint": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "policy": {"type": "string", "enum": sorted(SUPPORT_POLICIES)},
                    "type": {"type": "string", "enum": sorted(SUPPORT_TYPES)},
                    "interface_material": {
                        "type": ["string", "null"],
                        "enum": material_enum + [None],
                    },
                    "reason": {"type": "string"},
                },
            },
            "SlicingHints": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "max_nozzle_mm": {"type": "number", "exclusiveMinimum": 0},
                    "layer_height_mm": {"$ref": "#/$defs/LayerHeightRange"},
                    "supports": {"$ref": "#/$defs/SupportHint"},
                    "seam_policy": {"type": "string", "enum": sorted(SEAM_POLICIES)},
                    "scarf_seam": {
                        "type": "string",
                        "enum": sorted(SCARF_SEAM_POLICIES),
                    },
                    "wall_generator": {
                        "type": "string",
                        "enum": sorted(WALL_GENERATORS),
                    },
                    "wall_order": {"type": "string", "enum": sorted(WALL_ORDERS)},
                    "max_volumetric_speed_mm3_s": {
                        "type": "number",
                        "exclusiveMinimum": 0,
                    },
                    "avoid_crossing_walls": {"type": "boolean"},
                    "print_sequence": {
                        "type": "string",
                        "enum": sorted(PRINT_SEQUENCES),
                    },
                    "cooling_note": {"type": "string"},
                },
            },
            "PostProcessingStep": {
                "type": "object",
                "additionalProperties": False,
                "required": ["kind", "description"],
                "properties": {
                    "kind": {"type": "string", "enum": sorted(POST_PROCESSING_KINDS)},
                    "z_mm": {"type": "number"},
                    "description": dict(non_empty_str),
                    "selector": {"$ref": "#/$defs/Selector"},
                },
            },
            "Provenance": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "generator": dict(non_empty_str),
                    "generator_version": dict(nullable_non_empty_str),
                    "model_fqn": dict(nullable_non_empty_str),
                    "preset_id": dict(nullable_non_empty_str),
                    "params_sha256": sha256_schema,
                    "notes": {"type": "string"},
                },
            },
        },
    }


# ---------------------------------------------------------------------------
# Carriers: STEP fenced comment, 3MF Metadata entry, Sidecar, Discovery
# ---------------------------------------------------------------------------


def coerce_intent(intent: ManufacturingIntent | Mapping[str, Any]) -> ManufacturingIntent:
    """Validate and return a :class:`ManufacturingIntent` instance."""
    if isinstance(intent, ManufacturingIntent):
        return intent
    if isinstance(intent, Mapping):
        return ManufacturingIntent.from_dict(intent)
    raise IntentValidationError(
        f"Expected ManufacturingIntent or mapping, got {type(intent).__name__}"
    )


def _escape_step_comment_json(payload_json: str) -> str:
    """Escape ``*/`` inside JSON strings so ISO 10303-21 comments never terminate early."""
    return payload_json.replace("*/", r"\u002a/")


_STEP_INTENT_END_MARKER = STEP_INTENT_END[:-2].rstrip()  # "MANUFACTURING_INTENT_V1_END"
_DATA_TOKEN_RE = re.compile(r"DATA[ \t]*;")


def _scan_step_header(
    line_iter: Any,
) -> tuple[list[tuple[int, int, str]], int | None, str]:
    """Scan ISO 10303-21 lines up to top-level ``DATA;`` (streaming-safe).

    Properly handles ISO 10303-21 single-quoted string literals (with ``''``
    escapes), single- and multi-line ``/* ... */`` comments (including multiple
    comments and ``*/ DATA;`` on one line), and fenced
    ``/* MANUFACTURING_INTENT_V1_BEGIN ... MANUFACTURING_INTENT_V1_END */``
    blocks.

    Returns ``(intent_spans, data_offset, scanned_header_text)`` where each
    entry in *intent_spans* is ``(start_offset, end_offset, json_payload)``
    relative to *scanned_header_text*.
    """
    state = "NORMAL"  # NORMAL | IN_STRING | IN_COMMENT | IN_INTENT
    chunks: list[str] = []
    offset = 0
    intent_spans: list[tuple[int, int, str]] = []
    intent_start = 0
    intent_buf: list[str] = []
    data_offset: int | None = None

    for raw_line in line_iter:
        chunks.append(raw_line)
        line_base = offset
        n = len(raw_line)
        pos = 0

        while pos < n:
            if state == "IN_STRING":
                q = raw_line.find("'", pos)
                if q == -1:
                    pos = n
                elif q + 1 < n and raw_line[q + 1] == "'":
                    pos = q + 2  # ISO 10303-21 doubled quote escape
                else:
                    pos = q + 1
                    state = "NORMAL"
                continue

            if state == "IN_COMMENT":
                close = raw_line.find("*/", pos)
                if close == -1:
                    pos = n
                else:
                    pos = close + 2
                    state = "NORMAL"
                continue

            if state == "IN_INTENT":
                close = raw_line.find("*/", pos)
                if close == -1:
                    intent_buf.append(raw_line[pos:])
                    pos = n
                else:
                    intent_buf.append(raw_line[pos:close])
                    raw_body = "".join(intent_buf)
                    rstripped = raw_body.rstrip(" \t\r\n")
                    if not rstripped.endswith(_STEP_INTENT_END_MARKER):
                        raise IntentValidationError(
                            f"Malformed {STEP_INTENT_BEGIN!r} block: missing "
                            f"{_STEP_INTENT_END_MARKER!r} before closing '*/'"
                        )
                    payload = rstripped[: -len(_STEP_INTENT_END_MARKER)].strip("\r\n")
                    end_offset = line_base + close + 2
                    intent_spans.append((intent_start, end_offset, payload))
                    intent_buf.clear()
                    pos = close + 2
                    state = "NORMAL"
                continue

            # state == "NORMAL"
            ch = raw_line[pos]
            if ch == "'":
                state = "IN_STRING"
                pos += 1
                continue
            if ch == "/" and pos + 1 < n and raw_line[pos + 1] == "*":
                if raw_line.startswith(STEP_INTENT_BEGIN, pos):
                    after_begin = pos + len(STEP_INTENT_BEGIN)
                    # Accept either whitespace/newline or immediate end-of-line after marker.
                    if after_begin == n or raw_line[after_begin] in (" ", "\t", "\r", "\n"):
                        intent_start = line_base + pos
                        state = "IN_INTENT"
                        intent_buf.clear()
                        # Skip marker and trailing spaces/newline on the opening line.
                        rest_pos = after_begin
                        while rest_pos < n and raw_line[rest_pos] in (" ", "\t"):
                            rest_pos += 1
                        if rest_pos < n and raw_line[rest_pos] == "\r":
                            rest_pos += 1
                        if rest_pos < n and raw_line[rest_pos] == "\n":
                            rest_pos += 1
                        pos = rest_pos
                        continue
                state = "IN_COMMENT"
                pos += 2
                continue
            if ch == "D":
                prev_char = raw_line[pos - 1] if pos > 0 else ""
                if not (prev_char.isalnum() or prev_char == "_"):
                    m = _DATA_TOKEN_RE.match(raw_line, pos)
                    if m is not None:
                        data_offset = line_base + pos
                        offset += n
                        return intent_spans, data_offset, "".join(chunks)
            pos += 1

        offset += n

    if state == "IN_INTENT":
        raise IntentValidationError(
            f"Unterminated {STEP_INTENT_BEGIN!r} block in STEP header"
        )
    return intent_spans, data_offset, "".join(chunks)


def embed_intent_in_step_text(
    step_text: str,
    intent: ManufacturingIntent | Mapping[str, Any],
) -> str:
    """Embed *intent* into ISO 10303-21 *step_text* before ``DATA;`` (idempotent)."""
    validated = coerce_intent(intent)
    lines = step_text.splitlines(keepends=True)
    intent_spans, data_offset, scanned = _scan_step_header(lines)
    if data_offset is None:
        raise ValueError(
            "Invalid STEP text: missing top-level 'DATA;' section marker"
        )

    newline = "\r\n" if "\r\n" in scanned else "\n"
    payload_json = _escape_step_comment_json(validated.to_json(indent=2).rstrip("\n"))
    block_text = (
        f"{STEP_INTENT_BEGIN}{newline}"
        + newline.join(payload_json.splitlines())
        + f"{newline}{STEP_INTENT_END}{newline}"
    )

    # Strip any existing intent block(s) in the prefix before DATA;, preserving surrounding text.
    prefix = step_text[:data_offset]
    suffix = step_text[data_offset:]
    if intent_spans:
        pieces: list[str] = []
        cursor = 0
        for start, end, _payload in intent_spans:
            pieces.append(prefix[cursor:start])
            # Consume a single trailing newline right after the removed block.
            next_pos = end
            if prefix.startswith("\r\n", next_pos):
                next_pos += 2
            elif prefix.startswith("\n", next_pos):
                next_pos += 1
            cursor = next_pos
        pieces.append(prefix[cursor:])
        prefix = "".join(pieces)

    if prefix and not prefix.endswith("\n"):
        prefix = prefix + newline
    return prefix + block_text + suffix


def embed_intent_in_step_file(
    step_path: Path | str,
    intent: ManufacturingIntent | Mapping[str, Any],
) -> Path:
    """Embed *intent* into an existing STEP file on disk and return its path."""
    path = Path(step_path)
    with path.open("r", encoding="utf-8", errors="surrogateescape", newline="") as fh:
        original = fh.read()
    updated = embed_intent_in_step_text(original, intent)
    with path.open("w", encoding="utf-8", errors="surrogateescape", newline="") as fh:
        fh.write(updated)
    return path


def extract_intent_from_step_text(step_text: str) -> ManufacturingIntent | None:
    """Extract and validate a fenced ``ManufacturingIntent`` block from STEP text."""
    intent_spans, _data_offset, _scanned = _scan_step_header(
        step_text.splitlines(keepends=True)
    )
    if not intent_spans:
        return None
    if len(intent_spans) > 1:
        raise IntentValidationError(
            f"Found {len(intent_spans)} duplicate {STEP_INTENT_BEGIN!r} blocks in STEP header"
        )
    return ManufacturingIntent.from_json(intent_spans[0][2])


def extract_intent_from_step_file(step_path: Path | str) -> ManufacturingIntent | None:
    """Stream a STEP header until ``DATA;`` and extract any embedded intent."""
    path = Path(step_path)
    with path.open("r", encoding="utf-8", errors="surrogateescape", newline="") as fh:
        intent_spans, _data_offset, _scanned = _scan_step_header(fh)
    if not intent_spans:
        return None
    if len(intent_spans) > 1:
        raise IntentValidationError(
            f"Found {len(intent_spans)} duplicate {STEP_INTENT_BEGIN!r} blocks in {path}"
        )
    payload = intent_spans[0][2]
    try:
        payload.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise IntentValidationError(
            f"Invalid UTF-8 in {STEP_INTENT_BEGIN!r} block of {path}: {exc}"
        ) from exc
    return ManufacturingIntent.from_json(payload)


def extract_intent_from_3mf(
    source: Path | str | bytes,
) -> ManufacturingIntent | None:
    """Extract ``Metadata/manufacturing_intent.json`` from a 3MF file or bytes."""
    if isinstance(source, (bytes, bytearray)):
        zf_ctx = zipfile.ZipFile(io.BytesIO(source), "r")
    else:
        zf_ctx = zipfile.ZipFile(Path(source), "r")
    with zf_ctx as zf:
        if THREEMF_INTENT_PATH not in zf.namelist():
            return None
        raw_bytes = zf.read(THREEMF_INTENT_PATH)
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise IntentValidationError(
            f"Invalid UTF-8 in {THREEMF_INTENT_PATH}: {exc}"
        ) from exc
    return ManufacturingIntent.from_json(text)


def sidecar_path_for(model_path: Path | str) -> Path:
    """Return the canonical sibling sidecar path ``<stem>.intent.json``."""
    p = Path(model_path)
    return p.with_name(f"{p.stem}.intent.json")


def write_intent_sidecar(
    path: Path | str,
    intent: ManufacturingIntent | Mapping[str, Any],
) -> Path:
    """Write validated *intent* JSON to *path* (creating parent directories)."""
    validated = coerce_intent(intent)
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(validated.to_json(indent=2), encoding="utf-8")
    return dest


def read_intent_file(path: Path | str) -> ManufacturingIntent:
    """Read and validate a standalone ``ManufacturingIntent`` JSON file."""
    src = Path(path)
    return ManufacturingIntent.from_json(src.read_text(encoding="utf-8"))


def discover_intent(
    model_path: Path | str,
    *,
    explicit_intent_path: Path | str | None = None,
) -> ManufacturingIntent | None:
    """Discover manufacturing intent for *model_path* using canonical precedence.

    Precedence:
    1. *explicit_intent_path* (raises ``FileNotFoundError`` if absent)
    2. Sibling ``<stem>.intent.json`` sidecar
    3. Embedded ``Metadata/manufacturing_intent.json`` (``.3mf``) or fenced
       header comment (``.step`` / ``.stp``)
    """
    if explicit_intent_path is not None:
        return read_intent_file(explicit_intent_path)

    model = Path(model_path)
    sidecar = sidecar_path_for(model)
    if sidecar.is_file():
        return read_intent_file(sidecar)

    suffix = model.suffix.lower()
    if suffix == ".3mf":
        return extract_intent_from_3mf(model)
    if suffix in (".step", ".stp"):
        return extract_intent_from_step_file(model)
    return None
