# SPDX-License-Identifier: Apache-2.0

"""Shared backend-neutral model-class loader for vibe-cading CLI & MCP tools.

Concentrates dotted-path class resolution, ``--params key=value`` casting,
``sys.path`` setup, assembly loading, and :class:`Solid` normalization while
remaining stdlib-only at module load time (importing zero ``cadquery``,
``build123d``, or ``OCP`` packages until geometry is instantiated).
"""

from __future__ import annotations

import importlib
import inspect
import sys
from pathlib import Path
from typing import Any

from vibe_cading.geometry._color import (  # noqa: F401
    _CSS_COLORS,
    _WARNED_UNKNOWN_COLORS,
    _hex_to_rgb,
    resolve_color,
)
from vibe_cading.geometry.svg import NAMED_VIEWS

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def expand_views(
    views: list[str] | None,
    default: list[str],
) -> list[str]:
    """Expand ``['all']`` and validate view names against ``NAMED_VIEWS``."""
    requested = list(views) if views else list(default)
    if requested == ["all"]:
        requested = list(NAMED_VIEWS.keys())
    unknown = [v for v in requested if v not in NAMED_VIEWS]
    if unknown:
        raise ValueError(
            f"Unknown view(s): {unknown}.  "
            f"Available: {list(NAMED_VIEWS.keys())}"
        )
    return requested


def ensure_models_on_path() -> None:
    """Insert ``REPO_ROOT`` at ``sys.path[0]`` if not already present."""
    repo_str = str(REPO_ROOT)
    if repo_str not in sys.path:
        sys.path.insert(0, repo_str)


def parse_params(raw: list[str]) -> dict[str, Any]:
    """Parse ``['k=v', 'k2=v2']`` into ``{'k': v, 'k2': v2}``.

    Each value is auto-cast in the order int → float → bool
    (``'true'`` / ``'false'``, case-insensitive) → str.
    """
    result: dict[str, Any] = {}
    for item in raw:
        if "=" not in item:
            raise ValueError(
                f"--params entries must be key=value, got: {item!r}"
            )
        k, v = item.split("=", 1)
        k = k.strip()
        v = v.strip()
        try:
            cast: Any = int(v)
        except ValueError:
            try:
                cast = float(v)
            except ValueError:
                low = v.lower()
                if low == "true":
                    cast = True
                elif low == "false":
                    cast = False
                else:
                    cast = v
        result[k] = cast
    return result


def load_class(dotted: str) -> type:
    """Resolve ``'module.path.ClassName'`` to a class object."""
    if "." not in dotted:
        raise ValueError(
            f"load_class() expects a 'module.ClassName' path, got: {dotted!r}"
        )
    ensure_models_on_path()
    module_path, class_name = dotted.rsplit(".", 1)
    try:
        module = importlib.import_module(module_path)
    except ModuleNotFoundError as exc:
        raise ModuleNotFoundError(
            f"Could not import module for {dotted!r}: {exc}"
        ) from exc
    if not hasattr(module, class_name):
        raise AttributeError(
            f"Module {module_path!r} has no attribute {class_name!r} "
            f"(while resolving {dotted!r})"
        )
    return getattr(module, class_name)


def _apply_profile_override_to_params(
    cls: type,
    params: dict[str, Any],
    active_prof: Any,
) -> dict[str, Any]:
    """Forward *active_prof* into constructors accepting a ``profile`` or ``material`` kwarg.

    Passing *active_prof* directly when absent from *params* keeps lazy-resolving
    models (which store ``self._profile = profile`` and resolve later on
    ``.tolerance`` / ``.to_cutter()``) and literal-default models (e.g.
    ``Arrma223sEscMount(material="petg")``) consistent with ``track_profile_reads``.
    """
    if "profile" in params or "material" in params:
        return params
    try:
        sig = inspect.signature(cls.__init__)
    except (TypeError, ValueError):
        return params
    for key in ("profile", "material"):
        param = sig.parameters.get(key)
        if param is not None and param.kind in (
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        ):
            updated = dict(params)
            updated[key] = active_prof
            return updated
    return params


