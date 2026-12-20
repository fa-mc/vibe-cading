# SPDX-License-Identifier: Apache-2.0

"""Standalone M3 screw radial + axial calibration gauge strip.

Calibrates ``press.radial``, ``slip.radial``, and ``free.radial`` (plus an
M3 socket-head ``Z+`` axial flush-seating verification row) using a single M3
socket-head cap screw. Printable standalone via ``.solid`` or composed into a
fused multi-gauge block via :class:`ProfileCalibrationGauge`.
"""

from __future__ import annotations

from typing import Sequence

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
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
from vibe_cading.mechanical.screws.constants import METRIC_SIZES

# Nominal M3 SHCS dimensions (sourced from screws/constants.py)
M3_MAJOR_DIA: float = float(METRIC_SIZES["M3"]["major"])               # 3.0 mm
M3_CLEARANCE_DIA: float = float(METRIC_SIZES["M3"]["clearance"])       # 3.2 mm
M3_SHCS_HEAD_DIA: float = float(METRIC_SIZES["M3"]["socket_head_dia"]) # 5.5 mm
M3_SHCS_HEAD_H: float = float(METRIC_SIZES["M3"]["socket_head_h"])     # 3.0 mm

# Generous radial clearance on the axial counterbore row so head and shank
# walls never bind radially and confound flush-seating depth verification.
_AXIAL_HEAD_CLEARANCE: float = 0.60   # head bore = 5.5 + 0.60 = 6.10 mm
_AXIAL_SHAFT_CLEARANCE: float = 0.60  # shaft bore = 3.2 + 0.60 = 3.80 mm

# Stage 1 defaults (16 holes @ 0.05 mm Ø = 0.025 mm radial step, split across
# two 8-hole rows: tight 2.80..3.15 for press/slip, loose 3.20..3.55 for free).
DEFAULT_RADIAL_DIAMETERS: tuple[float, ...] = (
    2.80, 2.85, 2.90, 2.95, 3.00, 3.05, 3.10, 3.15,
    3.20, 3.25, 3.30, 3.35, 3.40, 3.45, 3.50, 3.55,
)
DEFAULT_AXIAL_OFFSETS: tuple[float, ...] = (0.00, 0.20, 0.40, 0.60)


