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

"""Shared backend-neutral model-class loader for vibe-cading CLI & MCP tools.

Concentrates dotted-path class resolution, ``--params key=value`` casting,
``sys.path`` setup, assembly loading, and :class:`Solid` normalization while
remaining stdlib-only at module load time (importing zero ``cadquery``,
``build123d``, or ``OCP`` packages until geometry is instantiated).
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Any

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


def instantiate(dotted: str, params: dict[str, Any] | None = None) -> Any:
    """Load the class at *dotted* and call ``cls(**(params or {}))``."""
    cls = load_class(dotted)
    return cls(**(params or {}))


def resolve_solid(instance: Any, *, missing: str = "raise") -> Any:
    """Return ``instance.solid`` (strictly :class:`Solid`), or fall back per *missing*.

    Parameters
    ----------
    instance:
        The object returned by ``instantiate``.
    missing:
        Policy for instances that lack a ``.solid`` attribute:

        - ``'raise'`` *(default)* — raise ``ValueError``.
        - ``'instance'`` — return *instance* unchanged.
        - ``'none'`` — return ``None``.
    """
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


def load_solid(
    dotted: str,
    params: dict[str, Any] | None = None,
    *,
    missing: str = "raise",
) -> tuple[Any, Any]:
    """Convenience: ``instantiate(...)`` + ``resolve_solid(...)``."""
    instance = instantiate(dotted, params)
    solid = resolve_solid(instance, missing=missing)
    return instance, solid


def load_assembly(
    module_path: str,
    params: dict[str, Any] | None = None,
) -> list[tuple[Any, str, Any]]:
    """Import an assembly module and call its top-level ``assemble()`` function.

    Returns a non-empty list of ``(Solid, name, color)`` tuples, preserving
    both string color names and RGB 3-tuples.
    """
    from vibe_cading.geometry import Solid

    ensure_models_on_path()
    mod = importlib.import_module(module_path)
    assemble_fn = getattr(mod, "assemble", None)
    if not callable(assemble_fn):
        raise AttributeError(
            f"Assembly module {module_path!r} does not define a callable assemble()"
        )
    pieces = list(assemble_fn(**(params or {})))
    if not pieces:
        raise ValueError(f"{module_path}.assemble() returned no pieces")
    out: list[tuple[Any, str, Any]] = []
    for idx, item in enumerate(pieces):
        if not (isinstance(item, (tuple, list)) and len(item) == 3):
            raise ValueError(
                f"{module_path}.assemble()[{idx}] must be (solid, name, color), "
                f"got {item!r}"
            )
        solid, name, color = item
        if not isinstance(solid, Solid):
            raise TypeError(
                f"{module_path}.assemble()[{idx}][0] must be a Solid, "
                f"got {type(solid).__name__}"
            )
        norm_color: Any = (
            tuple(float(c) for c in color)
            if isinstance(color, (tuple, list)) and len(color) == 3
            else str(color)
        )
        out.append((solid, str(name), norm_color))
    return out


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
    explode: str | None = None,
) -> tuple[str, list[tuple[Any, str, Any]]]:
    """Load a STEP file, assembly module, or model class as labeled :class:`Solid` pieces."""
    from vibe_cading.geometry import Solid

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

    label = target.rsplit(".", 1)[-1]
    _, raw = load_solid(target, params, missing="instance")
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


def load_target_solid(
    target: str,
    params: dict[str, Any] | None = None,
    *,
    assembly: bool = False,
    explode: str | None = None,
) -> tuple[str, Any]:
    """Load a STEP file, assembly module, or model class into one :class:`Solid`."""
    label, pieces = load_target_pieces(
        target, params, assembly=assembly, explode=explode
    )
    return label, pieces_to_solid(pieces)
