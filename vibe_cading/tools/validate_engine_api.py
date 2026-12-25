#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Validate ``engine_api.json`` against the schema invariants in §5 of
``.agents/plans/engine-api-json.md``.

Pure stdlib — no ``jsonschema`` dependency. Imports the pinned
``SCHEMA_VERSION`` constant from the extractor so version bumps are
mechanically forced to land in lockstep with the generator.

Returns 0 on success, 1 on any structural failure. ``result_accessor = null``
with non-empty ``capabilities`` (or missing ``capabilities``) triggers a stderr
warning listing the offending FQNs; recognized pure data carriers
(``capabilities == []`` and ``result_accessor is None``) do not warn.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Same sys.path shim as ``gen_engine_api.py`` so direct invocation works.
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from vibe_cading.tools.engine_api.extractor import (  # noqa: E402
    SCHEMA_VERSION,
)  # noqa: E402

_VALID_KINDS = {"init", "classmethod", "factory"}
# Allowed values for a param's ``units`` field. ``None`` means "no unit
# inferred"; any string must be one of the canonical short codes below.
# Constrained defensively to catch typos in the extractor's inference
# table (e.g. a stray ``"mmm"`` would otherwise pass schema validation).
_VALID_UNIT_STRINGS = {"mm", "deg"}
_VALID_DESIGN_UNIT_STRINGS = {"mm", "deg", "count", "%", "ratio"}
_VALID_DESIGN_PARAM_TYPES = {"float", "int", "bool", "enum", "str"}
_VALID_DESIGN_BACKENDS = {"cadquery", "build123d", "mesh"}
_VALID_DESIGN_VISIBILITIES = {"open", "hidden"}
_VALID_DESIGN_PRINT_RIGHTS = {"personal", "commercial", "custom"}
_VALID_ASSET_MODES = {"platform_blob", "byo_file"}
_VALID_ASSET_UNITS = {"mm", "cm", "m", "in"}
_CAPABILITY_ORDER = ("solid", "cutter", "male", "assembly")
_VALID_CAPABILITIES = set(_CAPABILITY_ORDER)


def _fail(errors: list[str], msg: str) -> None:
    errors.append(msg)


def _validate_param(
    param: object, *, ctor_label: str, errors: list[str]
) -> None:
    if not isinstance(param, dict):
        _fail(errors, f"{ctor_label}: param entry is not a dict")
        return
    for key, expected_type in (("name", str), ("type", str), ("required", bool)):
        if key not in param:
            _fail(errors, f"{ctor_label}: param missing required key '{key}'")
            continue
        if not isinstance(param[key], expected_type):
            _fail(
                errors,
                f"{ctor_label}: param '{key}' has wrong type "
                f"(expected {expected_type.__name__})",
            )
    name = param.get("name", "<unknown>")
    if "units" not in param:
        _fail(errors, f"{ctor_label}.{name}: missing 'units' key")
    else:
        units = param["units"]
        if units is not None and not isinstance(units, str):
            _fail(errors, f"{ctor_label}.{name}: 'units' must be string or null")
        elif isinstance(units, str) and units not in _VALID_UNIT_STRINGS:
            _fail(
                errors,
                f"{ctor_label}.{name}: 'units' must be one of "
                f"{sorted(_VALID_UNIT_STRINGS)} or null (got {units!r})",
            )

    required = param.get("required")
    has_default_key = "default" in param
    if required is True and has_default_key:
        _fail(
            errors,
            f"{ctor_label}.{name}: 'default' must be absent when required is true",
        )
    if required is False and not has_default_key:
        _fail(
            errors,
            f"{ctor_label}.{name}: 'default' must be present when required is false",
        )

    _validate_allowed_values(param, ctor_label=ctor_label, name=name, errors=errors)


