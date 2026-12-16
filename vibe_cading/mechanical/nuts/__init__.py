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

"""Parametric nut generators and :class:`NutProtocol` (lazy-loaded)."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .metric import MetricHexNut, MetricNylocNut, MetricSquareNut
    from .protocol import NutProtocol
    from .tnut import TNut

_EXPORTS: dict[str, tuple[str, str]] = {
    "NutProtocol": ("vibe_cading.mechanical.nuts.protocol", "NutProtocol"),
    "MetricHexNut": ("vibe_cading.mechanical.nuts.metric", "MetricHexNut"),
    "MetricNylocNut": ("vibe_cading.mechanical.nuts.metric", "MetricNylocNut"),
    "MetricSquareNut": ("vibe_cading.mechanical.nuts.metric", "MetricSquareNut"),
    "TNut": ("vibe_cading.mechanical.nuts.tnut", "TNut"),
}

__all__ = [
    "NutProtocol",
    "MetricHexNut",
    "MetricNylocNut",
    "MetricSquareNut",
    "TNut",
]


def __getattr__(name: str) -> Any:
    if name in _EXPORTS:
        mod_path, attr = _EXPORTS[name]
        val = getattr(importlib.import_module(mod_path), attr)
        globals()[name] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
