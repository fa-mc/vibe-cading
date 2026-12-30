# SPDX-License-Identifier: Apache-2.0

"""Pure-data fastener size tables for metric and imperial machine screws.

Imports zero CAD kernels (no ``cadquery``, ``build123d``, or ``OCP``) so
backend-neutral modules such as :mod:`vibe_cading.rc.wheels.hub_interfaces`
and :mod:`vibe_cading.tools.calibrate` can read fastener dimensions without
pulling a geometry kernel into ``sys.modules``.
"""

from __future__ import annotations

METRIC_SIZES: dict[str, dict[str, float | str]] = {
    "M2":   {"pitch": 0.4,  "drive_size": 1.5,  "drive_depth": 1.0, "flat_drive_size": 1.25, "flat_drive_depth": 0.8, "torx_size": "T6",  "major": 2.0,  "clearance": 2.2,  "tap": 1.6,  "flat_head_dia": 3.8,  "flat_head_h": 1.2, "socket_head_dia": 3.8,  "socket_head_h": 2.0,  "pan_head_dia": 4.0,  "pan_head_h": 1.6},
    "M2.5": {"pitch": 0.45, "drive_size": 2.0,  "drive_depth": 1.3, "flat_drive_size": 1.5,  "flat_drive_depth": 1.0, "torx_size": "T8",  "major": 2.5,  "clearance": 2.7,  "tap": 2.1,  "flat_head_dia": 4.7,  "flat_head_h": 1.5, "socket_head_dia": 4.5,  "socket_head_h": 2.5,  "pan_head_dia": 5.0,  "pan_head_h": 2.1},
    "M3":   {"pitch": 0.5,  "drive_size": 2.5,  "drive_depth": 1.5, "flat_drive_size": 2.0,  "flat_drive_depth": 1.1, "torx_size": "T10", "major": 3.0,  "clearance": 3.2,  "tap": 2.5,  "flat_head_dia": 5.5,  "flat_head_h": 1.7, "socket_head_dia": 5.5,  "socket_head_h": 3.0,  "pan_head_dia": 5.6,  "pan_head_h": 2.4},
    "M4":   {"pitch": 0.7,  "drive_size": 3.0,  "drive_depth": 2.0, "torx_size": "T20", "major": 4.0,  "clearance": 4.3,  "tap": 3.3,  "flat_head_dia": 8.4,  "flat_head_h": 2.7, "socket_head_dia": 7.0,  "socket_head_h": 4.0,  "pan_head_dia": 8.0,  "pan_head_h": 3.1},
    "M5":   {"pitch": 0.8,  "drive_size": 4.0,  "drive_depth": 2.5, "flat_drive_size": 3.0,  "flat_drive_depth": 1.9, "torx_size": "T25", "major": 5.0,  "clearance": 5.3,  "tap": 4.2,  "flat_head_dia": 9.3,  "flat_head_h": 2.7, "socket_head_dia": 8.5,  "socket_head_h": 5.0,  "pan_head_dia": 9.5,  "pan_head_h": 3.7},
    "M6":   {"pitch": 1.0,  "drive_size": 5.0,  "drive_depth": 3.0, "flat_drive_size": 4.0,  "flat_drive_depth": 2.5, "torx_size": "T30", "major": 6.0,  "clearance": 6.6,  "tap": 5.0,  "flat_head_dia": 12.0, "flat_head_h": 3.3, "socket_head_dia": 10.0, "socket_head_h": 6.0,  "pan_head_dia": 12.0, "pan_head_h": 4.6},
    "M8":   {"pitch": 1.25, "drive_size": 6.0,  "drive_depth": 4.0, "flat_drive_size": 5.0,  "flat_drive_depth": 3.5, "torx_size": "T40", "major": 8.0,  "clearance": 9.0,  "tap": 6.8,  "flat_head_dia": 16.0, "flat_head_h": 4.4, "socket_head_dia": 13.0, "socket_head_h": 8.0,  "pan_head_dia": 16.0, "pan_head_h": 6.0},
    "M10":  {"pitch": 1.5,  "drive_size": 8.0,  "drive_depth": 5.0, "flat_drive_size": 6.0,  "flat_drive_depth": 4.4, "torx_size": "T50", "major": 10.0, "clearance": 11.0, "tap": 8.5,  "flat_head_dia": 20.0, "flat_head_h": 5.5, "socket_head_dia": 16.0, "socket_head_h": 10.0, "pan_head_dia": 20.0, "pan_head_h": 7.5},
    "M12":  {"pitch": 1.75, "drive_size": 10.0, "drive_depth": 6.0, "flat_drive_size": 8.0,  "flat_drive_depth": 4.6, "torx_size": "T55", "major": 12.0, "clearance": 13.5, "tap": 10.2, "flat_head_dia": 24.0, "flat_head_h": 6.5, "socket_head_dia": 18.0, "socket_head_h": 12.0, "pan_head_dia": 24.0, "pan_head_h": 8.5},
}

IMPERIAL_SIZES: dict[str, dict[str, float]] = {
    "4-40":    {"major_dia": 2.845,  "pitch": 25.4 / 40.0, "socket_head_dia": 5.2,  "socket_head_h": 2.8, "flat_head_dia": 5.7,  "flat_head_h": 1.7,  "pan_head_dia": 5.5,  "pan_head_h": 2.0},
    "6-32":    {"major_dia": 3.505,  "pitch": 25.4 / 32.0, "socket_head_dia": 5.7,  "socket_head_h": 3.5, "flat_head_dia": 7.1,  "flat_head_h": 2.1,  "pan_head_dia": 7.0,  "pan_head_h": 2.5},
    "8-32":    {"major_dia": 4.166,  "pitch": 25.4 / 32.0, "socket_head_dia": 6.8,  "socket_head_h": 4.1, "flat_head_dia": 8.5,  "flat_head_h": 2.5,  "pan_head_dia": 8.0,  "pan_head_h": 3.0},
    "10-24":   {"major_dia": 4.826,  "pitch": 25.4 / 24.0, "socket_head_dia": 7.9,  "socket_head_h": 4.8, "flat_head_dia": 9.8,  "flat_head_h": 2.9,  "pan_head_dia": 9.5,  "pan_head_h": 3.4},
    "1/4-20":  {"major_dia": 6.350,  "pitch": 25.4 / 20.0, "socket_head_dia": 9.5,  "socket_head_h": 6.3, "flat_head_dia": 13.0, "flat_head_h": 3.9,  "pan_head_dia": 12.5, "pan_head_h": 4.4},
    "5/16-18": {"major_dia": 7.9375, "pitch": 25.4 / 18.0, "socket_head_dia": 11.9, "socket_head_h": 7.9, "flat_head_dia": 16.0, "flat_head_h": 4.64, "pan_head_dia": 15.6, "pan_head_h": 5.5},
    "3/8-16":  {"major_dia": 9.525,  "pitch": 25.4 / 16.0, "socket_head_dia": 14.3, "socket_head_h": 9.5, "flat_head_dia": 19.1, "flat_head_h": 5.51, "pan_head_dia": 18.6, "pan_head_h": 6.5},
}

__all__ = [
    "METRIC_SIZES",
    "IMPERIAL_SIZES",
]
