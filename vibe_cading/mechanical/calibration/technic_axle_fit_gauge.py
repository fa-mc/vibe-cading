# SPDX-License-Identifier: Apache-2.0

"""Standalone Lego Technic ``+`` cross-axle slot calibration gauge strip.

Sweeps ``slip.slot`` offsets (``S+`` row) at a fixed profile-independent
baseline ``slot_slip_radial`` (default ``0.05 mm``) so a single printed gauge
is universal across printers and filaments. Printable standalone via ``.solid``
or composed into a fused multi-gauge block via :class:`ProfileCalibrationGauge`.
"""

from __future__ import annotations

from typing import Sequence

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.lego.constants import AXLE_HOLE_TIP_TO_TIP
from vibe_cading.lego.cutters.technic_axle_hole import TechnicAxleHole
from vibe_cading.mechanical.calibration._layout import (
    _MARGIN_X,
    _OVERCUT,
    _CalibrationBand,
    _build_fused_block,
    _envelope_for_bands,
    _format_sweep_value,
    _needs_3dp,
    _row_x_coords,
    _sweep_values,
    _validate_label_style,
)
from vibe_cading.print_settings import FitGrade, ToleranceProfile

DEFAULT_SLOT_OFFSETS: tuple[float, ...] = (0.00, 0.05, 0.10, 0.15, 0.20)
DEFAULT_SLOT_SLIP_RADIAL: float = 0.05


class TechnicAxleFitGauge:
    """Standalone printable Lego Technic ``+`` cross-slot calibration gauge.

    Origin ``(0, 0, 0)``: XY centroid of the block sits at ``(0, 0)`` and its
    bottom face lies flat on the ``Z = 0`` print bed, extruding upward to
    ``Z = depth``. All cross-slots run parallel to Z with bold ``S+`` labels
    engraved on the ``+Z`` top face. Completely profile-independent.
    """

    def __init__(
        self,
        slot_offsets: Sequence[float] = DEFAULT_SLOT_OFFSETS,
        slot_slip_radial: float = DEFAULT_SLOT_SLIP_RADIAL,
        depth: float = 8.0,
        slot_pitch: float = 12.0,
        engrave_depth: float = 0.6,
        labels: bool = True,
        label_fontsize: float = 4.2,
        label_kind: str = "bold",
    ) -> None:
        if not slot_offsets:
            raise ValueError("slot_offsets must contain at least one value")

        self.slot_offsets: tuple[float, ...] = tuple(float(s) for s in slot_offsets)
        self.slot_slip_radial: float = float(slot_slip_radial)
        self.depth: float = float(depth)
        self.slot_pitch: float = float(slot_pitch)
        self.engrave_depth: float = float(engrave_depth)
        self.labels: bool = bool(labels)
        self.label_fontsize: float = float(label_fontsize)
        self.label_kind: str = str(label_kind)

        if any(s < 0.0 for s in self.slot_offsets):
            raise ValueError("All slot_offsets must be non-negative")
        self.min_depth: float = 2.0
        if self.depth <= self.min_depth:
            raise ValueError(
                f"depth ({self.depth} mm) must exceed {self.min_depth:.1f} mm"
            )
        _validate_label_style(
            self.engrave_depth, self.depth, self.label_fontsize, self.label_kind
        )

        min_wall = 1.0
        slot_env = AXLE_HOLE_TIP_TO_TIP + 2.0 * self.slot_slip_radial
        if slot_env <= 0.0:
            raise ValueError(
                f"slot_slip_radial ({self.slot_slip_radial} mm) yields non-positive "
                f"slot envelope ({slot_env:.2f} mm)"
            )
        # Cross-slot row always includes a leading "S+" header column at slot_pitch.
        if self.slot_pitch <= slot_env + min_wall:
            raise ValueError(
                f"slot_pitch ({self.slot_pitch} mm) must exceed slot "
                f"envelope ({slot_env:.2f} mm) + {min_wall} mm"
            )

        self.width, self.length = _envelope_for_bands(self.calibration_bands())
        self._solid: Solid | None = None

    @classmethod
    def fine_stage(
        cls,
        slot_center: float,
        step: float = 0.05,
        half_span: int = 2,
        slot_slip_radial: float = DEFAULT_SLOT_SLIP_RADIAL,
        **kwargs,
    ) -> TechnicAxleFitGauge:
        """Build a Stage 2 zoom-in or re-centered cross-slot gauge."""
        if step <= 0.0:
            raise ValueError("step must be positive")
        if half_span < 0:
            raise ValueError("half_span must be non-negative")
        slot_vals = _sweep_values((slot_center,), step, half_span, min_val=0.0)
        return cls(
            slot_offsets=slot_vals,
            slot_slip_radial=slot_slip_radial,
            **kwargs,
        )

    def calibration_bands(self) -> list[_CalibrationBand]:
        """Return this gauge's cross-slot band for standalone or fused builds."""
        slot_3dp = _needs_3dp(self.slot_offsets)
        tip_to_tip = AXLE_HOLE_TIP_TO_TIP + 2.0 * self.slot_slip_radial
        band_w = (
            len(self.slot_offsets) * self.slot_pitch
            + tip_to_tip
            + 2.0 * _MARGIN_X
        )
        slot_all_xs = _row_x_coords(len(self.slot_offsets) + 1, self.slot_pitch)
        slot_hdr_x = slot_all_xs[0]
        slot_xs = slot_all_xs[1:]

        def _build_slot_row(
            band_cy: float, depth: float, engrave_depth: float
        ) -> tuple[
            list[Solid], list[tuple[str, tuple[float, float, float]]]
        ]:
            y_slot = band_cy + 2.2
            y_lbl = band_cy - 4.8
            label_z = depth - engrave_depth / 2.0
            cutters: list[Solid] = []
            specs: list[tuple[str, tuple[float, float, float]]] = [
                ("S+", (slot_hdr_x, y_slot, label_z))
            ]
            for x, sl in zip(slot_xs, self.slot_offsets):
                slot_prof = ToleranceProfile(
                    name=f"slot_sweep_{sl:.4f}",
                    process="fdm",
                    free=FitGrade(radial=0.0, axial=0.0, slot=0.0),
                    slip=FitGrade(
                        radial=self.slot_slip_radial, axial=0.0, slot=sl
                    ),
                    press=FitGrade(radial=0.0, axial=0.0, slot=0.0),
                )
                cross = (
                    TechnicAxleHole(
                        depth=depth + 2.0 * _OVERCUT,
                        fit="slip",
                        profile=slot_prof,
                    )
                    .to_cutter()
                    .translate((x, y_slot, -_OVERCUT))
                )
                cutters.append(cross)
                specs.append(
                    (_format_sweep_value(sl, slot_3dp), (x, y_lbl, label_z))
                )
            return cutters, specs

        return [
            _CalibrationBand(
                height=17.0,
                min_width=band_w,
                needs_3dp=slot_3dp,
                build_fn=_build_slot_row,
            )
        ]

    @property
    def solid(self) -> Solid:
        """Return the standalone Technic cross-slot gauge block as a Solid."""
        if self._solid is None:
            require_build123d("TechnicAxleFitGauge")
            _, _, self._solid = _build_fused_block(
                self.calibration_bands(),
                depth=self.depth,
                engrave_depth=self.engrave_depth,
                labels=self.labels,
                label_fontsize=self.label_fontsize,
                label_kind=self.label_kind,
            )
        return self._solid