class M3FitGauge:
    """Standalone printable M3 screw calibration gauge (radial + axial rows).

    Origin ``(0, 0, 0)``: XY centroid of the block sits at ``(0, 0)`` and its
    bottom face lies flat on the ``Z = 0`` print bed, extruding upward to
    ``Z = depth``. All holes and counterbores run parallel to Z with bold
    labels engraved on the ``+Z`` top face. Completely profile-independent.
    """

    def __init__(
        self,
        radial_diameters: Sequence[float] = DEFAULT_RADIAL_DIAMETERS,
        axial_offsets: Sequence[float] = DEFAULT_AXIAL_OFFSETS,
        depth: float = 8.0,
        radial_pitch: float = 12.0,
        axial_pitch: float = 13.0,
        max_radial_cols: int = 8,
        engrave_depth: float = 0.6,
        labels: bool = True,
        label_fontsize: float = 4.2,
        label_kind: str = "bold",
    ) -> None:
        if not radial_diameters:
            raise ValueError("radial_diameters must contain at least one value")
        if not axial_offsets:
            raise ValueError("axial_offsets must contain at least one value")
        if max_radial_cols < 1:
            raise ValueError("max_radial_cols must be >= 1")

        self.radial_diameters: tuple[float, ...] = tuple(
            float(d) for d in radial_diameters
        )
        self.axial_offsets: tuple[float, ...] = tuple(
            float(a) for a in axial_offsets
        )
        self.depth: float = float(depth)
        self.radial_pitch: float = float(radial_pitch)
        self.axial_pitch: float = float(axial_pitch)
        self.max_radial_cols: int = int(max_radial_cols)
        self.engrave_depth: float = float(engrave_depth)
        self.labels: bool = bool(labels)
        self.label_fontsize: float = float(label_fontsize)
        self.label_kind: str = str(label_kind)

        if any(d <= 0.0 for d in self.radial_diameters):
            raise ValueError("All radial_diameters must be positive")
        if any(a < 0.0 for a in self.axial_offsets):
            raise ValueError("All axial_offsets must be non-negative")

        max_recess = M3_SHCS_HEAD_H + max(self.axial_offsets)
        self.min_depth: float = max_recess + 1.0
        if self.depth <= self.min_depth:
            raise ValueError(
                f"depth ({self.depth} mm) must exceed deepest counterbore "
                f"({max_recess:.2f} mm) by more than 1.0 mm"
            )
        _validate_label_style(
            self.engrave_depth, self.depth, self.label_fontsize, self.label_kind
        )

        self._head_bore_dia: float = M3_SHCS_HEAD_DIA + _AXIAL_HEAD_CLEARANCE
        self._shaft_bore_dia: float = M3_CLEARANCE_DIA + _AXIAL_SHAFT_CLEARANCE

        min_wall = 1.0
        if self.radial_pitch <= 0.0:
            raise ValueError(f"radial_pitch must be positive (got {self.radial_pitch} mm)")
        if len(self.radial_diameters) > 1 and (
            self.radial_pitch <= max(self.radial_diameters) + min_wall
        ):
            raise ValueError(
                f"radial_pitch ({self.radial_pitch} mm) must exceed max "
                f"radial diameter ({max(self.radial_diameters)} mm) + {min_wall} mm"
            )
        # Axial row always includes a leading "Z+" header column at axial_pitch.
        if self.axial_pitch <= self._head_bore_dia + min_wall:
            raise ValueError(
                f"axial_pitch ({self.axial_pitch} mm) must exceed axial head "
                f"bore ({self._head_bore_dia} mm) + {min_wall} mm"
            )

        self._radial_rows: tuple[tuple[float, ...], ...] = self._split_rows(
            self.radial_diameters, self.max_radial_cols
        )
        self.width, self.length = _envelope_for_bands(self.calibration_bands())
        self._solid: Solid | None = None

    @staticmethod
    def _split_rows(
        values: tuple[float, ...], max_cols: int
    ) -> tuple[tuple[float, ...], ...]:
        """Partition *values* into balanced rows of at most *max_cols* items."""
        if len(values) <= max_cols:
            return (values,)
        n_rows = (len(values) + max_cols - 1) // max_cols
        per_row = (len(values) + n_rows - 1) // n_rows
        return tuple(
            values[i: i + per_row] for i in range(0, len(values), per_row)
        )

    @classmethod
    def fine_stage(
        cls,
        radial_centers: Sequence[float] = (),
        axial_center: float | None = None,
        step: float = 0.05,
        axial_step: float = 0.20,
        half_span: int = 2,
        **kwargs,
    ) -> M3FitGauge:
        """Build a Stage 2 zoom-in or window-shift M3 gauge."""
        if step <= 0.0:
            raise ValueError("step must be positive")
        if axial_step <= 0.0:
            raise ValueError("axial_step must be positive")
        if half_span < 0:
            raise ValueError("half_span must be non-negative")

        radial_vals = (
            _sweep_values(radial_centers, step, half_span, min_val=1.0)
            if radial_centers
            else DEFAULT_RADIAL_DIAMETERS
        )
        axial_vals = (
            _sweep_values((axial_center,), axial_step, half_span, min_val=0.0)
            if axial_center is not None
            else DEFAULT_AXIAL_OFFSETS
        )
        return cls(
            radial_diameters=radial_vals,
            axial_offsets=axial_vals,
            **kwargs,
        )

    def calibration_bands(self) -> list[_CalibrationBand]:
        """Return this gauge's radial and axial bands for standalone or fused builds."""
        bands: list[_CalibrationBand] = []
        radial_3dp = _needs_3dp(self.radial_diameters)
        axial_3dp = _needs_3dp(self.axial_offsets)

        for row_dias in self._radial_rows:
            row_w = (
                (len(row_dias) - 1) * self.radial_pitch
                + max(row_dias)
                + 2.0 * _MARGIN_X
            )

            def _build_radial_row(
                band_cy: float,
                depth: float,
                engrave_depth: float,
                *,
                _dias: tuple[float, ...] = row_dias,
            ) -> tuple[
                list[Solid], list[tuple[str, tuple[float, float, float]]]
            ]:
                bd = require_build123d("M3FitGauge")
                align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
                y_hole = band_cy - 2.8
                y_lbl = band_cy + 3.2
                label_z = depth - engrave_depth / 2.0
                cutters: list[Solid] = []
                specs: list[tuple[str, tuple[float, float, float]]] = []
                for x, dia in zip(_row_x_coords(len(_dias), self.radial_pitch), _dias):
                    cutters.append(
                        Solid.from_native(
                            bd.Pos(x, y_hole, -_OVERCUT)
                            * bd.Cylinder(
                                radius=dia / 2.0,
                                height=depth + 2.0 * _OVERCUT,
                                align=align_min,
                            )
                        )
                    )
                    specs.append(
                        (_format_sweep_value(dia, radial_3dp), (x, y_lbl, label_z))
                    )
                return cutters, specs

            bands.append(
                _CalibrationBand(
                    height=15.0,
                    min_width=row_w,
                    needs_3dp=radial_3dp,
                    build_fn=_build_radial_row,
                )
            )

        axial_w = (
            len(self.axial_offsets) * self.axial_pitch
            + self._head_bore_dia
            + 2.0 * _MARGIN_X
        )
        axial_all_xs = _row_x_coords(len(self.axial_offsets) + 1, self.axial_pitch)
        axial_hdr_x = axial_all_xs[0]
        axial_xs = axial_all_xs[1:]

        def _build_axial_row(
            band_cy: float, depth: float, engrave_depth: float
        ) -> tuple[
            list[Solid], list[tuple[str, tuple[float, float, float]]]
        ]:
            bd = require_build123d("M3FitGauge")
            align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
            y_hole = band_cy + 2.2
            y_lbl = band_cy - 5.2
            label_z = depth - engrave_depth / 2.0
            cutters: list[Solid] = []
            specs: list[tuple[str, tuple[float, float, float]]] = [
                ("Z+", (axial_hdr_x, y_hole, label_z))
            ]
            for x, ax in zip(axial_xs, self.axial_offsets):
                cutters.append(
                    Solid.from_native(
                        bd.Pos(x, y_hole, -_OVERCUT)
                        * bd.Cylinder(
                            radius=self._shaft_bore_dia / 2.0,
                            height=depth + 2.0 * _OVERCUT,
                            align=align_min,
                        )
                    )
                )
                recess_depth = M3_SHCS_HEAD_H + ax
                floor_z = depth - recess_depth
                cutters.append(
                    Solid.from_native(
                        bd.Pos(x, y_hole, floor_z)
                        * bd.Cylinder(
                            radius=self._head_bore_dia / 2.0,
                            height=recess_depth + _OVERCUT,
                            align=align_min,
                        )
                    )
                )
                specs.append(
                    (_format_sweep_value(ax, axial_3dp), (x, y_lbl, label_z))
                )
            return cutters, specs

        bands.append(
            _CalibrationBand(
                height=18.0,
                min_width=axial_w,
                needs_3dp=axial_3dp,
                build_fn=_build_axial_row,
            )
        )
        return bands

    @property
    def solid(self) -> Solid:
        """Return the standalone M3 calibration gauge block as a Solid."""
        if self._solid is None:
            _, _, self._solid = _build_fused_block(
                self.calibration_bands(),
                depth=self.depth,
                engrave_depth=self.engrave_depth,
                labels=self.labels,
                label_fontsize=self.label_fontsize,
                label_kind=self.label_kind,
            )
        return self._solid