def _strip_one_quote_layer(default: str) -> str:
    """Strip one layer of source-literal quoting from an ``ast.unparse`` default.

    ``ast.unparse`` of a string default produces a quoted source literal —
    e.g. ``"slip"`` round-trips as the 6-char string ``"'slip'"``.  The
    ``allowed_values`` members are bare strings (``"slip"``), so the
    membership check must strip exactly one matching pair of surrounding
    quotes (``'…'`` or ``"…"``) before comparing.  A default that is not a
    quoted string literal (e.g. ``None``, a number) is returned unchanged.
    """
    if len(default) >= 2 and default[0] == default[-1] and default[0] in ("'", '"'):
        return default[1:-1]
    return default


def _validate_allowed_values(
    param: dict, *, ctor_label: str, name: str, errors: list[str]
) -> None:
    """Schema 1.1 assertions for ``allowed_values`` / ``value_doc`` (R7/R8).

    R7a — ``allowed_values`` (when non-null) is a non-empty list.
    R7b — every ``allowed_values`` entry is a string (the 1.1 in-scope set).
    R8a — when both ``default`` and ``allowed_values`` are present, the
          quote-stripped default is a member of ``allowed_values``
          (a ``None``/null default is exempt).
    R8b — ``value_doc`` keys are a subset of ``allowed_values``.
    R8c — ``value_doc`` MUST be null when ``allowed_values`` is null.
    """
    label = f"{ctor_label}.{name}"
    allowed = param.get("allowed_values", "<missing>")
    value_doc = param.get("value_doc", "<missing>")

    if allowed == "<missing>":
        _fail(errors, f"{label}: missing 'allowed_values' key (schema 1.1)")
        allowed = None
    if value_doc == "<missing>":
        _fail(errors, f"{label}: missing 'value_doc' key (schema 1.1)")
        value_doc = None

    if allowed is not None:
        # R7a — non-empty list.
        if not isinstance(allowed, list):
            _fail(errors, f"{label}: 'allowed_values' must be a list or null")
            return
        if not allowed:
            _fail(
                errors,
                f"{label}: 'allowed_values' must be non-empty when present "
                "(use null for free-form params)",
            )
            return
        # R7b — every entry is a string.
        if not all(isinstance(v, str) for v in allowed):
            _fail(
                errors,
                f"{label}: every 'allowed_values' entry must be a string "
                "(1.1 in-scope set)",
            )
        # R8a — quote-stripped default ∈ allowed_values (None/null exempt).
        default = param.get("default")
        if isinstance(default, str):
            stripped = _strip_one_quote_layer(default)
            if stripped != "None" and stripped not in allowed:
                _fail(
                    errors,
                    f"{label}: default {default!r} (stripped {stripped!r}) "
                    f"not in allowed_values {allowed}",
                )
        # R8b — value_doc keys ⊆ allowed_values.
        if isinstance(value_doc, dict):
            stray = [k for k in value_doc if k not in allowed]
            if stray:
                _fail(
                    errors,
                    f"{label}: value_doc keys {sorted(stray)} not in "
                    f"allowed_values {allowed}",
                )
        elif value_doc is not None:
            _fail(errors, f"{label}: 'value_doc' must be a dict or null")
    else:
        # R8c — value_doc must be null when allowed_values is null.
        if value_doc is not None:
            _fail(
                errors,
                f"{label}: 'value_doc' must be null when 'allowed_values' "
                "is null",
            )


def _validate_constructor(
    ctor: object, *, class_fqn: str, errors: list[str]
) -> None:
    if not isinstance(ctor, dict):
        _fail(errors, f"{class_fqn}: constructor entry is not a dict")
        return
    kind = ctor.get("kind")
    if not isinstance(kind, str) or kind not in _VALID_KINDS:
        _fail(
            errors,
            f"{class_fqn}: constructor 'kind' must be one of {sorted(_VALID_KINDS)} "
            f"(got {kind!r})",
        )
    name = ctor.get("name")
    if not isinstance(name, str) or not name:
        _fail(errors, f"{class_fqn}: constructor 'name' must be non-empty string")
    params = ctor.get("params")
    if not isinstance(params, list):
        _fail(errors, f"{class_fqn}.{name}: 'params' must be a list")
        return
    for param in params:
        _validate_param(param, ctor_label=f"{class_fqn}.{name}", errors=errors)


