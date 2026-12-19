# SPDX-License-Identifier: Apache-2.0

"""Pure-stdlib Design Contract dataclasses and JSON Schema 2020-12 export.

Zero CAD kernel imports (no ``cadquery``, ``build123d``, ``OCP``, ``trimesh``,
or ``manifold3d``) so lightweight hosts, static analyzers, and external workers
can import this module without installing OpenCASCADE.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from vibe_cading.geometry.svg import NAMED_VIEWS

_SHA256_RE = re.compile(r"^[0-9a-f]{64}\Z")
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*\Z")

_PARAM_TYPES = frozenset({"float", "int", "bool", "enum", "str"})
_PARAM_UNITS = frozenset({"mm", "deg", "count", "%", "ratio"})
_ASSET_MODES = frozenset({"platform_blob", "byo_file"})
_ASSET_UNITS = frozenset({"mm", "cm", "m", "in"})
_BACKENDS = frozenset({"cadquery", "build123d", "mesh"})
_VISIBILITIES = frozenset({"open", "hidden"})
_PRINT_RIGHTS = frozenset({"personal", "commercial", "custom"})


class ParamValidationError(ValueError):
    """Structured parameter validation failure carrying the offending field name."""

    def __init__(self, message: str, *, field: str | None = None) -> None:
        super().__init__(message)
        self.field: str | None = field


def _is_real_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_real_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _same_choice_value(candidate: Any, choice: Any) -> bool:
    """Compare *candidate* and *choice* while guarding Python's ``bool == int`` trap."""
    if isinstance(candidate, bool) != isinstance(choice, bool):
        return False
    if _is_real_number(candidate) and _is_real_number(choice):
        if not (math.isfinite(float(candidate)) and math.isfinite(float(choice))):
            return False
        return float(candidate) == float(choice)
    return type(candidate) is type(choice) and candidate == choice


