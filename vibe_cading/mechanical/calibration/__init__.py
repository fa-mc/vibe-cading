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

"""Printable calibration gauges for the active print-tolerance profile.

This sub-package collects sweep gauges consumed by ``vibe_cading/tools/calibrate.py``:
single-anchor gauges (``MThreeClearanceGauge``, ``MThreeNutPocketGauge`` — each
exposing ``.solid`` and a public swept-dimension tuple per FR11) and the
multi-row all-in-one ``ProfileCalibrationGauge`` (whose multi-band layout is
structurally distinct from single-row gauges, so a shared ``_SweepGaugeBase``
remains deferred per design brief R7).

Lazy PEP 562 re-exports keep package import backend-neutral until a concrete
gauge class is accessed.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from vibe_cading.mechanical.calibration.m3_clearance_gauge import (
        MThreeClearanceGauge,
    )
    from vibe_cading.mechanical.calibration.m3_nut_pocket_gauge import (
        MThreeNutPocketGauge,
    )
    from vibe_cading.mechanical.calibration.profile_calibration_gauge import (
        ProfileCalibrationGauge,
    )

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "MThreeClearanceGauge": (".m3_clearance_gauge", "MThreeClearanceGauge"),
    "MThreeNutPocketGauge": (".m3_nut_pocket_gauge", "MThreeNutPocketGauge"),
    "ProfileCalibrationGauge": (
        ".profile_calibration_gauge",
        "ProfileCalibrationGauge",
    ),
}

__all__ = [
    "MThreeClearanceGauge",
    "MThreeNutPocketGauge",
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