def _is_valid_sha256_hex(val: object) -> bool:
    return (
        isinstance(val, str)
        and len(val) == 64
        and all(ch in "0123456789abcdef" for ch in val)
    )


def _validate_design(
    design: object, *, class_fqn: str, errors: list[str]
) -> None:
    """Validate a non-null Schema 1.3 ``design`` payload matching ``DesignSpec.to_dict()``."""
    if not isinstance(design, dict):
        _fail(errors, f"class {class_fqn}: 'design' must be a dict or null")
        return

    expected_top = {"meta", "params", "presets"}
    if set(design.keys()) != expected_top:
        _fail(
            errors,
            f"class {class_fqn}: 'design' keys must be {sorted(expected_top)} "
            f"(got {sorted(design.keys())})",
        )
        return

    meta = design["meta"]
    if not isinstance(meta, dict):
        _fail(errors, f"class {class_fqn}: 'design.meta' must be a dict")
    else:
        for req_str in (
            "slug",
            "name",
            "version",
            "summary",
            "source_license",
            "instance_license",
            "default_view",
        ):
            val = meta.get(req_str)
            if not isinstance(val, str) or not val.strip():
                _fail(
                    errors,
                    f"class {class_fqn}: 'design.meta.{req_str}' must be a non-empty string",
                )
        if meta.get("backend") not in _VALID_DESIGN_BACKENDS:
            _fail(
                errors,
                f"class {class_fqn}: 'design.meta.backend' must be one of "
                f"{sorted(_VALID_DESIGN_BACKENDS)} (got {meta.get('backend')!r})",
            )
        if meta.get("visibility") not in _VALID_DESIGN_VISIBILITIES:
            _fail(
                errors,
                f"class {class_fqn}: 'design.meta.visibility' must be one of "
                f"{sorted(_VALID_DESIGN_VISIBILITIES)} (got {meta.get('visibility')!r})",
            )
        if meta.get("print_rights") not in _VALID_DESIGN_PRINT_RIGHTS:
            _fail(
                errors,
                f"class {class_fqn}: 'design.meta.print_rights' must be one of "
                f"{sorted(_VALID_DESIGN_PRINT_RIGHTS)} (got {meta.get('print_rights')!r})",
            )
        uses_profile = meta.get("uses_profile")
        if uses_profile is not None and not isinstance(uses_profile, bool):
            _fail(
                errors,
                f"class {class_fqn}: 'design.meta.uses_profile' must be bool or null",
            )
        if meta.get("coordinate_frame") != "cad_z_up_mm":
            _fail(
                errors,
                f"class {class_fqn}: 'design.meta.coordinate_frame' must be 'cad_z_up_mm'",
            )
        assets = meta.get("assets")
        if not isinstance(assets, list):
            _fail(errors, f"class {class_fqn}: 'design.meta.assets' must be a list")
        else:
            for idx, asset in enumerate(assets):
                if not isinstance(asset, dict):
                    _fail(errors, f"class {class_fqn}: design.meta.assets[{idx}] must be a dict")
                    continue
                for req_a in ("id", "filename", "spdx_license"):
                    aval = asset.get(req_a)
                    if not isinstance(aval, str) or not aval.strip():
                        _fail(
                            errors,
                            f"class {class_fqn}: design.meta.assets[{idx}].{req_a} "
                            "must be a non-empty string",
                        )
                if not _is_valid_sha256_hex(asset.get("sha256")):
                    _fail(
                        errors,
                        f"class {class_fqn}: design.meta.assets[{idx}].sha256 "
                        "must be 64 lowercase hex chars",
                    )
                if asset.get("redistribution_mode") not in _VALID_ASSET_MODES:
                    _fail(
                        errors,
                        f"class {class_fqn}: design.meta.assets[{idx}].redistribution_mode "
                        f"must be one of {sorted(_VALID_ASSET_MODES)}",
                    )
                if asset.get("units") not in _VALID_ASSET_UNITS:
                    _fail(
                        errors,
                        f"class {class_fqn}: design.meta.assets[{idx}].units "
                        f"must be one of {sorted(_VALID_ASSET_UNITS)}",
                    )
                sb = asset.get("size_bytes")
                if sb is not None and (isinstance(sb, bool) or not isinstance(sb, int) or sb < 0):
                    _fail(
                        errors,
                        f"class {class_fqn}: design.meta.assets[{idx}].size_bytes "
                        "must be non-negative int or null",
                    )

        anchors = meta.get("callout_anchors")
        if not isinstance(anchors, list):
            _fail(errors, f"class {class_fqn}: 'design.meta.callout_anchors' must be a list")
        else:
            for idx, anchor in enumerate(anchors):
                if not isinstance(anchor, dict):
                    _fail(
                        errors,
                        f"class {class_fqn}: design.meta.callout_anchors[{idx}] must be a dict",
                    )
                    continue
                if not isinstance(anchor.get("param_name"), str) or not anchor["param_name"].strip():
                    _fail(
                        errors,
                        f"class {class_fqn}: design.meta.callout_anchors[{idx}].param_name "
                        "must be a non-empty string",
                    )
                for vec_key in ("point", "normal"):
                    vec = anchor.get(vec_key)
                    if (
                        not isinstance(vec, list)
                        or len(vec) != 3
                        or any(isinstance(x, bool) or not isinstance(x, (int, float)) for x in vec)
                    ):
                        _fail(
                            errors,
                            f"class {class_fqn}: design.meta.callout_anchors[{idx}].{vec_key} "
                            "must be a 3-number list",
                        )

    params = design["params"]
    if not isinstance(params, list):
        _fail(errors, f"class {class_fqn}: 'design.params' must be a list")
    else:
        for idx, p in enumerate(params):
            if not isinstance(p, dict):
                _fail(errors, f"class {class_fqn}: design.params[{idx}] must be a dict")
                continue
            for req_p in ("name", "label"):
                pval = p.get(req_p)
                if not isinstance(pval, str) or not pval.strip():
                    _fail(
                        errors,
                        f"class {class_fqn}: design.params[{idx}].{req_p} "
                        "must be a non-empty string",
                    )
            if p.get("type") not in _VALID_DESIGN_PARAM_TYPES:
                _fail(
                    errors,
                    f"class {class_fqn}: design.params[{idx}].type must be one of "
                    f"{sorted(_VALID_DESIGN_PARAM_TYPES)} (got {p.get('type')!r})",
                )
            unit = p.get("unit")
            if unit is not None and unit not in _VALID_DESIGN_UNIT_STRINGS:
                _fail(
                    errors,
                    f"class {class_fqn}: design.params[{idx}].unit must be one of "
                    f"{sorted(_VALID_DESIGN_UNIT_STRINGS)} or null (got {unit!r})",
                )

    presets = design["presets"]
    if not isinstance(presets, list):
        _fail(errors, f"class {class_fqn}: 'design.presets' must be a list")
    else:
        for idx, pr in enumerate(presets):
            if not isinstance(pr, dict):
                _fail(errors, f"class {class_fqn}: design.presets[{idx}] must be a dict")
                continue
            for req_pr in ("id", "label"):
                pr_val = pr.get(req_pr)
                if not isinstance(pr_val, str) or not pr_val.strip():
                    _fail(
                        errors,
                        f"class {class_fqn}: design.presets[{idx}].{req_pr} "
                        "must be a non-empty string",
                    )
            if not isinstance(pr.get("values"), dict):
                _fail(
                    errors,
                    f"class {class_fqn}: design.presets[{idx}].values must be a dict",
                )