@dataclass(frozen=True, slots=True)
class ParamSpec:
    """UI- and schema-ready specification for one tunable design parameter."""

    name: str
    type: Literal["float", "int", "bool", "enum", "str"]
    default: Any
    label: str
    unit: Literal["mm", "deg", "count", "%", "ratio"] | None = None
    min: float | None = None
    max: float | None = None
    step: float | None = None
    choices: tuple[Any, ...] | None = None
    choice_labels: tuple[tuple[str, str], ...] | None = None
    max_length: int | None = None
    group: str = "General"
    advanced: bool = False
    description: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("ParamSpec.name must be a non-empty string")
        if self.type not in _PARAM_TYPES:
            raise ValueError(
                f"ParamSpec {self.name!r}: invalid type {self.type!r} "
                f"(expected one of {sorted(_PARAM_TYPES)})"
            )
        if not isinstance(self.label, str) or not self.label.strip():
            raise ValueError(f"ParamSpec {self.name!r}: label must be a non-empty string")
        if self.unit is not None and self.unit not in _PARAM_UNITS:
            raise ValueError(
                f"ParamSpec {self.name!r}: invalid unit {self.unit!r} "
                f"(expected one of {sorted(_PARAM_UNITS)} or None)"
            )
        if not isinstance(self.group, str) or not self.group.strip():
            raise ValueError(f"ParamSpec {self.name!r}: group must be a non-empty string")
        if not isinstance(self.advanced, bool):
            raise ValueError(f"ParamSpec {self.name!r}: advanced must be a bool")
        if not isinstance(self.description, str):
            raise ValueError(f"ParamSpec {self.name!r}: description must be a str")

        if self.type in ("float", "int"):
            if self.choices is not None:
                raise ValueError(f"ParamSpec {self.name!r}: choices is only valid for type='enum'")
            if self.choice_labels is not None:
                raise ValueError(
                    f"ParamSpec {self.name!r}: choice_labels is only valid for type='enum'"
                )
            if self.max_length is not None:
                raise ValueError(
                    f"ParamSpec {self.name!r}: max_length is only valid for type='str'"
                )
            for bound_name, bound_val in (
                ("min", self.min),
                ("max", self.max),
                ("step", self.step),
            ):
                if bound_val is not None:
                    if not _is_real_number(bound_val) or not math.isfinite(float(bound_val)):
                        raise ValueError(
                            f"ParamSpec {self.name!r}: {bound_name} must be a finite number"
                        )
            if self.min is not None and self.max is not None and float(self.min) > float(self.max):
                raise ValueError(
                    f"ParamSpec {self.name!r}: min ({self.min}) > max ({self.max})"
                )
            if self.step is not None and float(self.step) <= 0.0:
                raise ValueError(f"ParamSpec {self.name!r}: step must be > 0")
        else:
            for bound_name, bound_val in (
                ("min", self.min),
                ("max", self.max),
                ("step", self.step),
            ):
                if bound_val is not None:
                    raise ValueError(
                        f"ParamSpec {self.name!r}: {bound_name} is not valid for type={self.type!r}"
                    )

        if self.type == "enum":
            if self.max_length is not None:
                raise ValueError(
                    f"ParamSpec {self.name!r}: max_length is only valid for type='str'"
                )
            if not isinstance(self.choices, tuple) or len(self.choices) == 0:
                raise ValueError(
                    f"ParamSpec {self.name!r}: type='enum' requires a non-empty choices tuple"
                )
            dedup: list[Any] = []
            for ch in self.choices:
                if _is_real_number(ch) and not math.isfinite(float(ch)):
                    raise ValueError(
                        f"ParamSpec {self.name!r}: choice value must be finite, got {ch!r}"
                    )
                if any(_same_choice_value(ch, prev) for prev in dedup):
                    raise ValueError(
                        f"ParamSpec {self.name!r}: duplicate choice value {ch!r}"
                    )
                dedup.append(ch)
            if self.choice_labels is not None:
                if not isinstance(self.choice_labels, tuple):
                    raise ValueError(
                        f"ParamSpec {self.name!r}: choice_labels must be a tuple of (key, label) pairs"
                    )
                choice_keys = {str(c) for c in self.choices}
                seen_label_keys: set[str] = set()
                for entry in self.choice_labels:
                    if (
                        not isinstance(entry, tuple)
                        or len(entry) != 2
                        or not isinstance(entry[0], str)
                        or not isinstance(entry[1], str)
                    ):
                        raise ValueError(
                            f"ParamSpec {self.name!r}: choice_labels entries must be (str, str) pairs"
                        )
                    k = entry[0]
                    if k in seen_label_keys:
                        raise ValueError(
                            f"ParamSpec {self.name!r}: duplicate choice_labels key {k!r}"
                        )
                    if k not in choice_keys:
                        raise ValueError(
                            f"ParamSpec {self.name!r}: choice_labels key {k!r} not in choices"
                        )
                    seen_label_keys.add(k)
        elif self.type == "str":
            if self.choices is not None:
                raise ValueError(f"ParamSpec {self.name!r}: choices is only valid for type='enum'")
            if self.choice_labels is not None:
                raise ValueError(
                    f"ParamSpec {self.name!r}: choice_labels is only valid for type='enum'"
                )
            if self.max_length is not None:
                if not _is_real_int(self.max_length) or self.max_length < 1:
                    raise ValueError(
                        f"ParamSpec {self.name!r}: max_length must be a positive int (not bool)"
                    )
        elif self.type == "bool":
            if self.choices is not None:
                raise ValueError(f"ParamSpec {self.name!r}: choices is only valid for type='enum'")
            if self.choice_labels is not None:
                raise ValueError(
                    f"ParamSpec {self.name!r}: choice_labels is only valid for type='enum'"
                )
            if self.max_length is not None:
                raise ValueError(
                    f"ParamSpec {self.name!r}: max_length is only valid for type='str'"
                )

        # Validate default against own rules; normalize int -> float and enum choice identity.
        coerced_default = self.validate_value(self.default)
        if (self.type == "float" and type(self.default) is int) or (
            self.type == "enum" and type(coerced_default) is not type(self.default)
        ):
            object.__setattr__(self, "default", coerced_default)

    def choice_labels_dict(self) -> dict[str, str]:
        """Return ``choice_labels`` as a plain ``dict[str, str]``."""
        return dict(self.choice_labels) if self.choice_labels is not None else {}

    def validate_value(self, value: Any) -> Any:
        """Validate and normalize *value*, raising :class:`ParamValidationError` on mismatch."""
        if self.type == "float":
            if not _is_real_number(value):
                raise ParamValidationError(
                    f"Parameter {self.name!r} expects a float, got {type(value).__name__}",
                    field=self.name,
                )
            val = float(value)
            if not math.isfinite(val):
                raise ParamValidationError(
                    f"Parameter {self.name!r} must be finite, got {value!r}",
                    field=self.name,
                )
            if self.min is not None and val < float(self.min):
                raise ParamValidationError(
                    f"Parameter {self.name!r} ({val}) is below min ({self.min})",
                    field=self.name,
                )
            if self.max is not None and val > float(self.max):
                raise ParamValidationError(
                    f"Parameter {self.name!r} ({val}) exceeds max ({self.max})",
                    field=self.name,
                )
            return val

        if self.type == "int":
            if not _is_real_int(value):
                raise ParamValidationError(
                    f"Parameter {self.name!r} expects an int, got {type(value).__name__}",
                    field=self.name,
                )
            if self.min is not None and value < self.min:
                raise ParamValidationError(
                    f"Parameter {self.name!r} ({value}) is below min ({self.min})",
                    field=self.name,
                )
            if self.max is not None and value > self.max:
                raise ParamValidationError(
                    f"Parameter {self.name!r} ({value}) exceeds max ({self.max})",
                    field=self.name,
                )
            return value

        if self.type == "bool":
            if not isinstance(value, bool):
                raise ParamValidationError(
                    f"Parameter {self.name!r} expects a bool, got {type(value).__name__}",
                    field=self.name,
                )
            return value

        if self.type == "str":
            if not isinstance(value, str):
                raise ParamValidationError(
                    f"Parameter {self.name!r} expects a str, got {type(value).__name__}",
                    field=self.name,
                )
            if self.max_length is not None and len(value) > self.max_length:
                raise ParamValidationError(
                    f"Parameter {self.name!r} length {len(value)} exceeds max_length {self.max_length}",
                    field=self.name,
                )
            return value

        # type == "enum"
        assert self.choices is not None
        for ch in self.choices:
            if _same_choice_value(value, ch):
                return ch
        raise ParamValidationError(
            f"Parameter {self.name!r} value {value!r} not in choices {list(self.choices)!r}",
            field=self.name,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "type": self.type,
            "default": self.default,
            "label": self.label,
            "unit": self.unit,
            "min": self.min,
            "max": self.max,
            "step": self.step,
            "choices": list(self.choices) if self.choices is not None else None,
            "choice_labels": self.choice_labels_dict() if self.choice_labels is not None else None,
            "max_length": self.max_length,
            "group": self.group,
            "advanced": self.advanced,
            "description": self.description,
        }

    def to_json_schema_property(self) -> dict[str, Any]:
        prop: dict[str, Any] = {
            "title": self.label,
            "default": self.default,
        }
        if self.description:
            prop["description"] = self.description

        if self.type == "float":
            prop["type"] = "number"
            if self.min is not None:
                prop["minimum"] = self.min
            if self.max is not None:
                prop["maximum"] = self.max
            if self.step is not None:
                prop["x-step"] = self.step
        elif self.type == "int":
            prop["type"] = "integer"
            if self.min is not None:
                prop["minimum"] = self.min
            if self.max is not None:
                prop["maximum"] = self.max
            if self.step is not None:
                prop["x-step"] = self.step
        elif self.type == "bool":
            prop["type"] = "boolean"
        elif self.type == "str":
            prop["type"] = "string"
            if self.max_length is not None:
                prop["maxLength"] = self.max_length
        elif self.type == "enum":
            assert self.choices is not None
            prop["enum"] = list(self.choices)
            if self.choice_labels is not None:
                prop["x-choice-labels"] = self.choice_labels_dict()

        if self.unit is not None:
            prop["x-unit"] = self.unit
        prop["x-group"] = self.group
        prop["x-advanced"] = self.advanced
        return prop


