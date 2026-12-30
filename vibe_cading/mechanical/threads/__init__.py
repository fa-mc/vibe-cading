# SPDX-License-Identifier: Apache-2.0

"""Native 3D helical screw-thread package (lazy-loaded).

Provides kernel-free thread profile specifications and nominal standard tables
(:class:`ThreadSpec`, :data:`ISO_METRIC_THREADS`, :data:`UTS_THREADS`) plus the
native ``build123d`` / OCCT 3D helical thread generator (:class:`ScrewThread`).
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .spec import ISO_METRIC_THREADS, UTS_THREADS, ThreadSpec
    from .thread import ScrewThread

_EXPORTS: dict[str, tuple[str, str]] = {
    "ISO_METRIC_THREADS": ("vibe_cading.mechanical.threads.spec", "ISO_METRIC_THREADS"),
    "UTS_THREADS": ("vibe_cading.mechanical.threads.spec", "UTS_THREADS"),
    "ThreadSpec": ("vibe_cading.mechanical.threads.spec", "ThreadSpec"),
    "ScrewThread": ("vibe_cading.mechanical.threads.thread", "ScrewThread"),
}

__all__ = [
    "ISO_METRIC_THREADS",
    "UTS_THREADS",
    "ThreadSpec",
    "ScrewThread",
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
