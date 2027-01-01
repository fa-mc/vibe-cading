# SPDX-License-Identifier: Apache-2.0

"""Enclosure-mounting hardware — lazy PEP 562 re-exports.

Deferring sibling module imports keeps package import free of CAD kernels
until a concrete model class is accessed.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .cable_clip import CableClip
    from .electronics_enclosure import ElectronicsEnclosure
    from .gridfinity_bin import GridfinityBin
    from .hinged_storage_box import HingedStorageBox
    from .knob import RibbedKnob
    from .pcb_standoff import PcbStandoffs
    from .threaded_container import ThreadedContainer
    from .ventilation import HexVentilationGrille, SlottedVentilationGrille
    from .zip_tie import ZipTieAnchor

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "CableClip": (".cable_clip", "CableClip"),
    "ElectronicsEnclosure": (".electronics_enclosure", "ElectronicsEnclosure"),
    "GridfinityBin": (".gridfinity_bin", "GridfinityBin"),
    "HingedStorageBox": (".hinged_storage_box", "HingedStorageBox"),
    "RibbedKnob": (".knob", "RibbedKnob"),
    "PcbStandoffs": (".pcb_standoff", "PcbStandoffs"),
    "ThreadedContainer": (".threaded_container", "ThreadedContainer"),
    "HexVentilationGrille": (".ventilation", "HexVentilationGrille"),
    "SlottedVentilationGrille": (".ventilation", "SlottedVentilationGrille"),
    "ZipTieAnchor": (".zip_tie", "ZipTieAnchor"),
}

__all__ = [
    "CableClip",
    "ElectronicsEnclosure",
    "GridfinityBin",
    "HingedStorageBox",
    "RibbedKnob",
    "PcbStandoffs",
    "ThreadedContainer",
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
