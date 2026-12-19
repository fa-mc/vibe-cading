# SPDX-License-Identifier: Apache-2.0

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
