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

from vibe_cading.geometry.svg import NAMED_VIEWS

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


_CSS_COLORS: dict[str, str] = {
    "aliceblue": "#f0f8ff", "antiquewhite": "#faebd7", "aqua": "#00ffff",
    "aquamarine": "#7fffd4", "azure": "#f0ffff", "beige": "#f5f5dc",
    "bisque": "#ffe4c4", "black": "#000000", "blanchedalmond": "#ffebcd",
    "blue": "#0000ff", "blueviolet": "#8a2be2", "brown": "#a52a2a",
    "burlywood": "#deb887", "cadetblue": "#5f9ea0", "chartreuse": "#7fff00",
    "chocolate": "#d2691e", "coral": "#ff7f50", "cornflowerblue": "#6495ed",
    "cornsilk": "#fff8dc", "crimson": "#dc143c", "cyan": "#00ffff",
    "darkblue": "#00008b", "darkcyan": "#008b8b", "darkgoldenrod": "#b8860b",
    "darkgray": "#a9a9a9", "darkgreen": "#006400", "darkgrey": "#a9a9a9",
    "darkkhaki": "#bdb76b", "darkmagenta": "#8b008b", "darkolivegreen": "#556b2f",
    "darkorange": "#ff8c00", "darkorchid": "#9932cc", "darkred": "#8b0000",
    "darksalmon": "#e9967a", "darkseagreen": "#8fbc8f", "darkslateblue": "#483d8b",
    "darkslategray": "#2f4f4f", "darkslategrey": "#2f4f4f", "darkturquoise": "#00ced1",
    "darkviolet": "#9400d3", "deeppink": "#ff1493", "deepskyblue": "#00bfff",
    "dimgray": "#696969", "dimgrey": "#696969", "dodgerblue": "#1e90ff",
    "firebrick": "#b22222", "floralwhite": "#fffaf0", "forestgreen": "#228b22",
    "fuchsia": "#ff00ff", "gainsboro": "#dcdcdc", "ghostwhite": "#f8f8ff",
    "gold": "#ffd700", "goldenrod": "#daa520", "gray": "#808080",
    "green": "#008000", "greenyellow": "#adff2f", "grey": "#808080",
    "honeydew": "#f0fff0", "hotpink": "#ff69b4", "indianred": "#cd5c5c",
    "indigo": "#4b0082", "ivory": "#fffff0", "khaki": "#f0e68c",
    "lavender": "#e6e6fa", "lavenderblush": "#fff0f5", "lawngreen": "#7cfc00",
    "lemonchiffon": "#fffacd", "lightblue": "#add8e6", "lightcoral": "#f08080",
    "lightcyan": "#e0ffff", "lightgoldenrodyellow": "#fafad2", "lightgray": "#d3d3d3",
    "lightgreen": "#90ee90", "lightgrey": "#d3d3d3", "lightpink": "#ffb6c1",
    "lightsalmon": "#ffa07a", "lightseagreen": "#20b2aa", "lightskyblue": "#87cefa",
    "lightslategray": "#778899", "lightslategrey": "#778899", "lightsteelblue": "#b0c4de",
    "lightyellow": "#ffffe0", "lime": "#00ff00", "limegreen": "#32cd32",
    "linen": "#faf0e6", "magenta": "#ff00ff", "maroon": "#800000",
    "mediumaquamarine": "#66cdaa", "mediumblue": "#0000cd", "mediumorchid": "#ba55d3",
    "mediumpurple": "#9370db", "mediumseagreen": "#3cb371", "mediumslateblue": "#7b68ee",
    "mediumspringgreen": "#00fa9a", "mediumturquoise": "#48d1cc",
    "mediumvioletred": "#c71585", "midnightblue": "#191970", "mintcream": "#f5fffa",
    "mistyrose": "#ffe4e1", "moccasin": "#ffe4b5", "navajowhite": "#ffdead",
    "navy": "#000080", "oldlace": "#fdf5e6", "olive": "#808000",
    "olivedrab": "#6b8e23", "orange": "#ffa500", "orangered": "#ff4500",
    "orchid": "#da70d6", "palegoldenrod": "#eee8aa", "palegreen": "#98fb98",
    "paleturquoise": "#afeeee", "palevioletred": "#db7093", "papayawhip": "#ffefd5",
    "peachpuff": "#ffdab9", "peru": "#cd853f", "pink": "#ffc0cb",
    "plum": "#dda0dd", "powderblue": "#b0e0e6", "purple": "#800080",
    "rebeccapurple": "#663399", "red": "#ff0000", "rosybrown": "#bc8f8f",
    "royalblue": "#4169e1", "saddlebrown": "#8b4513", "salmon": "#fa8072",
    "sandybrown": "#f4a460", "seagreen": "#2e8b57", "seashell": "#fff5ee",
    "sienna": "#a0522d", "silver": "#c0c0c0", "skyblue": "#87ceeb",
    "slateblue": "#6a5acd", "slategray": "#708090", "slategrey": "#708090",
    "snow": "#fffafa", "springgreen": "#00ff7f", "steelblue": "#4682b4",
    "tan": "#d2b48c", "teal": "#008080", "thistle": "#d8bfd8",
    "tomato": "#ff6347", "turquoise": "#40e0d0", "violet": "#ee82ee",
    "wheat": "#f5deb3", "white": "#ffffff", "whitesmoke": "#f5f5f5",
    "yellow": "#ffff00", "yellowgreen": "#9acd32",
    # Common CAD palette alias used across assemblies.
    "amber": "#f5a333",
}

