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

"""Enclosure-mounting hardware — lazy PEP 562 re-exports.

Deferring sibling module imports keeps backend-neutral and ``build123d``
consumers (such as :class:`CableClip`) from eagerly importing ``cadquery``
via CadQuery-backed siblings in this package.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .cable_clip import CableClip
    from .knob import RibbedKnob
    from .pcb_standoff import PcbStandoffs
    from .ventilation import HexVentilationGrille, SlottedVentilationGrille
    from .zip_tie import ZipTieAnchor

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "CableClip": (".cable_clip", "CableClip"),
    "RibbedKnob": (".knob", "RibbedKnob"),
    "PcbStandoffs": (".pcb_standoff", "PcbStandoffs"),
    "HexVentilationGrille": (".ventilation", "HexVentilationGrille"),
    "SlottedVentilationGrille": (".ventilation", "SlottedVentilationGrille"),
    "ZipTieAnchor": (".zip_tie", "ZipTieAnchor"),
}

__all__ = [
    "CableClip",
    "RibbedKnob",
    "PcbStandoffs",
    "HexVentilationGrille",
    "SlottedVentilationGrille",
    "ZipTieAnchor",
]


def __getattr__(name: str):
    if name in _LAZY_EXPORTS:
        module_name, attr_name = _LAZY_EXPORTS[name]
        module = importlib.import_module(module_name, __name__)
        return getattr(module, attr_name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