def instantiate(
    dotted: str,
    params: dict[str, Any] | None = None,
    *,
    profile: str | None = None,
) -> Any:
    """Load the class at *dotted* and call ``cls(**(params or {}))``."""
    cls = load_class(dotted)
    call_params = dict(params or {})
    if profile is None:
        return cls(**call_params)
    from vibe_cading.print_settings import get_profile, track_profile_reads

    active_prof = get_profile(profile, strict=True)
    call_params = _apply_profile_override_to_params(cls, call_params, active_prof)
    with track_profile_reads(default_profile=active_prof):
        return cls(**call_params)


def resolve_solid(instance: Any, *, missing: str = "raise") -> Any:
    """Return a :class:`Solid` from an assembly instance or ``instance.solid``, or fall back per *missing*.

    Parameters
    ----------
    instance:
        The object returned by ``instantiate``.
    missing:
        Policy for instances that expose neither an assembly contract nor a
        ``.solid`` attribute:

        - ``'raise'`` *(default)* — raise ``ValueError``.
        - ``'instance'`` — return *instance* unchanged.
        - ``'none'`` — return ``None``.
    """
    from vibe_cading.geometry.assembly import as_assembly

    asm = as_assembly(instance)
    if asm is not None:
        return asm.solid
    if hasattr(instance, "solid"):
        from vibe_cading.geometry import Solid

        val = instance.solid
        if not isinstance(val, Solid):
            raise TypeError(
                f"Expected {type(instance).__name__}.solid to be a Solid, "
                f"got {type(val).__name__}"
            )
        return val
    if missing == "raise":
        raise ValueError(
            f"Instance of {type(instance).__name__!r} has no '.solid' attribute"
        )
    if missing == "instance":
        return instance
    if missing == "none":
        return None
    raise ValueError(
        f"resolve_solid: unknown missing policy {missing!r} "
        "(expected 'raise', 'instance', or 'none')"
    )


def _dedupe_profile_reads(observed_reads: list[Any], injected_prof: Any | None) -> list[Any]:
    reads: list[Any] = []
    seen_keys: set[tuple[Any, ...]] = set()
    for p in observed_reads:
        free = getattr(p, "free", None)
        slip = getattr(p, "slip", None)
        press = getattr(p, "press", None)
        key = (
            getattr(p, "name", None),
            getattr(free, "radial", None),
            getattr(free, "axial", None),
            getattr(free, "slot", None),
            getattr(slip, "radial", None),
            getattr(slip, "axial", None),
            getattr(slip, "slot", None),
            getattr(press, "radial", None),
            getattr(press, "axial", None),
            getattr(press, "slot", None),
        )
        if key not in seen_keys:
            seen_keys.add(key)
            reads.append(p)
    if not reads and injected_prof is not None:
        reads.append(injected_prof)
    return reads


def load_model_with_profile_reads(
    dotted: str,
    params: dict[str, Any] | None = None,
    *,
    profile: str | None = None,
    assembly_name: str | None = None,
    missing: str = "raise",
) -> tuple[Any, Any, Any | None, list[Any]]:
    """Build ``(instance, solid, assembly_or_none, observed_profile_reads)`` in one tracked scope.

    When *instance* satisfies the assembly contract (:func:`as_assembly`), it is
    evaluated **once** inside ``track_profile_reads()`` and ``solid`` is derived
    directly from ``assembly.solid`` so CLI exporters never drift between
    ``.solid`` and ``.to_assembly()``.
    """
    from vibe_cading.geometry.assembly import as_assembly
    from vibe_cading.print_settings import get_profile, track_profile_reads

    cls = load_class(dotted)
    raw_params = dict(params or {})
    injected_prof: Any = None
    default_prof: Any = None
    if profile is not None:
        default_prof = get_profile(profile, strict=True)
        call_params = _apply_profile_override_to_params(cls, raw_params, default_prof)
        if call_params is not raw_params:
            injected_prof = default_prof
    else:
        call_params = raw_params

    with track_profile_reads(default_profile=default_prof) as observed_reads:
        instance = cls(**call_params)
        asm = as_assembly(instance, name=assembly_name)
        if asm is not None:
            solid = asm.solid
        else:
            solid = resolve_solid(instance, missing=missing)

    reads = _dedupe_profile_reads(observed_reads, injected_prof)
    return instance, solid, asm, reads