_WARNED_UNKNOWN_COLORS: set[str] = set()


def _hex_to_rgb(hex_str: str) -> tuple[float, float, float]:
    h = hex_str.lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    return (
        int(h[0:2], 16) / 255.0,
        int(h[2:4], 16) / 255.0,
        int(h[4:6], 16) / 255.0,
    )


def resolve_color(
    color: Any,
    *,
    fallback: str = "royalblue",
) -> tuple[float, float, float]:
    """Convert an RGB tuple, ``#RRGGBB``/``#RGB`` hex, or CSS3 color name to ``(r, g, b)``.

    Single backend-neutral, VTK-free color resolver shared by ``render_png.py``
    and ``render_3d.py``. Emits a one-time ``stderr`` warning on unknown string
    names before falling back to *fallback*.
    """
    if isinstance(color, (tuple, list)) and len(color) == 3:
        vals = [float(c) for c in color]
        if any(v > 1.0 for v in vals):
            vals = [v / 255.0 for v in vals]
        return (
            max(0.0, min(1.0, vals[0])),
            max(0.0, min(1.0, vals[1])),
            max(0.0, min(1.0, vals[2])),
        )
    if isinstance(color, str):
        key = color.strip().lower()
        if key in _CSS_COLORS:
            return _hex_to_rgb(_CSS_COLORS[key])
        if key.startswith("#") and len(key) in (4, 7):
            try:
                return _hex_to_rgb(key)
            except ValueError:
                pass
        if key and key not in _WARNED_UNKNOWN_COLORS:
            _WARNED_UNKNOWN_COLORS.add(key)
            print(
                f"WARNING: unknown color {color!r}; falling back to {fallback!r}.",
                file=sys.stderr,
            )
    return _hex_to_rgb(_CSS_COLORS.get(fallback, "#4169e1"))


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


def load_solid_with_profile_reads(
    dotted: str,
    params: dict[str, Any] | None = None,
    *,
    profile: str | None = None,
    missing: str = "raise",
) -> tuple[Any, Any, list[Any]]:
    """Build ``(instance, solid, observed_profile_reads)`` in one tracked scope."""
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
        solid = resolve_solid(instance, missing=missing)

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
