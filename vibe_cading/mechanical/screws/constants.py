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

"""Pure-data fastener size tables for metric and imperial machine screws.

Imports zero CAD kernels (no ``cadquery``, ``build123d``, or ``OCP``) so
backend-neutral modules such as :mod:`vibe_cading.rc.wheels.hub_interfaces`
and :mod:`vibe_cading.tools.calibrate` can read fastener dimensions without
pulling a geometry kernel into ``sys.modules``.
"""

from __future__ import annotations

METRIC_SIZES: dict[str, dict[str, float | str]] = {
    "M2":   {"drive_size": 1.5, "drive_depth": 1.0, "torx_size": "T6", "major": 2.0, "clearance": 2.2, "tap": 1.6, "flat_head_dia": 3.8,  "flat_head_h": 1.2, "socket_head_dia": 3.8,  "socket_head_h": 2.0, "pan_head_dia": 4.0, "pan_head_h": 1.6},
    "M2.5": {"drive_size": 2.0, "drive_depth": 1.3, "torx_size": "T8", "major": 2.5, "clearance": 2.7, "tap": 2.1, "flat_head_dia": 4.7,  "flat_head_h": 1.5, "socket_head_dia": 4.5,  "socket_head_h": 2.5, "pan_head_dia": 5.0, "pan_head_h": 2.1},
    "M3":   {"drive_size": 2.5, "drive_depth": 1.5, "torx_size": "T10", "major": 3.0, "clearance": 3.2, "tap": 2.5, "flat_head_dia": 5.5,  "flat_head_h": 1.7, "socket_head_dia": 5.5,  "socket_head_h": 3.0, "pan_head_dia": 5.6, "pan_head_h": 2.4},
    "M4":   {"drive_size": 3.0, "drive_depth": 2.0, "torx_size": "T20", "major": 4.0, "clearance": 4.3, "tap": 3.3, "flat_head_dia": 8.4,  "flat_head_h": 2.7, "socket_head_dia": 7.0,  "socket_head_h": 4.0, "pan_head_dia": 8.0, "pan_head_h": 3.1},
    "M5":   {"drive_size": 4.0, "drive_depth": 2.5, "torx_size": "T25", "major": 5.0, "clearance": 5.3, "tap": 4.2, "flat_head_dia": 9.3,  "flat_head_h": 2.7, "socket_head_dia": 8.5,  "socket_head_h": 5.0, "pan_head_dia": 9.5, "pan_head_h": 3.7},
}

IMPERIAL_SIZES: dict[str, dict[str, float]] = {
    "4-40": {"major_dia": 2.845, "socket_head_dia": 5.2, "socket_head_h": 2.8, "flat_head_dia": 5.7, "flat_head_h": 1.7, "pan_head_dia": 5.5, "pan_head_h": 2.0},
    "6-32": {"major_dia": 3.505, "socket_head_dia": 5.7, "socket_head_h": 3.5, "flat_head_dia": 7.1, "flat_head_h": 2.1, "pan_head_dia": 7.0, "pan_head_h": 2.5},
    "8-32": {"major_dia": 4.166, "socket_head_dia": 6.8, "socket_head_h": 4.1, "flat_head_dia": 8.5, "flat_head_h": 2.5, "pan_head_dia": 8.0, "pan_head_h": 3.0},
    "10-24": {"major_dia": 4.826, "socket_head_dia": 7.9, "socket_head_h": 4.8, "flat_head_dia": 9.8, "flat_head_h": 2.9, "pan_head_dia": 9.5, "pan_head_h": 3.4},
    "1/4-20": {"major_dia": 6.350, "socket_head_dia": 9.5, "socket_head_h": 6.3, "flat_head_dia": 13.0, "flat_head_h": 3.9, "pan_head_dia": 12.5, "pan_head_h": 4.4},
}

__all__ = [
    "METRIC_SIZES",
    "IMPERIAL_SIZES",
]
