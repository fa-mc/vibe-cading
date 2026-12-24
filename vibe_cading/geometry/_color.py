# SPDX-License-Identifier: Apache-2.0

"""Pure-stdlib CSS3/hex/RGB color resolution and default assembly palette.

Strictly zero CAD kernel or mesh library imports (no ``OCP``, ``cadquery``,
``build123d``, ``trimesh``, or ``manifold3d``) so :mod:`vibe_cading.geometry`
and CLI/MCP tools share one canonical color resolver.
"""

from __future__ import annotations

import math
import sys
from typing import Any

DEFAULT_ASSEMBLY_PALETTE: tuple[str, ...] = (
    "royalblue",
    "darkorange",
    "mediumseagreen",
    "goldenrod",
    "mediumpurple",
    "tomato",
    "lightseagreen",
    "orchid",
)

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


def rgb_to_hex(rgb: tuple[float, float, float]) -> str:
    """Format a normalized ``(r, g, b)`` tuple in ``[0.0, 1.0]`` as ``#rrggbb``."""
    r = max(0.0, min(1.0, float(rgb[0])))
    g = max(0.0, min(1.0, float(rgb[1])))
    b = max(0.0, min(1.0, float(rgb[2])))
    return (
        f"#{int(round(r * 255)):02x}"
        f"{int(round(g * 255)):02x}"
        f"{int(round(b * 255)):02x}"
    )


def resolve_color(
    color: Any,
    *,
    fallback: str = "royalblue",
) -> tuple[float, float, float]:
    """Convert an RGB tuple, ``#RRGGBB``/``#RGB`` hex, or CSS3 color name to ``(r, g, b)``.

    Single backend-neutral, VTK-free color resolver shared by
    :class:`~vibe_cading.geometry.Assembly`, ``render_png.py``, ``render_3d.py``,
    and ``design_build.py``. Emits a one-time ``stderr`` warning on unknown
    string names before falling back to *fallback*.
    """
    if isinstance(color, (tuple, list)) and len(color) == 3:
        if any(isinstance(c, bool) for c in color):
            raise ValueError(f"RGB color channels must be numeric, not bool: {color!r}")
        vals = [float(c) for c in color]
        if not all(math.isfinite(v) for v in vals):
            raise ValueError(f"RGB color contains non-finite component(s): {color!r}")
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


__all__ = [
    "DEFAULT_ASSEMBLY_PALETTE",
    "_CSS_COLORS",
    "_WARNED_UNKNOWN_COLORS",
    "_hex_to_rgb",
    "resolve_color",
    "rgb_to_hex",
]