def load_solid_with_profile_reads(
    dotted: str,
    params: dict[str, Any] | None = None,
    *,
    profile: str | None = None,
    missing: str = "raise",
) -> tuple[Any, Any, list[Any]]:
    """Build ``(instance, solid, observed_profile_reads)`` in one tracked scope."""
    instance, solid, _asm, reads = load_model_with_profile_reads(
        dotted,
        params,
        profile=profile,
        missing=missing,
    )
    return instance, solid, reads


def load_solid(
    dotted: str,
    params: dict[str, Any] | None = None,
    *,
    profile: str | None = None,
    missing: str = "raise",
) -> tuple[Any, Any]:
    """Convenience: ``instantiate(...)`` + ``resolve_solid(...)``."""
    if profile is None:
        # Preserve any ambient outer track_profile_reads() scope when no override is requested.
        instance = instantiate(dotted, params)
        solid = resolve_solid(instance, missing=missing)
        return instance, solid

    instance, solid, _reads = load_solid_with_profile_reads(
        dotted,
        params,
        profile=profile,
        missing=missing,
    )
    return instance, solid


def _validate_pieces(
    raw_pieces: list[Any],
    source_label: str,
) -> list[tuple[Any, str, Any]]:
    """Validate and normalize ``[(Solid, name, color), ...]`` tuples."""
    from vibe_cading.geometry import Solid

    if not raw_pieces:
        raise ValueError(f"{source_label} returned no pieces")
    out: list[tuple[Any, str, Any]] = []
    for idx, item in enumerate(raw_pieces):
        if not (isinstance(item, (tuple, list)) and len(item) == 3):
            raise ValueError(
                f"{source_label}[{idx}] must be (solid, name, color), "
                f"got {item!r}"
            )
        solid, name, color = item
        if not isinstance(solid, Solid):
            raise TypeError(
                f"{source_label}[{idx}][0] must be a Solid, "
                f"got {type(solid).__name__}"
            )
        norm_color: Any = (
            tuple(float(c) for c in color)
            if isinstance(color, (tuple, list)) and len(color) == 3
            else str(color)
        )
        out.append((solid, str(name), norm_color))
    return out


def load_assembly(
    module_path: str,
    params: dict[str, Any] | None = None,
) -> list[tuple[Any, str, Any]]:
    """Import an assembly module and call its top-level ``assemble()`` function.

    Returns a non-empty list of ``(Solid, name, color)`` tuples, preserving
    both string color names and RGB 3-tuples.
    """
    ensure_models_on_path()
    mod = importlib.import_module(module_path)
    assemble_fn = getattr(mod, "assemble", None)
    if not callable(assemble_fn):
        raise AttributeError(
            f"Assembly module {module_path!r} does not define a callable assemble()"
        )
    return _validate_pieces(
        list(assemble_fn(**(params or {}))), f"{module_path}.assemble()"
    )


def load_demo(
    dotted: str,
    params: dict[str, Any] | None = None,
) -> list[tuple[Any, str, Any]]:
    """Load *dotted* class and call its ``demo(**params)`` classmethod.

    Returns a non-empty list of ``(Solid, name, color)`` tuples, validating
    that every geometry element is a :class:`Solid`.
    """
    cls = load_class(dotted)
    demo_fn = getattr(cls, "demo", None)
    if not callable(demo_fn):
        raise AttributeError(
            f"Class {dotted!r} does not define a callable demo() classmethod"
        )
    return _validate_pieces(
        list(demo_fn(**(params or {}))), f"{dotted}.demo()"
    )


def explode_pieces(
    pieces: list[tuple[Any, str, Any]],
    explode: str,
) -> list[tuple[Any, str, Any]]:
    """Translate piece ``i`` by ``i * mm`` along ``AXIS`` from ``'AXIS=MM'``."""
    from vibe_cading.geometry import Solid

    if "=" not in explode:
        raise ValueError(
            f"--explode must be AXIS=MM (e.g. Z=20), got {explode!r}"
        )
    axis_str, step_str = explode.split("=", 1)
    axis = axis_str.strip().upper()
    if axis not in ("X", "Y", "Z"):
        raise ValueError(
            f"--explode axis must be X, Y, or Z, got {axis_str!r}"
        )
    step = float(step_str.strip())

    out: list[tuple[Any, str, Any]] = []
    for idx, (piece, name, color) in enumerate(pieces):
        if not isinstance(piece, Solid):
            raise TypeError(
                f"explode_pieces[{idx}] expected Solid, got {type(piece).__name__}"
            )
        offset = idx * step
        vec = (
            offset if axis == "X" else 0.0,
            offset if axis == "Y" else 0.0,
            offset if axis == "Z" else 0.0,
        )
        moved = piece.translate(vec) if offset != 0.0 else piece
        out.append((moved, name, color))
    return out


