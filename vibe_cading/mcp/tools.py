# SPDX-License-Identifier: Apache-2.0

"""The eight SDK-free MCP tool handlers + their JSON-schemas (R2/R3/R4/R9).

Each handler is a plain ``def handler(args: dict) -> dict`` paired with a plain
``*_SCHEMA`` JSON-schema dict (no ``mcp`` SDK types).  ``server.py`` iterates the
``TOOLS`` registry and wraps each handler in a thin closure that binds the SDK
content/``isError`` envelope around the plain-dict return / raised exception.
The SDK types live *only* in ``server.py``'s closure — this module imports
nothing from ``mcp``, so the handlers are unit-testable without standing up an
MCP session.

The discipline that this module (and ``context.py`` / ``contract.py``) stays
SDK-free is **enforced by the unit tests importing it with ``mcp`` absent** (the
no-``mcp`` lint stage): a stray top-level ``import mcp`` here would fail test
*collection* there.  The cross-package AST guard does NOT cover this direction —
this subtree is inside its carve-out.

Lazy-import discipline (R4)
---------------------------
``model_loader`` / ``preview`` / ``render_png`` are imported **lazily inside the
handlers that need them**, never at module top, so importing
``vibe_cading.mcp.tools`` for a unit test does not drag CAD kernels. ``json`` /
``tempfile`` / ``pathlib`` are stdlib and import-cheap, so they sit at module
top.

Errors
------
Handlers raise :class:`_ToolError` (carrying ``error_code`` / ``message`` /
``detail``) for the *documented* error cases; ``server.py`` converts both
``_ToolError`` and any unexpected exception into the structured MCP error
envelope.  Handlers return plain ``dict`` payloads on success.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any, Callable

from vibe_cading.mcp.contract import TOOL_CONTRACT_VERSION

# SVG text may be returned inline only under this byte cap; STEP/STL are never
# inlined (binary base64 bloats the JSON-RPC frame).  256 KiB.
MAX_INLINE_SVG_BYTES = 256 * 1024

# PNG / contact-sheet artifacts may be attached as ImageContent when
# return_inline=True and the file is at or below this byte cap.  512 KiB.
MAX_INLINE_PNG_BYTES = 512 * 1024

# Namespaced temp-dir prefix so compile artifacts are greppable/sweepable and
# never touch the repo tree.  Cleanup is deferred to the OS temp reaper, NOT
# eager-deleted: the file-path return contract requires the file to still exist
# when the (local) client opens it, so eager cleanup would race the client and
# hand back a dangling path.
_TEMP_PREFIX = "vibe_cading_mcp_"


class _ToolError(Exception):
    """A handled, structured tool error (becomes ``isError`` in ``server.py``).

    Carries the wire fields of the error envelope: ``error_code`` (a stable
    machine token), ``message`` (human-readable), and optional ``detail``.

    Underscore-prefixed (package-internal): clients never see this Python type —
    ``server.py`` converts it into the JSON ``{error_code, message, detail}``
    wire envelope before anything crosses the transport.  The ``_`` also keeps
    the ``engine_api`` AST extractor (which catalogs every *public* class under
    ``vibe_cading/**``) from mis-cataloging this infra exception as a model
    class.
    """

    def __init__(self, error_code: str, message: str, detail: str | None = None):
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.detail = detail

    def to_payload(self) -> dict[str, Any]:
        return {
            "error_code": self.error_code,
            "message": self.message,
            "detail": self.detail,
        }


# --------------------------------------------------------------------------
# engine_api.json access (R2) — read the committed contract, never AST-walk.
# --------------------------------------------------------------------------

# engine_api.json lives next to the vibe_cading package root
# (vibe_cading/engine_api.json).  This module is vibe_cading/mcp/tools.py, so
# the package root is the parent of this file's parent.
_ENGINE_API_PATH = Path(__file__).resolve().parent.parent / "engine_api.json"


def _load_engine_api() -> dict[str, Any]:
    """Read and parse the committed ``engine_api.json`` (R2).

    Deterministic: same file ⇒ same dict.  Never re-walks the AST — the JSON is
    kept fresh by ``gen_engine_api.py --check`` in CI; the MCP tools ride that
    gate.
    """
    with _ENGINE_API_PATH.open(encoding="utf-8") as fh:
        return json.load(fh)


def _class_summary(record: dict[str, Any]) -> dict[str, Any]:
    """Project a full class record down to the index summary fields."""
    doc = record.get("doc") or ""
    first_line = doc.strip().splitlines()[0] if doc.strip() else ""
    return {
        "fqn": record.get("fqn"),
        "name": record.get("name"),
        "module": record.get("module"),
        "doc_summary": first_line,
    }


# --------------------------------------------------------------------------
# Tool 1: list_engine_classes (R2)
# --------------------------------------------------------------------------

LIST_ENGINE_CLASSES_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "module_prefix": {
            "type": "string",
            "description": (
                "Filter to classes whose fqn or module starts with this prefix "
                "(e.g. 'vibe_cading.mechanical')."
            ),
        },
        "name_contains": {
            "type": "string",
            "description": (
                "Filter to classes whose short name contains this substring "
                "(case-insensitive)."
            ),
        },
    },
    "additionalProperties": False,
}


def list_engine_classes(args: dict[str, Any]) -> dict[str, Any]:
    """Return the class index from the committed ``engine_api.json`` (R2).

    Optional filters ``module_prefix`` (startswith on fqn/module) and
    ``name_contains`` (case-insensitive substring on the short name).  Both
    absent ⇒ the full index.  Deterministic: same JSON ⇒ same output.
    """
    api = _load_engine_api()
    classes = api.get("classes", [])

    module_prefix = args.get("module_prefix")
    name_contains = args.get("name_contains")

    if module_prefix:
        classes = [
            c
            for c in classes
            if str(c.get("fqn", "")).startswith(module_prefix)
            or str(c.get("module", "")).startswith(module_prefix)
        ]
    if name_contains:
        needle = name_contains.lower()
        classes = [c for c in classes if needle in str(c.get("name", "")).lower()]

    summaries = [_class_summary(c) for c in classes]
    return {
        "tool_contract_version": TOOL_CONTRACT_VERSION,
        "engine_api_schema_version": api.get("schema_version"),
        "count": len(summaries),
        "classes": summaries,
    }


# --------------------------------------------------------------------------
# Tool 2: query_engine_class (R2)
# --------------------------------------------------------------------------

QUERY_ENGINE_CLASS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "class_key": {
            "type": "string",
            "description": (
                "The class to look up.  Matched against fqn first (exact); if "
                "match='short' or the key has no '.', falls back to the short "
                "class name."
            ),
        },
        "match": {
            "type": "string",
            "enum": ["exact", "short"],
            "default": "exact",
            "description": (
                "'exact' matches fqn (with short-name fallback when the key has "
                "no dot); 'short' forces short-name matching."
            ),
        },
    },
    "required": ["class_key"],
    "additionalProperties": False,
}


def query_engine_class(args: dict[str, Any]) -> dict[str, Any]:
    """Return the full class record for ``class_key`` (R2).

    Lookup is **exact, not fuzzy**.  ``class_key`` matches ``fqn`` first.  If
    ``match='short'`` OR the key contains no ``.``, it falls back to matching the
    short ``name``; an *ambiguous* short name (>1 class shares it) returns an
    ``ambiguous_class`` error listing the candidate fqns rather than silently
    picking one.  A miss returns ``class_not_found``.
    """
    class_key = args.get("class_key")
    if not class_key:
        raise _ToolError(
            "bad_params",
            "query_engine_class requires a non-empty 'class_key'",
            repr(class_key),
        )
    match = args.get("match", "exact")

    api = _load_engine_api()
    classes = api.get("classes", [])

    def _wrap(record: dict[str, Any]) -> dict[str, Any]:
        return {
            "tool_contract_version": TOOL_CONTRACT_VERSION,
            "engine_api_schema_version": api.get("schema_version"),
            "class": record,
        }

    # fqn-exact path (default, unless caller forces short matching)
    if match != "short":
        for c in classes:
            if c.get("fqn") == class_key:
                return _wrap(c)

    # short-name fallback: forced by match='short', or when the key has no dot,
    # or when no fqn matched above.
    short_matches = [c for c in classes if c.get("name") == class_key]
    if len(short_matches) == 1:
        return _wrap(short_matches[0])
    if len(short_matches) > 1:
        candidates = sorted(str(c.get("fqn")) for c in short_matches)
        raise _ToolError(
            "ambiguous_class",
            f"Short name '{class_key}' is ambiguous ({len(candidates)} classes)",
            ", ".join(candidates),
        )

    raise _ToolError(
        "class_not_found",
        f"No class matching '{class_key}'",
        class_key,
    )


# --------------------------------------------------------------------------
# Tool 3: get_design_context (R3)
# --------------------------------------------------------------------------

GET_DESIGN_CONTEXT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "profile": {
            "type": "string",
            "description": (
                "Optional tolerance-profile name (e.g. 'fdm_standard'); absent "
                "⇒ the resolved default (honours .env PRINT_PROFILE)."
            ),
        },
    },
    "additionalProperties": False,
}


def get_design_context(args: dict[str, Any]) -> dict[str, Any]:
    """Return the curated design-context aggregate (R3).

    Live tolerance profile + curated constant allowlist + doc pointers, wrapped
    with ``tool_contract_version``.  Delegates to ``context.get_design_context``
    (the aggregation logic + the curated allowlist live there; this handler is a
    thin adapter that adds the contract-version envelope).
    """
    # Lazy import keeps the handler module SDK-free *and* defers even the
    # constants/print_settings import until a context call actually happens.
    from vibe_cading.mcp.context import get_design_context as _aggregate

    payload = _aggregate(args.get("profile"))
    return {"tool_contract_version": TOOL_CONTRACT_VERSION, **payload}


# --------------------------------------------------------------------------
# Tool 4: compile_model (R4)
# --------------------------------------------------------------------------

COMPILE_MODEL_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "class_path": {
            "type": "string",
            "description": (
                "Dotted 'module.ClassName' path of the model to compile "
                "(mutually exclusive with 'preset')."
            ),
        },
        "preset": {
            "type": "string",
            "description": (
                "Preset ID from build.toml / local/presets.toml to compile "
                "(mutually exclusive with 'class_path')."
            ),
        },
        "params": {
            "type": "object",
            "description": (
                "Constructor kwargs as a JSON object (e.g. {\"length_in_studs\": 5}). "
                "When 'preset' is supplied, merged over preset params."
            ),
        },
        "outputs": {
            "type": "array",
            "items": {"type": "string", "enum": ["step", "stl", "svg", "png", "sheet"]},
            "description": (
                "Artifact formats to produce. Defaults to [\"step\"] (or "
                "[preset.format] when 'preset' is supplied)."
            ),
        },
        "views": {
            "type": "array",
            "items": {"type": "string"},
            "description": (
                "View names for svg/png/sheet output. Defaults to [\"iso_ne\"] for "
                "svg/png and [\"iso_ne\", \"iso_sw\", \"top\", \"front\"] for sheet."
            ),
        },
        "return_inline": {
            "type": "boolean",
            "description": (
                "Opt-in inline SVG text (<= 256 KiB) or ImageContent attachment for "
                "png/sheet (<= 512 KiB). Defaults to false."
            ),
        },
    },
    "additionalProperties": False,
}


def _params_object_to_kv(params: dict[str, Any]) -> list[str]:
    """Normalize a JSON params object to ``model_loader.parse_params``' k=v form.

    Encoding decision (design OQ2): the MCP arg is the idiomatic native JSON
    object (``{"length_in_studs": 5}``), but we route it through
    ``parse_params`` so the exact int→float→bool→str cast ladder is
    single-sourced in ``model_loader`` rather than re-derived here.  Each value
    is stringified; ``parse_params`` then re-casts it through the canonical
    ladder.
    """
    return [f"{k}={v}" for k, v in params.items()]


def _load_target(
    *,
    class_path: Any = None,
    step_path: Any = None,
    params_obj: Any = None,
    assembly: bool = False,
    typed_params: bool = False,
    profile: str | None = None,
    out_intent: list[Any] | None = None,
) -> tuple[str, Any, list[tuple[Any, str, str]]]:
    """Load a model class, assembly module, or STEP file into ``(label, solid, pieces)``."""
    has_class = bool(class_path)
    has_step = bool(step_path)
    if has_class == has_step:
        raise _ToolError(
            "bad_params",
            "Provide exactly one of 'class_path' or 'step_path'",
            f"class_path={class_path!r}, step_path={step_path!r}",
        )
    if assembly and has_step:
        raise _ToolError(
            "bad_params",
            "'assembly=true' cannot be combined with 'step_path'",
            repr(step_path),
        )
    if params_obj is None:
        params_obj = {}
    if not isinstance(params_obj, dict):
        raise _ToolError(
            "bad_params",
            "'params' must be a JSON object",
            repr(params_obj),
        )

    from vibe_cading.tools import model_loader
    from vibe_cading.tools.step_primitives import StepLoadError, load_step

    if typed_params:
        # Preset compilation merges natively typed TOML + JSON values (lists,
        # dicts, numeric-looking strings); bypass stringify+parse_params so
        # values reach cls(**params) unmodified.
        params = dict(params_obj)
    else:
        try:
            params = model_loader.parse_params(_params_object_to_kv(params_obj))
        except ValueError as exc:
            raise _ToolError("bad_params", f"Invalid params: {exc}", str(exc)) from exc

    if has_step:
        if not isinstance(step_path, str):
            raise _ToolError("bad_params", "'step_path' must be a string", repr(step_path))
        try:
            loaded = load_step(step_path)
            label = Path(step_path).stem
            if out_intent is not None:
                from vibe_cading.design.intent import IntentValidationError, discover_intent

                try:
                    out_intent.append(discover_intent(Path(step_path)))
                except IntentValidationError as exc:
                    raise _ToolError(
                        "model_error",
                        f"Malformed ManufacturingIntent metadata for STEP file: {exc}",
                        str(step_path),
                    ) from exc
            return label, loaded.solid, [(loaded.solid, label, "royalblue")]
        except _ToolError:
            raise
        except StepLoadError as exc:
            code = "bad_params" if not Path(step_path).exists() else "model_error"
            raise _ToolError(code, f"Could not load STEP file: {exc}", str(step_path)) from exc
        except Exception as exc:  # noqa: BLE001
            raise _ToolError(
                "compile_failed",
                "Failed while loading STEP file",
                f"{type(exc).__name__}: {exc}",
            ) from exc

    if not isinstance(class_path, str):
        raise _ToolError("bad_params", "'class_path' must be a string", repr(class_path))

    if assembly:
        try:
            label = class_path.rsplit(".", 1)[-1]
            pieces = model_loader.load_assembly(class_path, params)
            solid = model_loader.pieces_to_solid(pieces)
            return label, solid, pieces
        except ModuleNotFoundError as exc:
            raise _ToolError(
                "module_not_found",
                f"Could not import assembly module for {class_path!r}",
                str(exc),
            ) from exc
        except AttributeError as exc:
            raise _ToolError(
                "class_not_found",
                f"Assembly module missing assemble() for {class_path!r}",
                str(exc),
            ) from exc
        except TypeError as exc:
            if "must be a Solid" in str(exc) or "expected Solid" in str(exc):
                raise _ToolError(
                    "model_error",
                    f"Assembly returned invalid solid: {exc}",
                    str(exc),
                ) from exc
            raise _ToolError(
                "bad_params",
                f"assemble() rejected params: {exc}",
                str(exc),
            ) from exc
        except ValueError as exc:
            raise _ToolError("model_error", f"Assembly raised: {exc}", str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            raise _ToolError(
                "compile_failed",
                "Backend failed during assembly load",
                f"{type(exc).__name__}: {exc}",
            ) from exc

    try:
        cls = model_loader.load_class(class_path)
    except ValueError as exc:
        raise _ToolError(
            "bad_class_path",
            "class_path must be 'module.ClassName'",
            class_path,
        ) from exc
    except ModuleNotFoundError as exc:
        raise _ToolError(
            "module_not_found",
            f"Could not import module for {class_path!r}",
            str(exc),
        ) from exc
    except AttributeError as exc:
        raise _ToolError(
            "class_not_found",
            f"Module has no such class for {class_path!r}",
            str(exc),
        ) from exc

    import contextlib

    ctx = contextlib.nullcontext()
    call_params = dict(params)
    if profile is not None:
        from vibe_cading.print_settings import get_profile, track_profile_reads

        try:
            active_prof = get_profile(profile, strict=True)
        except ValueError as exc:
            raise _ToolError(
                "bad_params",
                f"Failed to load tolerance profile {profile!r}: {exc}",
                str(exc),
            ) from exc
        call_params = model_loader._apply_profile_override_to_params(
            cls, call_params, active_prof
        )
        ctx = track_profile_reads(default_profile=active_prof)

    with ctx:
        try:
            instance = cls(**call_params)
        except TypeError as exc:
            raise _ToolError(
                "bad_params",
                f"Constructor rejected params: {exc}",
                str(exc),
            ) from exc
        except ValueError as exc:
            raise _ToolError(
                "model_error",
                f"Model constructor raised: {exc}",
                str(exc),
            ) from exc
        except Exception as exc:  # noqa: BLE001
            raise _ToolError(
                "compile_failed",
                "Backend failed during instantiation",
                f"{type(exc).__name__}: {exc}",
            ) from exc

        try:
            solid = model_loader.resolve_solid(instance)
        except (ValueError, TypeError) as exc:
            raise _ToolError(
                "model_error",
                f"Model raised while resolving solid: {exc}",
                str(exc),
            ) from exc

    if out_intent is not None:
        from vibe_cading.design.intent import IntentValidationError
        from vibe_cading.design.protocol import get_manufacturing_intent

        try:
            out_intent.append(get_manufacturing_intent(instance))
        except (TypeError, IntentValidationError) as exc:
            raise _ToolError(
                "model_error",
                f"Model exposed invalid ManufacturingIntent: {exc}",
                str(exc),
            ) from exc

    label = class_path.rsplit(".", 1)[-1]
    return label, solid, [(solid, label, "royalblue")]


def _geometry_summary(solid: Any, label: str) -> dict[str, Any]:
    """Compute compact geometry metrics from an already-built solid."""
    from vibe_cading.tools import step_summary

    summary = step_summary.summarise_solid(solid, label=label)
    bb = summary["bbox"]
    return {
        "solids": summary["solids"],
        "topology_ok": summary["solids"] == 1,
        "volume_mm3": summary["volume"],
        "bbox": {
            k: bb[k]
            for k in (
                "xmin",
                "xmax",
                "ymin",
                "ymax",
                "zmin",
                "zmax",
                "xspan",
                "yspan",
                "zspan",
            )
        },
    }


def _attach_inline_svg(artifact: dict[str, Any], svg_path: Path) -> None:
    size = svg_path.stat().st_size
    if size <= MAX_INLINE_SVG_BYTES:
        artifact["inline"] = svg_path.read_text(encoding="utf-8")
    else:
        artifact["note"] = "svg exceeded inline cap; path-only"


def _attach_inline_png(artifact: dict[str, Any], png_path: Path) -> None:
    size = png_path.stat().st_size
    if size <= MAX_INLINE_PNG_BYTES:
        artifact["inline_attached"] = True
    else:
        artifact["note"] = "png exceeded inline cap; path-only"


def _require_pos_float(raw: Any, field: str) -> float:
    import math

    if (
        isinstance(raw, bool)
        or not isinstance(raw, (int, float))
        or not math.isfinite(float(raw))
        or float(raw) <= 0.0
    ):
        raise _ToolError("bad_params", f"{field} must be a positive finite number", repr(raw))
    return float(raw)


def _require_bool(raw: Any, field: str) -> bool:
    if not isinstance(raw, bool):
        raise _ToolError("bad_params", f"{field} must be a boolean", repr(raw))
    return raw


def compile_model(args: dict[str, Any]) -> dict[str, Any]:
    """Compile a model class or preset once locally and return artifacts + geometry summary."""
    raw_class_path = args.get("class_path")
    raw_preset = args.get("preset")
    has_class = raw_class_path is not None
    has_preset = raw_preset is not None

    if has_class and (not isinstance(raw_class_path, str) or not raw_class_path):
        raise _ToolError(
            "bad_params",
            "compile_model 'class_path' must be a non-empty string",
            repr(raw_class_path),
        )
    if has_preset and (not isinstance(raw_preset, str) or not raw_preset):
        raise _ToolError(
            "bad_params",
            "compile_model 'preset' must be a non-empty string",
            repr(raw_preset),
        )
    if has_class == has_preset:
        raise _ToolError(
            "bad_params",
            "compile_model requires exactly one of 'class_path' or 'preset'",
            f"class_path={raw_class_path!r}, preset={raw_preset!r}",
        )

    raw_params = args.get("params")
    params_obj = {} if raw_params is None else raw_params
    if not isinstance(params_obj, dict):
        raise _ToolError(
            "bad_params",
            "compile_model 'params' must be a JSON object",
            repr(params_obj),
        )

    preset_id: str | None = None
    preset_format: str | None = None
    preset_profile: str | None = None
    typed_params = False
    if has_preset:
        from vibe_cading.tools import presets as presets_mod

        preset_id = raw_preset
        try:
            preset_entry = presets_mod.get_preset(preset_id)
        except KeyError as exc:
            raise _ToolError(
                "preset_not_found",
                f"Unknown preset {preset_id!r}",
                preset_id,
            ) from exc
        except (FileNotFoundError, ValueError) as exc:
            raise _ToolError(
                "bad_params",
                f"Could not load preset manifest: {exc}",
                str(exc),
            ) from exc
        class_path = preset_entry["model"]
        params_obj = {**preset_entry["params"], **params_obj}
        preset_format = preset_entry["format"]
        preset_profile = preset_entry.get("profile")
        typed_params = True
    else:
        class_path = raw_class_path

    raw_outputs = args.get("outputs")
    if raw_outputs is None:
        outputs = [preset_format] if preset_format is not None else ["step"]
    elif (
        not isinstance(raw_outputs, list)
        or not raw_outputs
        or any(not isinstance(o, str) for o in raw_outputs)
    ):
        raise _ToolError(
            "bad_params",
            "compile_model 'outputs' must be a non-empty array of format names",
            repr(raw_outputs),
        )
    else:
        outputs = raw_outputs

    explicit_views = args.get("views")
    if explicit_views is not None and (
        not isinstance(explicit_views, list)
        or not explicit_views
        or any(not isinstance(v, str) for v in explicit_views)
    ):
        raise _ToolError(
            "bad_params",
            "compile_model 'views' must be a non-empty array of view names",
            repr(explicit_views),
        )

    return_inline = _require_bool(args.get("return_inline", False), "compile_model 'return_inline'")

    valid_formats = ("step", "stl", "svg", "png", "sheet")
    unknown_formats = [o for o in outputs if o not in valid_formats]
    if unknown_formats:
        raise _ToolError(
            "bad_params",
            f"Unknown output format(s): {unknown_formats}",
            "valid formats: step, stl, svg, png, sheet",
        )

    # Lazy imports — keep tools.py SDK-free AND CAD-kernel-free at module
    # load; model/rendering modules are pulled in here only when a compile runs.
    from vibe_cading.tools import model_loader, preview, render_png

    try:
        resolved_views = model_loader.expand_views(explicit_views, ["iso_ne"])
    except ValueError as exc:
        raise _ToolError("bad_view", f"Unknown view(s): {exc}", str(exc)) from exc

    class_name, solid, pieces = _load_target(
        class_path=class_path,
        params_obj=params_obj,
        assembly=False,
        typed_params=typed_params,
        profile=preset_profile,
    )
    out_dir = Path(tempfile.mkdtemp(prefix=_TEMP_PREFIX))
    artifacts: list[dict[str, Any]] = []

    try:
        geometry_summary = _geometry_summary(solid, class_name)
    except Exception as exc:  # noqa: BLE001
        raise _ToolError(
            "compile_failed",
            "Failed while summarizing solid",
            f"{type(exc).__name__}: {exc}",
        ) from exc

    # ---- STEP / STL from the single built solid -----------------------------
    binary_formats = [o for o in outputs if o in ("step", "stl")]
    if binary_formats:
        for fmt in binary_formats:
            path = out_dir / f"{class_name}.{fmt}"
            try:
                if fmt == "step":
                    solid.export_step(path)
                else:
                    solid.export_stl(path)
            except Exception as exc:  # noqa: BLE001
                raise _ToolError(
                    "compile_failed",
                    "Backend failed during export",
                    f"{type(exc).__name__}: {exc}",
                ) from exc
            artifacts.append({"format": fmt, "path": str(path)})

    # ---- SVG via export_previews_for_solid (builds once!) -------------------
    if "svg" in outputs:
        try:
            written = preview.export_previews_for_solid(
                solid, class_name, out_dir, views=resolved_views, quiet=True
            )
        except ValueError as exc:
            raise _ToolError("bad_view", f"Unknown view(s): {exc}", str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            raise _ToolError(
                "compile_failed",
                "Failed during SVG render",
                f"{type(exc).__name__}: {exc}",
            ) from exc

        for svg_path in written:
            view = svg_path.stem[len(class_name) + 1:]
            artifact: dict[str, Any] = {
                "format": "svg",
                "view": view,
                "path": str(svg_path),
            }
            if return_inline:
                _attach_inline_svg(artifact, svg_path)
            artifacts.append(artifact)

    # ---- Shaded PNG / multi-view contact sheet via render_png ---------------
    if "png" in outputs:
        for view in resolved_views:
            png_path = out_dir / f"{class_name}_{view}.png"
            try:
                render_png.render_png(pieces, png_path, view=view)
            except ValueError as exc:
                raise _ToolError("bad_view", f"Unknown view(s): {exc}", str(exc)) from exc
            except Exception as exc:  # noqa: BLE001
                raise _ToolError(
                    "compile_failed",
                    "VTK failed during PNG render",
                    f"{type(exc).__name__}: {exc}",
                ) from exc
            artifact = {
                "format": "png",
                "view": view,
                "path": str(png_path),
            }
            if return_inline:
                _attach_inline_png(artifact, png_path)
            artifacts.append(artifact)

    if "sheet" in outputs:
        sheet_views = resolved_views if explicit_views is not None else None
        sheet_path = out_dir / f"{class_name}_sheet.png"
        try:
            render_png.render_contact_sheet(
                pieces, sheet_path, views=sheet_views, title=class_name
            )
        except ValueError as exc:
            raise _ToolError("bad_view", f"Unknown view(s): {exc}", str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            raise _ToolError(
                "compile_failed",
                "VTK failed during contact-sheet render",
                f"{type(exc).__name__}: {exc}",
            ) from exc
        artifact = {
            "format": "sheet",
            "views": list(sheet_views or render_png.DEFAULT_SHEET_VIEWS),
            "path": str(sheet_path),
        }
        if return_inline:
            _attach_inline_png(artifact, sheet_path)
        artifacts.append(artifact)

    payload: dict[str, Any] = {
        "tool_contract_version": TOOL_CONTRACT_VERSION,
        "geometry_summary": geometry_summary,
        "artifacts": artifacts,
    }
    if preset_id is not None:
        payload["preset"] = preset_id
    return payload


# --------------------------------------------------------------------------
# Tool 8: list_presets
# --------------------------------------------------------------------------

LIST_PRESETS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "tag": {
            "type": "string",
            "description": "Filter by exact tag (case-insensitive).",
        },
        "query": {
            "type": "string",
            "description": "Case-insensitive substring match against id/model/description/tags/notes.",
        },
        "source": {
            "type": "string",
            "enum": ["all", "public", "local"],
            "default": "all",
            "description": "Filter by registry source ('all', 'public', or 'local').",
        },
        "backend": {
            "type": "string",
            "enum": ["all", "cadquery", "build123d"],
            "default": "all",
            "description": "Filter by backend tag ('all', 'cadquery', or 'build123d').",
        },
    },
    "additionalProperties": False,
}


def list_presets(args: dict[str, Any]) -> dict[str, Any]:
    """List public (``build.toml``) and personal (``local/presets.toml``) presets."""
    tag = args.get("tag")
    query = args.get("query")
    source = args.get("source", "all")
    backend = args.get("backend", "all")

    if tag is not None and not isinstance(tag, str):
        raise _ToolError("bad_params", "list_presets 'tag' must be a string", repr(tag))
    if query is not None and not isinstance(query, str):
        raise _ToolError("bad_params", "list_presets 'query' must be a string", repr(query))

    from vibe_cading.tools import presets as presets_mod

    try:
        items = presets_mod.list_presets(
            tag=tag,
            query=query,
            source=source,
            backend=backend,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise _ToolError("bad_params", f"Failed to list presets: {exc}", str(exc)) from exc

    return {
        "tool_contract_version": TOOL_CONTRACT_VERSION,
        "count": len(items),
        "presets": items,
    }


# --------------------------------------------------------------------------
# Tool 5: inspect_model
# --------------------------------------------------------------------------

_INSPECT_VALID_CHECKS = ("topology", "summary", "holes", "faces", "dfam", "structural")

_STRUCTURAL_VALID_PROCESSES = ("fdm", "sla", "sls", "cnc", "other")
_STRUCTURAL_VALID_CHECKS = ("sc1", "sc2", "sc4", "sc5")
_STRUCTURAL_VALID_LOAD_KINDS = (
    "tension",
    "compression",
    "bending",
    "shear",
    "torsion",
    "snap_flex",
    "clamp_preload",
)

INSPECT_MODEL_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "class_path": {
            "type": "string",
            "description": "Dotted 'module.ClassName' (or assembly module when assembly=true).",
        },
        "step_path": {
            "type": "string",
            "description": "Path to a .step / .stp file (mutually exclusive with class_path).",
        },
        "params": {
            "type": "object",
            "description": "Optional constructor / assemble() kwargs as a JSON object.",
        },
        "assembly": {
            "type": "boolean",
            "default": False,
            "description": "Treat class_path as an assembly module exposing assemble().",
        },
        "checks": {
            "type": "array",
            "items": {"type": "string", "enum": list(_INSPECT_VALID_CHECKS)},
            "description": "Checks to run. Defaults to [\"topology\", \"summary\", \"dfam\"].",
        },
        "dfam_params": {
            "type": "object",
            "description": "Optional process parameters forwarded to dfam_check.run_dfam_check.",
            "properties": {
                "nozzle": {"type": "number"},
                "line_width": {"type": "number"},
                "layer_height": {"type": "number"},
                "first_layer_height": {"type": "number"},
                "max_overhang_deg": {"type": "number"},
                "max_bridge_mm": {"type": "number"},
                "rotate_xyz": {
                    "type": "array",
                    "items": {"type": "number"},
                    "minItems": 3,
                    "maxItems": 3,
                },
                "expected_solids": {"type": "integer"},
                "spacing": {"type": "number"},
                "strict_grid": {"type": "boolean"},
            },
            "additionalProperties": False,
        },
        "structural_params": {
            "type": "object",
            "description": "Optional parameters forwarded to structural_check.run_structural_check.",
            "properties": {
                "axis": {
                    "oneOf": [
                        {"type": "string", "enum": ["X", "Y", "Z", "-X", "-Y", "-Z"]},
                        {
                            "type": "array",
                            "items": {"type": "number"},
                            "minItems": 3,
                            "maxItems": 3,
                        },
                    ],
                },
                "step": {"type": "number"},
                "min_r_over_t": {"type": "number"},
                "min_ligament_factor": {"type": "number"},
                "min_pitch_factor": {"type": "number"},
                "min_boss_wall_ratio": {"type": "number"},
                "line_width": {"type": "number"},
                "sigma_xy": {"type": "number"},
                "sigma_z": {"type": "number"},
                "safety_factor": {"type": "number"},
                "process": {
                    "type": "string",
                    "enum": list(_STRUCTURAL_VALID_PROCESSES),
                },
                "rotate_xyz": {
                    "type": "array",
                    "items": {"type": "number"},
                    "minItems": 3,
                    "maxItems": 3,
                },
                "force_n": {"type": "number"},
                "moment_nmm": {"type": "number"},
                "torque_nmm": {"type": "number"},
                "load_axes": {
                    "type": "array",
                    "items": {
                        "oneOf": [
                            {
                                "type": "array",
                                "items": {"type": "number"},
                                "minItems": 3,
                                "maxItems": 3,
                            },
                            {
                                "type": "object",
                                "properties": {
                                    "label": {"type": "string", "minLength": 1},
                                    "axis": {
                                        "type": "array",
                                        "items": {"type": "number"},
                                        "minItems": 3,
                                        "maxItems": 3,
                                    },
                                    "kind": {
                                        "type": "string",
                                        "enum": list(_STRUCTURAL_VALID_LOAD_KINDS),
                                    },
                                },
                                "required": ["axis"],
                                "additionalProperties": False,
                            },
                        ],
                    },
                },
                "checks": {
                    "type": "array",
                    "minItems": 1,
                    "items": {
                        "type": "string",
                        "enum": list(_STRUCTURAL_VALID_CHECKS),
                    },
                },
            },
            "additionalProperties": False,
        },
    },
    "additionalProperties": False,
}


_DFAM_ALLOWED_KEYS = frozenset({
    "nozzle",
    "line_width",
    "layer_height",
    "first_layer_height",
    "max_overhang_deg",
    "max_bridge_mm",
    "rotate_xyz",
    "expected_solids",
    "spacing",
    "strict_grid",
})

_STRUCTURAL_ALLOWED_KEYS = frozenset({
    "axis",
    "step",
    "min_r_over_t",
    "min_ligament_factor",
    "min_pitch_factor",
    "min_boss_wall_ratio",
    "line_width",
    "sigma_xy",
    "sigma_z",
    "safety_factor",
    "process",
    "rotate_xyz",
    "force_n",
    "moment_nmm",
    "torque_nmm",
    "load_axes",
    "checks",
})


def _validate_vec3(raw: Any, field: str) -> tuple[float, float, float]:
    import math

    if (
        not isinstance(raw, list)
        or len(raw) != 3
        or any(
            isinstance(v, bool)
            or not isinstance(v, (int, float))
            or not math.isfinite(float(v))
            for v in raw
        )
    ):
        raise _ToolError("bad_params", f"{field} must be a 3-number array [x, y, z]", repr(raw))
    return (float(raw[0]), float(raw[1]), float(raw[2]))


def _validate_dfam_params(dfam_params: dict[str, Any]) -> dict[str, Any]:
    import math

    unknown = sorted(set(dfam_params) - _DFAM_ALLOWED_KEYS)
    if unknown:
        raise _ToolError(
            "bad_params",
            f"Unknown dfam_params key(s): {unknown}",
            f"valid keys: {sorted(_DFAM_ALLOWED_KEYS)}",
        )

    nozzle = _require_pos_float(dfam_params["nozzle"], "dfam_params.nozzle") if "nozzle" in dfam_params else 0.4
    line_width = (
        _require_pos_float(dfam_params["line_width"], "dfam_params.line_width")
        if "line_width" in dfam_params
        else 0.45
    )
    layer_height = (
        _require_pos_float(dfam_params["layer_height"], "dfam_params.layer_height")
        if "layer_height" in dfam_params
        else 0.2
    )
    raw_h0 = dfam_params.get("first_layer_height")
    first_layer_height = (
        _require_pos_float(raw_h0, "dfam_params.first_layer_height")
        if raw_h0 is not None
        else None
    )

    if "max_overhang_deg" in dfam_params:
        raw_ov = dfam_params["max_overhang_deg"]
        if (
            isinstance(raw_ov, bool)
            or not isinstance(raw_ov, (int, float))
            or not math.isfinite(float(raw_ov))
            or not (0.0 < float(raw_ov) < 90.0)
        ):
            raise _ToolError(
                "bad_params",
                "dfam_params.max_overhang_deg must be a number in (0, 90)",
                repr(raw_ov),
            )
        max_overhang_deg = float(raw_ov)
    else:
        max_overhang_deg = 45.0

    max_bridge_mm = (
        _require_pos_float(dfam_params["max_bridge_mm"], "dfam_params.max_bridge_mm")
        if "max_bridge_mm" in dfam_params
        else 10.0
    )
    raw_spacing = dfam_params.get("spacing")
    spacing = (
        _require_pos_float(raw_spacing, "dfam_params.spacing")
        if raw_spacing is not None
        else None
    )

    if "expected_solids" in dfam_params:
        raw_solids = dfam_params["expected_solids"]
        if isinstance(raw_solids, bool) or not isinstance(raw_solids, int) or raw_solids < 1:
            raise _ToolError(
                "bad_params",
                "dfam_params.expected_solids must be an integer >= 1",
                repr(raw_solids),
            )
        expected_solids = raw_solids
    else:
        expected_solids = 1

    strict_grid = _require_bool(dfam_params.get("strict_grid", False), "dfam_params.strict_grid")

    rotate_xyz = (
        _validate_vec3(dfam_params["rotate_xyz"], "dfam_params.rotate_xyz")
        if dfam_params.get("rotate_xyz") is not None
        else None
    )

    return {
        "nozzle": nozzle,
        "line_width": line_width,
        "layer_height": layer_height,
        "first_layer_height": first_layer_height,
        "max_overhang_deg": max_overhang_deg,
        "max_bridge_mm": max_bridge_mm,
        "rotate_xyz": rotate_xyz,
        "expected_solids": expected_solids,
        "spacing": spacing,
        "strict_grid": strict_grid,
    }


def _require_nonneg_float(raw: Any, field: str) -> float:
    import math

    if (
        isinstance(raw, bool)
        or not isinstance(raw, (int, float))
        or not math.isfinite(float(raw))
        or float(raw) < 0.0
    ):
        raise _ToolError(
            "bad_params", f"{field} must be a non-negative finite number", repr(raw)
        )
    return float(raw)


def _validate_nonzero_vec3(raw: Any, field: str) -> tuple[float, float, float]:
    vec = _validate_vec3(raw, field)
    if vec[0] * vec[0] + vec[1] * vec[1] + vec[2] * vec[2] <= 1e-18:
        raise _ToolError("bad_params", f"{field} must be a non-zero 3-vector", repr(raw))
    return vec


def _validate_structural_params(structural_params: dict[str, Any]) -> dict[str, Any]:
    unknown = sorted(set(structural_params) - _STRUCTURAL_ALLOWED_KEYS)
    if unknown:
        raise _ToolError(
            "bad_params",
            f"Unknown structural_params key(s): {unknown}",
            f"valid keys: {sorted(_STRUCTURAL_ALLOWED_KEYS)}",
        )

    out: dict[str, Any] = {}

    if "axis" in structural_params:
        raw_ax = structural_params["axis"]
        if isinstance(raw_ax, str):
            if raw_ax not in ("X", "Y", "Z", "-X", "-Y", "-Z"):
                raise _ToolError(
                    "bad_params",
                    "structural_params.axis must be 'X', 'Y', 'Z', '-X', '-Y', '-Z', or a non-zero 3-vector",
                    repr(raw_ax),
                )
            out["axis"] = raw_ax
        else:
            out["axis"] = _validate_nonzero_vec3(raw_ax, "structural_params.axis")

    for pos_key in (
        "step",
        "min_r_over_t",
        "min_ligament_factor",
        "min_pitch_factor",
        "min_boss_wall_ratio",
        "line_width",
        "sigma_xy",
        "sigma_z",
        "safety_factor",
    ):
        if pos_key in structural_params:
            out[pos_key] = _require_pos_float(
                structural_params[pos_key], f"structural_params.{pos_key}"
            )

    for nonneg_key in ("force_n", "moment_nmm", "torque_nmm"):
        if nonneg_key in structural_params:
            out[nonneg_key] = _require_nonneg_float(
                structural_params[nonneg_key], f"structural_params.{nonneg_key}"
            )

    if "process" in structural_params:
        raw_proc = structural_params["process"]
        if not isinstance(raw_proc, str) or raw_proc not in _STRUCTURAL_VALID_PROCESSES:
            raise _ToolError(
                "bad_params",
                f"structural_params.process must be one of {list(_STRUCTURAL_VALID_PROCESSES)}",
                repr(raw_proc),
            )
        out["process"] = raw_proc

    if "rotate_xyz" in structural_params:
        out["rotate_xyz"] = _validate_vec3(
            structural_params["rotate_xyz"], "structural_params.rotate_xyz"
        )

    if "load_axes" in structural_params:
        raw_la = structural_params["load_axes"]
        if not isinstance(raw_la, list):
            raise _ToolError(
                "bad_params",
                "structural_params.load_axes must be an array",
                repr(raw_la),
            )
        parsed_la: list[Any] = []
        for idx, item in enumerate(raw_la):
            if isinstance(item, dict):
                extra = sorted(set(item) - {"label", "axis", "kind"})
                if extra or "axis" not in item:
                    raise _ToolError(
                        "bad_params",
                        f"structural_params.load_axes[{idx}] must have 'axis' and optional 'label'/'kind'",
                        repr(item),
                    )
                entry: dict[str, Any] = {
                    "axis": _validate_nonzero_vec3(
                        item["axis"], f"structural_params.load_axes[{idx}].axis"
                    )
                }
                if "label" in item:
                    if not isinstance(item["label"], str) or not item["label"].strip():
                        raise _ToolError(
                            "bad_params",
                            f"structural_params.load_axes[{idx}].label must be a non-empty string",
                            repr(item["label"]),
                        )
                    entry["label"] = item["label"]
                if "kind" in item:
                    if (
                        not isinstance(item["kind"], str)
                        or item["kind"] not in _STRUCTURAL_VALID_LOAD_KINDS
                    ):
                        raise _ToolError(
                            "bad_params",
                            f"structural_params.load_axes[{idx}].kind must be one of "
                            f"{list(_STRUCTURAL_VALID_LOAD_KINDS)}",
                            repr(item["kind"]),
                        )
                    entry["kind"] = item["kind"]
                parsed_la.append(entry)
            else:
                parsed_la.append(
                    _validate_nonzero_vec3(item, f"structural_params.load_axes[{idx}]")
                )
        out["load_axes"] = parsed_la

    if "checks" in structural_params:
        raw_sc = structural_params["checks"]
        if (
            not isinstance(raw_sc, list)
            or not raw_sc
            or any(not isinstance(c, str) for c in raw_sc)
        ):
            raise _ToolError(
                "bad_params",
                "structural_params.checks must be a non-empty array of check names",
                repr(raw_sc),
            )
        bad_sc = [c for c in raw_sc if c not in _STRUCTURAL_VALID_CHECKS]
        if bad_sc:
            raise _ToolError(
                "bad_params",
                f"Unknown structural check(s): {bad_sc}",
                f"valid checks: {', '.join(_STRUCTURAL_VALID_CHECKS)}",
            )
        out["checks"] = list(raw_sc)

    return out


def inspect_model(args: dict[str, Any]) -> dict[str, Any]:
    """Run topology, geometry summary, feature detection, DfAM, and/or structural checks."""
    raw_checks = args.get("checks")
    checks = ["topology", "summary", "dfam"] if raw_checks is None else raw_checks
    if not isinstance(checks, list) or not checks or any(not isinstance(c, str) for c in checks):
        raise _ToolError("bad_params", "'checks' must be a non-empty array of check names", repr(checks))
    unknown_checks = [c for c in checks if c not in _INSPECT_VALID_CHECKS]
    if unknown_checks:
        raise _ToolError(
            "bad_params",
            f"Unknown inspect check(s): {unknown_checks}",
            f"valid checks: {', '.join(_INSPECT_VALID_CHECKS)}",
        )

    raw_dfam = args.get("dfam_params")
    dfam_params = {} if raw_dfam is None else raw_dfam
    if not isinstance(dfam_params, dict):
        raise _ToolError("bad_params", "'dfam_params' must be a JSON object", repr(dfam_params))

    raw_structural = args.get("structural_params")
    structural_params = {} if raw_structural is None else raw_structural
    if not isinstance(structural_params, dict):
        raise _ToolError(
            "bad_params", "'structural_params' must be a JSON object", repr(structural_params)
        )

    assembly_flag = _require_bool(args.get("assembly", False), "'assembly'")
    validated_dfam = _validate_dfam_params(dfam_params)
    validated_structural = _validate_structural_params(structural_params)
    expected_solids = validated_dfam["expected_solids"]
    captured_intent: list[Any] = []
    label, solid, _pieces = _load_target(
        class_path=args.get("class_path"),
        step_path=args.get("step_path"),
        params_obj=args.get("params"),
        assembly=assembly_flag,
        out_intent=captured_intent if "structural" in checks else None,
    )
    intent = captured_intent[0] if captured_intent else None

    from vibe_cading.tools import (
        dfam_check,
        face_catalog,
        hole_finder,
        step_summary,
    )

    result: dict[str, Any] = {
        "tool_contract_version": TOOL_CONTRACT_VERSION,
        "target": label,
    }
    overall_ok = True

    try:
        summary_data = None
        if "summary" in checks or "topology" in checks:
            summary_data = step_summary.summarise_solid(solid, label=label)

        if "topology" in checks:
            n_solids = summary_data["solids"]
            topo_ok = n_solids == expected_solids and n_solids > 0
            result["topology"] = {
                "ok": topo_ok,
                "solids": n_solids,
                "expected_solids": expected_solids,
            }
            if not topo_ok:
                overall_ok = False

        if "summary" in checks:
            result["summary"] = summary_data

        if "holes" in checks:
            result["holes"] = hole_finder.find_cylindrical_features_from_solid(solid)

        if "faces" in checks:
            result["faces"] = face_catalog.catalog_faces_from_solid(solid)

        if "dfam" in checks:
            try:
                dfam_report = dfam_check.run_dfam_check(
                    solid,
                    **validated_dfam,
                )
            except ValueError as exc:
                raise _ToolError("bad_params", f"Invalid dfam_params: {exc}", str(exc)) from exc
            result["dfam"] = dfam_report
            if not dfam_report["ok"]:
                overall_ok = False

        if "structural" in checks:
            from vibe_cading.tools import structural_check

            try:
                structural_report = structural_check.run_structural_check(
                    solid,
                    manufacturing_intent=intent,
                    **validated_structural,
                )
            except ValueError as exc:
                raise _ToolError(
                    "bad_params", f"Invalid structural_params: {exc}", str(exc)
                ) from exc
            result["structural"] = structural_report
            if not structural_report["ok"]:
                overall_ok = False
    except _ToolError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise _ToolError(
            "compile_failed",
            "Inspection failed during execution",
            f"{type(exc).__name__}: {exc}",
        ) from exc

    result["ok"] = overall_ok
    return result


# --------------------------------------------------------------------------
# Tool 6: section_model
# --------------------------------------------------------------------------

SECTION_MODEL_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "class_path": {
            "type": "string",
            "description": "Dotted 'module.ClassName' path (mutually exclusive with step_path).",
        },
        "step_path": {
            "type": "string",
            "description": "Path to a .step / .stp file (mutually exclusive with class_path).",
        },
        "params": {
            "type": "object",
            "description": "Optional constructor kwargs as a JSON object.",
        },
        "axis": {
            "type": "string",
            "enum": ["X", "Y", "Z"],
            "description": "Normal axis of the slice plane(s).",
        },
        "positions": {
            "type": "array",
            "items": {"type": "number"},
            "minItems": 1,
            "description": "Slice coordinate positions along the chosen axis (mm).",
        },
        "include_report": {
            "type": "boolean",
            "default": True,
            "description": "Include per-edge circle/line/ellipse geometry measurements.",
        },
        "return_inline": {
            "type": "boolean",
            "default": False,
            "description": "Opt-in inline SVG text (<= 256 KiB cap per slice).",
        },
    },
    "required": ["axis", "positions"],
    "additionalProperties": False,
}


def section_model(args: dict[str, Any]) -> dict[str, Any]:
    """Slice a model or STEP file at *positions* along *axis* and emit section SVGs."""
    import math

    axis = args.get("axis")
    if axis not in ("X", "Y", "Z"):
        raise _ToolError("bad_params", "'axis' must be 'X', 'Y', or 'Z'", repr(axis))

    positions = args.get("positions")
    if (
        not isinstance(positions, list)
        or not positions
        or any(
            isinstance(p, bool)
            or not isinstance(p, (int, float))
            or not math.isfinite(float(p))
            for p in positions
        )
    ):
        raise _ToolError(
            "bad_params",
            "'positions' must be a non-empty array of finite numbers",
            repr(positions),
        )

    include_report = _require_bool(args.get("include_report", True), "'include_report'")
    return_inline = _require_bool(args.get("return_inline", False), "'return_inline'")

    label, solid, _pieces = _load_target(
        class_path=args.get("class_path"),
        step_path=args.get("step_path"),
        params_obj=args.get("params"),
        assembly=False,
    )

    from vibe_cading.tools import section_slicer

    out_dir = Path(tempfile.mkdtemp(prefix=_TEMP_PREFIX))
    try:
        res = section_slicer.slice_solid(
            solid,
            axis,
            [float(p) for p in positions],
            out_dir,
            label,
            report=include_report,
        )
    except ValueError as exc:
        raise _ToolError("bad_params", f"Invalid section parameter: {exc}", str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise _ToolError(
            "compile_failed",
            "Section slicing failed",
            f"{type(exc).__name__}: {exc}",
        ) from exc

    if return_inline:
        for sl in res["slices"]:
            _attach_inline_svg(sl, Path(sl["svg_path"]))

    return {
        "tool_contract_version": TOOL_CONTRACT_VERSION,
        "axis": res["axis"],
        "slices": res["slices"],
    }


# --------------------------------------------------------------------------
# Tool 7: check_interference
# --------------------------------------------------------------------------

_PART_SPEC_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "class_path": {"type": "string"},
        "step_path": {"type": "string"},
        "params": {"type": "object"},
        "translate": {
            "type": "array",
            "items": {"type": "number"},
            "minItems": 3,
            "maxItems": 3,
        },
        "rotate_xyz": {
            "type": "array",
            "items": {"type": "number"},
            "minItems": 3,
            "maxItems": 3,
        },
    },
    "additionalProperties": False,
}

CHECK_INTERFERENCE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "model_a": _PART_SPEC_SCHEMA,
        "model_b": _PART_SPEC_SCHEMA,
    },
    "required": ["model_a", "model_b"],
    "additionalProperties": False,
}


def _load_transformed_spec(spec: Any, spec_name: str):
    if not isinstance(spec, dict):
        raise _ToolError("bad_params", f"'{spec_name}' must be a JSON object", repr(spec))

    rot = _validate_vec3(spec["rotate_xyz"], f"{spec_name}.rotate_xyz") if spec.get("rotate_xyz") is not None else None
    trans = _validate_vec3(spec["translate"], f"{spec_name}.translate") if spec.get("translate") is not None else None

    _label, solid, _pieces = _load_target(
        class_path=spec.get("class_path"),
        step_path=spec.get("step_path"),
        params_obj=spec.get("params"),
        assembly=False,
    )
    if rot is not None:
        from vibe_cading.tools.step_primitives import rotate_xyz as apply_rotate_xyz

        solid = apply_rotate_xyz(solid, rot)
    if trans is not None:
        solid = solid.translate(trans)
    return solid


def check_interference(args: dict[str, Any]) -> dict[str, Any]:
    """Compute boolean intersection and difference volumes between two parts."""
    if "model_a" not in args or "model_b" not in args:
        raise _ToolError("bad_params", "check_interference requires 'model_a' and 'model_b'")

    solid_a = _load_transformed_spec(args["model_a"], "model_a")
    solid_b = _load_transformed_spec(args["model_b"], "model_b")

    from vibe_cading.tools import boolean_diff

    try:
        metrics = boolean_diff.compare_shapes(solid_a, solid_b)
    except Exception as exc:  # noqa: BLE001
        raise _ToolError(
            "compile_failed",
            "Boolean comparison failed",
            f"{type(exc).__name__}: {exc}",
        ) from exc

    return {
        "tool_contract_version": TOOL_CONTRACT_VERSION,
        "interferes": metrics["intersection_volume_mm3"] > 1e-6,
        **metrics,
    }


# --------------------------------------------------------------------------
# Tool registry — consumed by server.py to register the SDK tools.
# Each entry: (name, handler, schema, one-line description).
# --------------------------------------------------------------------------

# Type alias for a handler: plain dict in, plain dict out (SDK-free).
ToolHandler = Callable[[dict[str, Any]], dict[str, Any]]

TOOLS: tuple[tuple[str, ToolHandler, dict[str, Any], str], ...] = (
    (
        "list_engine_classes",
        list_engine_classes,
        LIST_ENGINE_CLASSES_SCHEMA,
        "List the engine's model classes (from the committed engine_api.json), "
        "with optional module-prefix / name-substring filters.",
    ),
    (
        "query_engine_class",
        query_engine_class,
        QUERY_ENGINE_CLASS_SCHEMA,
        "Return the full record (constructors, doc, result accessor) for one "
        "engine class by fqn or short name.",
    ),
    (
        "get_design_context",
        get_design_context,
        GET_DESIGN_CONTEXT_SCHEMA,
        "Return the live tolerance profile, curated Lego/Technic nominal "
        "constants, and documentation pointers.",
    ),
    (
        "compile_model",
        compile_model,
        COMPILE_MODEL_SCHEMA,
        "Compile a model class locally to STEP/STL/SVG/PNG/sheet artifacts "
        "with geometry summary and optional inline SVG/PNG.",
    ),
    (
        "inspect_model",
        inspect_model,
        INSPECT_MODEL_SCHEMA,
        "Run topology, summary, hole/face cataloging, DfAM-FDM, and opt-in structural "
        "checks on a model class, assembly, or STEP file.",
    ),
    (
        "section_model",
        section_model,
        SECTION_MODEL_SCHEMA,
        "Slice a model or STEP file along X/Y/Z planes and export section SVGs "
        "with optional edge geometry measurements.",
    ),
    (
        "check_interference",
        check_interference,
        CHECK_INTERFERENCE_SCHEMA,
        "Check boolean intersection and volume differences between two parts "
        "with optional pose transforms.",
    ),
    (
        "list_presets",
        list_presets,
        LIST_PRESETS_SCHEMA,
        "List named model presets from public build.toml overlaid by local/presets.toml, "
        "with optional tag, query, source, and backend filters.",
    ),
)
