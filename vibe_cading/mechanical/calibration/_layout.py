# SPDX-License-Identifier: Apache-2.0

"""Private band-layout and fused-block builder shared by calibration gauges.

Every standalone calibration gauge (:class:`M3FitGauge`,
:class:`TechnicAxleFitGauge`, and future strips) exposes its rows as
:class:`_CalibrationBand` records. Both standalone gauges and the composed
:class:`ProfileCalibrationGauge` call :func:`_build_fused_block` so any
selection of individual gauges fuses cleanly into a single monolithic ``Z = 0``
solid with shared width, chamfered outer corners, one combined boolean cut,
and one combined bold top-face label engraving.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Sequence

from vibe_cading._b123d_utils import engraved_labels_b123d, require_build123d
from vibe_cading.geometry import Solid

_OVERCUT: float = 1.0            # waste-side boolean overcut (mm)
_CORNER_CHAMFER: float = 1.0     # vertical outer corner chamfer for handling (mm)
_MARGIN_X: float = 7.0           # horizontal edge margin per side (mm)
_MARGIN_Y: float = 3.0           # vertical edge margin per side (mm)
_LABEL_FONTSIZE_3DP_CAP: float = 3.2


@dataclass(frozen=True)
class _CalibrationBand:
    """One horizontal feature band contributed by a calibration gauge."""

    height: float
    min_width: float
    needs_3dp: bool
    build_fn: Callable[
        [float, float, float],
        tuple[list[Solid], list[tuple[str, tuple[float, float, float]]]],
    ]


def _row_x_coords(count: int, pitch: float) -> list[float]:
    """Return plan-centred X coordinates for *count* evenly spaced features."""
    start_x = -((count - 1) / 2.0) * pitch
    return [start_x + i * pitch for i in range(count)]


def _needs_3dp(values: Sequence[float]) -> bool:
    """Return True if any sweep value carries precision beyond 2 decimal places."""
    return any(abs(round(v, 2) - round(v, 4)) > 1e-6 for v in values)


def _format_sweep_value(value: float, use_three_dp: bool) -> str:
    """Format a numeric label at 2 dp (or 3 dp for sub-0.01 mm steps)."""
    return f"{value:.3f}" if use_three_dp else f"{value:.2f}"


def _sweep_values(
    centers: Sequence[float],
    step: float,
    half_span: int,
    *,
    min_val: float,
) -> tuple[float, ...]:
    """Generate sorted, deduplicated sweep values ``center + k * step``."""
    vals: set[float] = set()
    for center in centers:
        for k in range(-half_span, half_span + 1):
            v = round(float(center) + k * float(step), 4)
            if v >= min_val:
                vals.add(v)
    return tuple(sorted(vals))


def _validate_label_style(
    engrave_depth: float,
    depth: float,
    label_fontsize: float,
    label_kind: str,
) -> None:
    if engrave_depth <= 0.0 or engrave_depth >= depth:
        raise ValueError("engrave_depth must be between 0 and depth")
    if label_fontsize <= 0.0:
        raise ValueError("label_fontsize must be positive")
    if label_kind not in ("regular", "bold", "italic"):
        raise ValueError(
            f"label_kind must be 'regular', 'bold', or 'italic' "
            f"(got {label_kind!r})"
        )


def _envelope_for_bands(bands: Sequence[_CalibrationBand]) -> tuple[float, float]:
    """Compute ``(width, length)`` for *bands* stacked top-to-bottom along Y."""
    if not bands:
        raise ValueError("At least one calibration band is required")
    width = max(b.min_width for b in bands)
    length = sum(b.height for b in bands) + 2.0 * _MARGIN_Y
    return width, length


def _build_fused_block(
    bands: Sequence[_CalibrationBand],
    *,
    depth: float,
    engrave_depth: float,
    labels: bool,
    label_fontsize: float,
    label_kind: str,
) -> tuple[float, float, Solid]:
    """Build one monolithic ``Z = 0`` block fusing all *bands* top-to-bottom."""
    bd = require_build123d("_build_fused_block")
    align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
    width, length = _envelope_for_bands(bands)

    base_shape = bd.Box(width, length, depth, align=align_min)
    base_shape = base_shape.chamfer(
        _CORNER_CHAMFER, None, base_shape.edges().filter_by(bd.Axis.Z)
    )
    base = Solid.from_native(base_shape)

    cutters: list[Solid] = []
    label_specs: list[tuple[str, tuple[float, float, float]]] = []
    cursor_y = length / 2.0 - _MARGIN_Y

    for band in bands:
        band_cy = cursor_y - band.height / 2.0
        band_cutters, band_labels = band.build_fn(band_cy, depth, engrave_depth)
        cutters.extend(band_cutters)
        label_specs.extend(band_labels)
        cursor_y -= band.height

    if cutters:
        compound_cutter = cutters[0]
        for cutter in cutters[1:]:
            compound_cutter = compound_cutter.union(cutter)
        base = base.cut(compound_cutter)

    any_3dp = any(b.needs_3dp for b in bands)
    effective_fontsize = (
        min(label_fontsize, _LABEL_FONTSIZE_3DP_CAP) if any_3dp else label_fontsize
    )
    engraving = engraved_labels_b123d(
        label_specs,
        fontsize=effective_fontsize,
        depth=engrave_depth,
        labels=labels,
        kind=label_kind,
    )
    if engraving is not None:
        base = base.cut(engraving)

    assert base.solid_count == 1, (
        f"Expected single solid, got {base.solid_count}"
    )
    return width, length, base