@dataclass(frozen=True, slots=True)
class AssetRef:
    """Declarative reference to an external upstream geometry asset (offline-verified)."""

    id: str
    filename: str
    sha256: str
    spdx_license: str
    redistribution_mode: Literal["platform_blob", "byo_file"]
    origin_url: str | None = None
    attribution: str = ""
    allows_derivatives: bool | None = None
    units: Literal["mm", "cm", "m", "in"] = "mm"
    size_bytes: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("AssetRef.id must be a non-empty string")
        if not isinstance(self.filename, str) or not self.filename.strip():
            raise ValueError(f"AssetRef {self.id!r}: filename must be a non-empty string")
        if not isinstance(self.sha256, str) or not _SHA256_RE.match(self.sha256):
            raise ValueError(
                f"AssetRef {self.id!r}: sha256 must be 64 lowercase hex characters"
            )
        if not isinstance(self.spdx_license, str) or not self.spdx_license.strip():
            raise ValueError(f"AssetRef {self.id!r}: spdx_license must be a non-empty string")
        if self.redistribution_mode not in _ASSET_MODES:
            raise ValueError(
                f"AssetRef {self.id!r}: redistribution_mode must be one of {sorted(_ASSET_MODES)}"
            )
        if self.origin_url is not None and not isinstance(self.origin_url, str):
            raise ValueError(f"AssetRef {self.id!r}: origin_url must be str or None")
        if not isinstance(self.attribution, str):
            raise ValueError(f"AssetRef {self.id!r}: attribution must be str")
        if self.allows_derivatives is not None and not isinstance(self.allows_derivatives, bool):
            raise ValueError(f"AssetRef {self.id!r}: allows_derivatives must be bool or None")
        if self.units not in _ASSET_UNITS:
            raise ValueError(
                f"AssetRef {self.id!r}: units must be one of {sorted(_ASSET_UNITS)}"
            )
        if self.size_bytes is not None:
            if not _is_real_int(self.size_bytes) or self.size_bytes < 0:
                raise ValueError(
                    f"AssetRef {self.id!r}: size_bytes must be a non-negative int (not bool)"
                )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "filename": self.filename,
            "sha256": self.sha256,
            "spdx_license": self.spdx_license,
            "redistribution_mode": self.redistribution_mode,
            "origin_url": self.origin_url,
            "attribution": self.attribution,
            "allows_derivatives": self.allows_derivatives,
            "units": self.units,
            "size_bytes": self.size_bytes,
        }


