# SPDX-License-Identifier: Apache-2.0

"""Composable printable calibration gauges for ``ToleranceProfile``.

Ships standalone, profile-independent gauge strips (:class:`M3FitGauge`,
:class:`TechnicAxleFitGauge`) and :class:`ProfileCalibrationGauge`, which fuses
any selection of individual gauges into a single monolithic ``Z = 0`` block.

Lazy PEP 562 re-exports keep package import backend-neutral until a concrete
gauge class is accessed.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from vibe_cading.mechanical.calibration.m3_fit_gauge import M3FitGauge
    from vibe_cading.mechanical.calibration.profile_calibration_gauge import (
        ProfileCalibrationGauge,
    )
    from vibe_cading.mechanical.calibration.technic_axle_fit_gauge import (
        TechnicAxleFitGauge,
    )

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "M3FitGauge": (".m3_fit_gauge", "M3FitGauge"),
    "TechnicAxleFitGauge": (".technic_axle_fit_gauge", "TechnicAxleFitGauge"),
    "ProfileCalibrationGauge": (
        ".profile_calibration_gauge",
        "ProfileCalibrationGauge",
    ),
}

__all__ = [
    "M3FitGauge",
    "TechnicAxleFitGauge",
    "ProfileCalibrationGauge",
]


def __getattr__(name: str):
    if name in _LAZY_EXPORTS:
        module_name, attr_name = _LAZY_EXPORTS[name]
        module = importlib.import_module(module_name, __name__)
        return getattr(module, attr_name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