def load_target_pieces(
    target: str,
    params: dict[str, Any] | None = None,
    *,
    assembly: bool = False,
    demo: bool = False,
    explode: str | None = None,
) -> tuple[str, list[tuple[Any, str, Any]]]:
    """Load a STEP file, assembly module, class demo, or model class as labeled :class:`Solid` pieces."""
    from vibe_cading.geometry import Solid

    if assembly and demo:
        raise ValueError("Cannot pass both assembly=True and demo=True")

    if target.lower().endswith((".step", ".stp")):
        from vibe_cading.tools.step_primitives import load_step

        loaded = load_step(target)
        label = Path(target).stem
        pieces: list[tuple[Any, str, Any]] = [(loaded.solid, label, "royalblue")]
        if explode:
            solids = loaded.solid.solids()
            if len(solids) > 1:
                pieces = [
                    (s, f"{label}_{i}", "royalblue")
                    for i, s in enumerate(solids)
                ]
            pieces = explode_pieces(pieces, explode)
        return label, pieces

    if assembly:
        label = target.rsplit(".", 1)[-1]
        pieces = load_assembly(target, params)
        if explode:
            pieces = explode_pieces(pieces, explode)
        return label, pieces

    if demo:
        label = target.rsplit(".", 1)[-1]
        pieces = load_demo(target, params)
        if explode:
            pieces = explode_pieces(pieces, explode)
        return label, pieces

    from vibe_cading.geometry.assembly import as_assembly

    label = target.rsplit(".", 1)[-1]
    inst = instantiate(target, params)
    asm = as_assembly(inst, name=label)
    if asm is not None:
        pieces = _validate_pieces(
            asm.assembly_pieces(), f"{target}.assembly_pieces()"
        )
        if explode:
            pieces = explode_pieces(pieces, explode)
        return label, pieces

    raw = resolve_solid(inst, missing="instance")
    if not isinstance(raw, Solid):
        raise ValueError(
            f"Instance of {label!r} has no '.solid' property and is not a Solid"
        )
    solid = raw

    pieces = [(solid, label, "royalblue")]
    if explode:
        solids = solid.solids()
        if len(solids) > 1:
            pieces = [
                (s, f"{label}_{i}", "royalblue")
                for i, s in enumerate(solids)
            ]
        pieces = explode_pieces(pieces, explode)
    return label, pieces


def pieces_to_solid(pieces: list[tuple[Any, str, Any]]) -> Any:
    """Combine a list of ``(solid, name, color)`` pieces into one :class:`Solid`."""
    from vibe_cading.geometry import Solid

    solids: list[Solid] = []
    for idx, (item, _name, _color) in enumerate(pieces):
        if not isinstance(item, Solid):
            raise TypeError(
                f"pieces_to_solid[{idx}] expected Solid, got {type(item).__name__}"
            )
        solids.append(item)
    if len(solids) == 1:
        return solids[0]
    return Solid.compound(solids)


# Backwards-compatibility alias for pre-Solid callers.
pieces_to_workplane = pieces_to_solid


def export_pieces_step(
    pieces: list[tuple[Any, str, Any]],
    path: str | Path,
) -> Path:
    """Export one or more labeled :class:`Solid` pieces as a STEP compound."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    return pieces_to_solid(pieces).export_step(out)


def load_target_solid(
    target: str,
    params: dict[str, Any] | None = None,
    *,
    assembly: bool = False,
    demo: bool = False,
    explode: str | None = None,
) -> tuple[str, Any]:
    """Load a STEP file, assembly module, class demo, or model class into one :class:`Solid`."""
    label, pieces = load_target_pieces(
        target, params, assembly=assembly, demo=demo, explode=explode
    )
    return label, pieces_to_solid(pieces)