@dataclass(frozen=True, slots=True)
class CalloutAnchor:
    """3D parameter callout anchor in the CAD Z-up millimeter coordinate frame."""

    param_name: str
    point: tuple[float, float, float]
    normal: tuple[float, float, float]
    label: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.param_name, str) or not self.param_name.strip():
            raise ValueError("CalloutAnchor.param_name must be a non-empty string")
        for attr in ("point", "normal"):
            vec = getattr(self, attr)
            if (
                not isinstance(vec, tuple)
                or len(vec) != 3
                or not all(_is_real_number(x) and math.isfinite(float(x)) for x in vec)
            ):
                raise ValueError(
                    f"CalloutAnchor {self.param_name!r}: {attr} must be a 3-tuple of finite numbers"
                )
        nx, ny, nz = (float(self.normal[0]), float(self.normal[1]), float(self.normal[2]))
        if math.hypot(nx, ny, nz) <= 0.0:
            raise ValueError(f"CalloutAnchor {self.param_name!r}: normal must be non-zero")
        if not isinstance(self.label, str):
            raise ValueError(f"CalloutAnchor {self.param_name!r}: label must be a str")

    def to_dict(self) -> dict[str, Any]:
        return {
            "param_name": self.param_name,
            "point": [float(x) for x in self.point],
            "normal": [float(x) for x in self.normal],
            "label": self.label,
        }