def _validate_class(
    record: object,
    *,
    errors: list[str],
    known_fqns: set[str] | None = None,
) -> str | None:
    """Validate a single class record. Returns its FQN when present."""
    if not isinstance(record, dict):
        _fail(errors, "class entry is not a dict")
        return None
    module = record.get("module")
    name = record.get("name")
    fqn = record.get("fqn")
    for key, value in (("module", module), ("name", name), ("fqn", fqn)):
        if not isinstance(value, str) or not value:
            _fail(errors, f"class {fqn!r}: '{key}' must be non-empty string")
    if isinstance(module, str) and isinstance(name, str) and isinstance(fqn, str):
        if fqn != f"{module}.{name}":
            _fail(
                errors,
                f"class {fqn}: fqn must equal '{module}.{name}'",
            )
    if isinstance(fqn, str) and (
        fqn.startswith("vibe_cading.geometry.")
        or fqn.startswith("vibe_cading.mcp.")
        or fqn.startswith("vibe_cading.design.")
    ):
        _fail(
            errors,
            f"class {fqn}: excluded boundary/runtime module leaked into engine_api.json",
        )
    constructors = record.get("constructors")
    if not isinstance(constructors, list) or not constructors:
        _fail(errors, f"class {fqn}: 'constructors' must be a non-empty list")
    else:
        for ctor in constructors:
            _validate_constructor(
                ctor, class_fqn=fqn if isinstance(fqn, str) else "<unknown>",
                errors=errors,
            )
    accessor = record.get("result_accessor", "<missing>")
    if accessor == "<missing>":
        _fail(errors, f"class {fqn}: missing 'result_accessor' key")
    elif accessor is None:
        # Warning — handled by the caller (needs the FQN list to print
        # one consolidated message). No failure.
        pass
    elif not isinstance(accessor, str) or not accessor.startswith("."):
        _fail(
            errors,
            f"class {fqn}: 'result_accessor' must be null or a string "
            f"starting with '.' (got {accessor!r})",
        )

    capabilities = record.get("capabilities", "<missing>")
    valid_caps: list[str] | None = None
    if capabilities == "<missing>":
        _fail(errors, f"class {fqn}: missing 'capabilities' key (schema 1.2)")
    elif not isinstance(capabilities, list):
        _fail(errors, f"class {fqn}: 'capabilities' must be a list")
    else:
        invalid = [
            c for c in capabilities
            if not isinstance(c, str) or c not in _VALID_CAPABILITIES
        ]
        if invalid:
            _fail(
                errors,
                f"class {fqn}: invalid capabilities {invalid!r} "
                f"(allowed: {list(_CAPABILITY_ORDER)})",
            )
        elif len(capabilities) != len(set(capabilities)):
            _fail(errors, f"class {fqn}: duplicate entries in 'capabilities': {capabilities!r}")
        else:
            valid_caps = capabilities
            canonical = [c for c in _CAPABILITY_ORDER if c in capabilities]
            if capabilities != canonical:
                _fail(
                    errors,
                    f"class {fqn}: 'capabilities' must be in canonical order "
                    f"{canonical!r} (got {capabilities!r})",
                )
            expected_accessor = (
                ".solid"
                if "solid" in capabilities
                else ".to_cutter()"
                if "cutter" in capabilities
                else ".male()"
                if "male" in capabilities
                else ".assembly_pieces()"
                if "assembly" in capabilities
                else None
            )
            if accessor != "<missing>" and accessor != expected_accessor:
                _fail(
                    errors,
                    f"class {fqn}: 'result_accessor' {accessor!r} does not match "
                    f"capabilities {capabilities!r} (expected {expected_accessor!r})",
                )

    design = record.get("design", "<missing>")
    if design == "<missing>":
        _fail(errors, f"class {fqn}: missing 'design' key (schema 1.3)")
    elif design is not None:
        _validate_design(
            design,
            class_fqn=fqn if isinstance(fqn, str) else "<unknown>",
            errors=errors,
        )

    # Schema 1.4: assembly_members, related_classes, mating_plane.
    fqn_str = fqn if isinstance(fqn, str) else "<unknown>"
    members_ok: list[str] | None = None
    assembly_members = record.get("assembly_members", "<missing>")
    if assembly_members == "<missing>":
        _fail(errors, f"class {fqn_str}: missing 'assembly_members' key (schema 1.4)")
    elif not isinstance(assembly_members, list):
        _fail(errors, f"class {fqn_str}: 'assembly_members' must be a list")
    else:
        bad_entries = [m for m in assembly_members if not isinstance(m, str) or not m.strip()]
        if bad_entries:
            _fail(
                errors,
                f"class {fqn_str}: every 'assembly_members' entry must be a non-empty string "
                f"(got {bad_entries!r})",
            )
        else:
            members_ok = assembly_members
            if len(assembly_members) != len(set(assembly_members)):
                _fail(
                    errors,
                    f"class {fqn_str}: duplicate entries in 'assembly_members': {assembly_members!r}",
                )
            if isinstance(fqn, str) and fqn in assembly_members:
                _fail(
                    errors,
                    f"class {fqn_str}: 'assembly_members' must not contain self-reference",
                )
            if valid_caps is not None and "assembly" not in valid_caps and assembly_members:
                _fail(
                    errors,
                    f"class {fqn_str}: 'assembly_members' must be empty when 'assembly' "
                    f"is not in capabilities (got {assembly_members!r})",
                )
            if known_fqns is not None:
                unknown = [m for m in assembly_members if m not in known_fqns]
                if unknown:
                    _fail(
                        errors,
                        f"class {fqn_str}: unknown FQN(s) in 'assembly_members': {unknown!r}",
                    )

    related_classes = record.get("related_classes", "<missing>")
    if related_classes == "<missing>":
        _fail(errors, f"class {fqn_str}: missing 'related_classes' key (schema 1.4)")
    elif not isinstance(related_classes, list):
        _fail(errors, f"class {fqn_str}: 'related_classes' must be a list")
    else:
        bad_entries = [r for r in related_classes if not isinstance(r, str) or not r.strip()]
        if bad_entries:
            _fail(
                errors,
                f"class {fqn_str}: every 'related_classes' entry must be a non-empty string "
                f"(got {bad_entries!r})",
            )
        else:
            if len(related_classes) != len(set(related_classes)):
                _fail(
                    errors,
                    f"class {fqn_str}: duplicate entries in 'related_classes': {related_classes!r}",
                )
            if related_classes != sorted(related_classes):
                _fail(
                    errors,
                    f"class {fqn_str}: 'related_classes' must be sorted ascending "
                    f"(got {related_classes!r})",
                )
            if isinstance(fqn, str) and fqn in related_classes:
                _fail(
                    errors,
                    f"class {fqn_str}: 'related_classes' must not contain self-reference",
                )
            if known_fqns is not None:
                unknown = [r for r in related_classes if r not in known_fqns]
                if unknown:
                    _fail(
                        errors,
                        f"class {fqn_str}: unknown FQN(s) in 'related_classes': {unknown!r}",
                    )
            if members_ok is not None:
                overlap = sorted(set(related_classes) & set(members_ok))
                if overlap:
                    _fail(
                        errors,
                        f"class {fqn_str}: 'related_classes' must be disjoint from "
                        f"'assembly_members' (overlap: {overlap!r})",
                    )

    mating_plane = record.get("mating_plane", "<missing>")
    if mating_plane == "<missing>":
        _fail(errors, f"class {fqn_str}: missing 'mating_plane' key (schema 1.4)")
    elif mating_plane is not None:
        if not isinstance(mating_plane, str) or not mating_plane.strip() or mating_plane != mating_plane.strip():
            _fail(
                errors,
                f"class {fqn_str}: 'mating_plane' must be null or a non-empty stripped string "
                f"(got {mating_plane!r})",
            )

    return fqn if isinstance(fqn, str) else None


