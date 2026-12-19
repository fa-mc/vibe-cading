# SPDX-License-Identifier: Apache-2.0

"""Pure-Python axis-aligned bounding box for :class:`vibe_cading.geometry.Solid`."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class BBox:
    """Axis-aligned 3D bounding box in millimetres (zero OCCT references)."""

    xmin: float
    ymin: float
    zmin: float
    xmax: float
    ymax: float
    zmax: float

    @property
    def xlen(self) -> float:
        return self.xmax - self.xmin

    @property
    def ylen(self) -> float:
        return self.ymax - self.ymin

    @property
    def zlen(self) -> float:
        return self.zmax - self.zmin

    @property
    def size(self) -> tuple[float, float, float]:
        return (self.xlen, self.ylen, self.zlen)

    @property
    def center(self) -> tuple[float, float, float]:
        return (
            0.5 * (self.xmin + self.xmax),
            0.5 * (self.ymin + self.ymax),
            0.5 * (self.zmin + self.zmax),
        )

    def to_dict(self, *, round_dp: int | None = 4) -> dict[str, float]:
        """Serialize bounds and spans to a JSON-friendly dictionary."""
        vals = {
            "xmin": self.xmin,
            "xmax": self.xmax,
            "ymin": self.ymin,
            "ymax": self.ymax,
            "zmin": self.zmin,
            "zmax": self.zmax,
            "xlen": self.xlen,
            "ylen": self.ylen,
            "zlen": self.zlen,
        }
        if round_dp is not None:
            return {k: round(float(v), round_dp) for k, v in vals.items()}
        return {k: float(v) for k, v in vals.items()}