@dataclass(frozen=True, slots=True)
class PresetSpec:
    """Named preset configuration pairing parameter values with an optional profile hint."""

    id: str
    label: str
    values: tuple[tuple[str, Any], ...]
    description: str = ""
    recommended_profile: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("PresetSpec.id must be a non-empty string")
        if not isinstance(self.label, str) or not self.label.strip():
            raise ValueError(f"PresetSpec {self.id!r}: label must be a non-empty string")
        if not isinstance(self.values, tuple):
            raise ValueError(f"PresetSpec {self.id!r}: values must be a tuple of (key, value) pairs")
        seen: set[str] = set()
        for pair in self.values:
            if not isinstance(pair, tuple) or len(pair) != 2 or not isinstance(pair[0], str):
                raise ValueError(
                    f"PresetSpec {self.id!r}: values entries must be (str, Any) pairs"
                )
            if pair[0] in seen:
                raise ValueError(
                    f"PresetSpec {self.id!r}: duplicate parameter key {pair[0]!r}"
                )
            seen.add(pair[0])
        if not isinstance(self.description, str):
            raise ValueError(f"PresetSpec {self.id!r}: description must be str")
        if self.recommended_profile is not None and (
            not isinstance(self.recommended_profile, str) or not self.recommended_profile.strip()
        ):
            raise ValueError(
                f"PresetSpec {self.id!r}: recommended_profile must be a non-empty str or None"
            )

    def values_dict(self) -> dict[str, Any]:
        """Return ``values`` as a plain ``dict[str, Any]``."""
        return dict(self.values)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "values": self.values_dict(),
            "description": self.description,
            "recommended_profile": self.recommended_profile,
        }


@dataclass(frozen=True, slots=True)
class DesignMeta:
    """Identity, backend, coordinate frame, and 3-artifact licensing metadata for a Design."""

    slug: str
    name: str
    version: str
    summary: str
    backend: Literal["cadquery", "build123d", "mesh"]
    source_license: str
    instance_license: str
    print_rights: Literal["personal", "commercial", "custom"]
    visibility: Literal["open", "hidden"] = "open"
    uses_profile: bool | None = None
    coordinate_frame: Literal["cad_z_up_mm"] = "cad_z_up_mm"
    assets: tuple[AssetRef, ...] = ()
    default_view: str = "iso_ne"
    callout_anchors: tuple[CalloutAnchor, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.slug, str) or not _SLUG_RE.match(self.slug):
            raise ValueError(
                f"DesignMeta.slug must match ^[a-z0-9][a-z0-9_-]*$, got {self.slug!r}"
            )
        for attr in ("name", "version", "summary", "source_license", "instance_license"):
            val = getattr(self, attr)
            if not isinstance(val, str) or not val.strip():
                raise ValueError(f"DesignMeta.{attr} must be a non-empty string")
        if self.backend not in _BACKENDS:
            raise ValueError(f"DesignMeta.backend must be one of {sorted(_BACKENDS)}")
        if self.visibility not in _VISIBILITIES:
            raise ValueError(f"DesignMeta.visibility must be one of {sorted(_VISIBILITIES)}")
        if self.print_rights not in _PRINT_RIGHTS:
            raise ValueError(f"DesignMeta.print_rights must be one of {sorted(_PRINT_RIGHTS)}")
        if self.uses_profile is not None and not isinstance(self.uses_profile, bool):
            raise ValueError("DesignMeta.uses_profile must be bool or None")
        if self.coordinate_frame != "cad_z_up_mm":
            raise ValueError("DesignMeta.coordinate_frame must be 'cad_z_up_mm'")
        if self.default_view not in NAMED_VIEWS:
            raise ValueError(
                f"DesignMeta.default_view {self.default_view!r} not in NAMED_VIEWS "
                f"({sorted(NAMED_VIEWS)})"
            )
        if not isinstance(self.assets, tuple) or not all(
            isinstance(a, AssetRef) for a in self.assets
        ):
            raise ValueError("DesignMeta.assets must be a tuple of AssetRef")
        seen_asset_ids: set[str] = set()
        for a in self.assets:
            if a.id in seen_asset_ids:
                raise ValueError(f"DesignMeta.assets contains duplicate asset id {a.id!r}")
            seen_asset_ids.add(a.id)
        if not isinstance(self.callout_anchors, tuple) or not all(
            isinstance(c, CalloutAnchor) for c in self.callout_anchors
        ):
            raise ValueError("DesignMeta.callout_anchors must be a tuple of CalloutAnchor")

    def to_dict(self) -> dict[str, Any]:
        return {
            "slug": self.slug,
            "name": self.name,
            "version": self.version,
            "summary": self.summary,
            "backend": self.backend,
            "visibility": self.visibility,
            "source_license": self.source_license,
            "instance_license": self.instance_license,
            "print_rights": self.print_rights,
            "uses_profile": self.uses_profile,
            "coordinate_frame": self.coordinate_frame,
            "default_view": self.default_view,
            "assets": [a.to_dict() for a in self.assets],
            "callout_anchors": [c.to_dict() for c in self.callout_anchors],
        }


