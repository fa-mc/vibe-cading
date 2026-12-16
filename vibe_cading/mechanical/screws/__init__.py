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

"""Parametric screw generators and :class:`ScrewProtocol` (lazy-loaded)."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .imperial import ImperialMachineScrew
    from .metric import MetricMachineScrew
    from .plastics import PlasticsScrew
    from .protocol import ScrewProtocol
    from .setscrew import SetScrew
    from .wood import WoodScrew

_EXPORTS: dict[str, tuple[str, str]] = {
    "ScrewProtocol": ("vibe_cading.mechanical.screws.protocol", "ScrewProtocol"),
    "MetricMachineScrew": ("vibe_cading.mechanical.screws.metric", "MetricMachineScrew"),
    "WoodScrew": ("vibe_cading.mechanical.screws.wood", "WoodScrew"),
    "PlasticsScrew": ("vibe_cading.mechanical.screws.plastics", "PlasticsScrew"),
    "SetScrew": ("vibe_cading.mechanical.screws.setscrew", "SetScrew"),
    "ImperialMachineScrew": ("vibe_cading.mechanical.screws.imperial", "ImperialMachineScrew"),
}

__all__ = [
    "ScrewProtocol",
    "MetricMachineScrew",
    "WoodScrew",
    "PlasticsScrew",
    "SetScrew",
    "ImperialMachineScrew",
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