def validate(payload: object) -> tuple[list[str], list[str]]:
    """Run schema checks. Returns (errors, null_accessor_fqns)."""
    errors: list[str] = []
    null_accessors: list[str] = []

    if not isinstance(payload, dict):
        _fail(errors, "top-level JSON must be an object")
        return errors, null_accessors

    schema_version = payload.get("schema_version")
    if not isinstance(schema_version, str) or not schema_version:
        _fail(errors, "'schema_version' must be a non-empty string")
    elif schema_version != SCHEMA_VERSION:
        _fail(
            errors,
            f"'schema_version' mismatch: expected {SCHEMA_VERSION!r}, "
            f"got {schema_version!r}. Bump the extractor's SCHEMA_VERSION "
            "in lockstep when updating the schema.",
        )

    classes = payload.get("classes")
    if not isinstance(classes, list):
        _fail(errors, "'classes' must be a list")
        return errors, null_accessors
    if not classes:
        _fail(errors, "'classes' is empty — extractor produced no records")

    known_fqns: set[str] = {
        rec["fqn"]
        for rec in classes
        if isinstance(rec, dict) and isinstance(rec.get("fqn"), str) and rec["fqn"]
    }

    seen: dict[str, int] = {}
    for record in classes:
        fqn = _validate_class(record, errors=errors, known_fqns=known_fqns)
        if fqn is None:
            continue
        seen[fqn] = seen.get(fqn, 0) + 1
        if (
            isinstance(record, dict)
            and record.get("result_accessor") is None
            and record.get("capabilities") != []
        ):
            null_accessors.append(fqn)

    duplicates = sorted(fqn for fqn, count in seen.items() if count > 1)
    for fqn in duplicates:
        _fail(errors, f"duplicate fqn: {fqn}")

    # Cross-class Schema 1.4 graph invariants: member->assembly inversion,
    # co-member linking, and symmetric related_classes closure.
    by_fqn: dict[str, dict] = {
        rec["fqn"]: rec
        for rec in classes
        if isinstance(rec, dict) and isinstance(rec.get("fqn"), str) and rec["fqn"]
    }
    for fqn, rec in by_fqn.items():
        members = rec.get("assembly_members")
        related = rec.get("related_classes")
        if isinstance(members, list) and all(isinstance(m, str) for m in members):
            for m in members:
                peer = by_fqn.get(m)
                if peer is None:
                    continue
                peer_rel = peer.get("related_classes")
                if isinstance(peer_rel, list):
                    if fqn not in peer_rel:
                        _fail(
                            errors,
                            f"class {m}: missing inverse assembly link to {fqn} in "
                            "'related_classes'",
                        )
                    for co in members:
                        if co != m and co in by_fqn and co not in peer_rel:
                            _fail(
                                errors,
                                f"class {m}: missing co-member link to {co} (from {fqn}) "
                                "in 'related_classes'",
                            )
        if isinstance(related, list) and all(isinstance(r, str) for r in related):
            for rel in related:
                peer = by_fqn.get(rel)
                if peer is None:
                    continue
                peer_rel = peer.get("related_classes")
                peer_mem = peer.get("assembly_members")
                in_peer_rel = isinstance(peer_rel, list) and fqn in peer_rel
                in_peer_mem = isinstance(peer_mem, list) and fqn in peer_mem
                if not (in_peer_rel or in_peer_mem):
                    _fail(
                        errors,
                        f"class {fqn}: asymmetric 'related_classes' edge to {rel} "
                        f"(missing reverse link on {rel})",
                    )

    return errors, null_accessors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate engine_api.json against schema invariants.",
    )
    parser.add_argument(
        "--path",
        type=Path,
        default=_REPO_ROOT / "vibe_cading" / "engine_api.json",
        help="Path to engine_api.json (default: <repo>/vibe_cading/engine_api.json).",
    )
    args = parser.parse_args(argv)

    if not args.path.exists():
        print(f"engine_api.json not found at {args.path}", file=sys.stderr)
        return 1

    try:
        payload = json.loads(args.path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"engine_api.json is not valid JSON: {exc}", file=sys.stderr)
        return 1

    errors, null_accessors = validate(payload)

    if null_accessors:
        print(
            "warning: classes with null result_accessor (audit recommended): "
            + ", ".join(sorted(null_accessors)),
            file=sys.stderr,
        )

    if errors:
        for err in errors:
            print(f"error: {err}", file=sys.stderr)
        return 1

    n_classes = len(payload.get("classes", []))
    print(
        f"engine_api.json OK — schema_version={SCHEMA_VERSION}, {n_classes} classes",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
