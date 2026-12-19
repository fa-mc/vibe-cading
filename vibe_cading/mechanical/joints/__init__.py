# SPDX-License-Identifier: Apache-2.0

"""Parametric printed-in-place joints and :class:`JointProtocol` (lazy-loaded)."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .dovetail import DovetailJoint
    from .protocol import JointProtocol
    from .snap_fit import CantileverSnapFit

_EXPORTS: dict[str, tuple[str, str]] = {
    "JointProtocol": ("vibe_cading.mechanical.joints.protocol", "JointProtocol"),
    "DovetailJoint": ("vibe_cading.mechanical.joints.dovetail", "DovetailJoint"),
    "CantileverSnapFit": ("vibe_cading.mechanical.joints.snap_fit", "CantileverSnapFit"),
}

__all__ = [
    "JointProtocol",
    "DovetailJoint",
    "CantileverSnapFit",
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