@dataclass(frozen=True, slots=True)
class DesignSpec:
    """Complete declarative contract for a parametric Design."""

    meta: DesignMeta
    params: tuple[ParamSpec, ...]
    presets: tuple[PresetSpec, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.meta, DesignMeta):
            raise ValueError("DesignSpec.meta must be a DesignMeta")
        if not isinstance(self.params, tuple) or not all(
            isinstance(p, ParamSpec) for p in self.params
        ):
            raise ValueError("DesignSpec.params must be a tuple of ParamSpec")
        if not isinstance(self.presets, tuple) or not all(
            isinstance(pr, PresetSpec) for pr in self.presets
        ):
            raise ValueError("DesignSpec.presets must be a tuple of PresetSpec")

        param_map: dict[str, ParamSpec] = {}
        for p in self.params:
            if p.name in param_map:
                raise ValueError(f"DesignSpec.params contains duplicate name {p.name!r}")
            param_map[p.name] = p

        for anchor in self.meta.callout_anchors:
            if anchor.param_name not in param_map:
                raise ValueError(
                    f"CalloutAnchor references unknown param_name {anchor.param_name!r}"
                )

        seen_preset_ids: set[str] = set()
        for preset in self.presets:
            if preset.id in seen_preset_ids:
                raise ValueError(f"DesignSpec.presets contains duplicate id {preset.id!r}")
            seen_preset_ids.add(preset.id)
            for k, v in preset.values:
                if k not in param_map:
                    raise ValueError(
                        f"PresetSpec {preset.id!r} references unknown parameter {k!r}"
                    )
                param_map[k].validate_value(v)

    def validate_params(self, raw: Mapping[str, Any]) -> dict[str, Any]:
        """Validate *raw* and return post-default, post-coercion canonical param values."""
        if not isinstance(raw, Mapping):
            raise ParamValidationError(
                f"params must be a mapping, got {type(raw).__name__}",
                field=None,
            )
        param_names = {p.name for p in self.params}
        for key in raw:
            if key not in param_names:
                raise ParamValidationError(
                    f"Unknown parameter: {key!r}",
                    field=str(key),
                )
        canonical: dict[str, Any] = {}
        for p in self.params:
            val = raw[p.name] if p.name in raw else p.default
            canonical[p.name] = p.validate_value(val)
        return canonical

    def to_json_schema(self) -> dict[str, Any]:
        """Emit a JSON Schema draft 2020-12 document for UI sliders and validation."""
        return {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": self.meta.name,
            "description": self.meta.summary,
            "type": "object",
            "additionalProperties": False,
            "properties": {p.name: p.to_json_schema_property() for p in self.params},
            "required": [],
            "x-param-order": [p.name for p in self.params],
            "x-vibe-design": self.meta.to_dict(),
            "x-presets": [pr.to_dict() for pr in self.presets],
        }

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a deterministic plain dict matching ``engine_api.json`` v1.3."""
        return {
            "meta": self.meta.to_dict(),
            "params": [p.to_dict() for p in self.params],
            "presets": [pr.to_dict() for pr in self.presets],
        }
