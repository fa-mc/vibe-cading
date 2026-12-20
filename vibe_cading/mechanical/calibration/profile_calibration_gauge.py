# SPDX-License-Identifier: Apache-2.0

"""Composable printable calibration gauge fused into a single monolithic block.

Assembles any sequence of individual calibration gauge strips (such as
:class:`M3FitGauge` and :class:`TechnicAxleFitGauge`) into one bed-flat
``Z = 0`` solid block with shared width, chamfered corners, and bold top-face
engravings. Completely profile-independent across all printers and filaments.
"""

from __future__ import annotations

from typing import Protocol, Sequence, runtime_checkable

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.mechanical.calibration._layout import (
    _CalibrationBand,
    _build_fused_block,
    _envelope_for_bands,
    _validate_label_style,
)
from vibe_cading.mechanical.calibration.m3_fit_gauge import (
    DEFAULT_AXIAL_OFFSETS,
    DEFAULT_RADIAL_DIAMETERS,
    M3_CLEARANCE_DIA,
    M3_MAJOR_DIA,
    M3_SHCS_HEAD_DIA,
    M3_SHCS_HEAD_H,
    M3FitGauge,
)
from vibe_cading.mechanical.calibration.technic_axle_fit_gauge import (
    DEFAULT_SLOT_OFFSETS,
    DEFAULT_SLOT_SLIP_RADIAL,
    TechnicAxleFitGauge,
)
from vibe_cading.protocols import AssemblyPiece

__all__ = [
    "DEFAULT_AXIAL_OFFSETS",
    "DEFAULT_RADIAL_DIAMETERS",
    "DEFAULT_SLOT_OFFSETS",
    "DEFAULT_SLOT_SLIP_RADIAL",
    "M3_CLEARANCE_DIA",
    "M3_MAJOR_DIA",
    "M3_SHCS_HEAD_DIA",
    "M3_SHCS_HEAD_H",
    "ProfileCalibrationGauge",
]


@runtime_checkable
class _CalibrationGaugeStrip(Protocol):
    """Internal structural contract for gauges composable into a fused block."""

    depth: float
    min_depth: float

    def calibration_bands(self) -> list[_CalibrationBand]: ...


_GAUGE_REGISTRY: dict[str, type[M3FitGauge] | type[TechnicAxleFitGauge]] = {
    "m3": M3FitGauge,
    "lego_axle": TechnicAxleFitGauge,
    "technic_axle": TechnicAxleFitGauge,
}


def _resolve_gauge_item(
    item: _CalibrationGaugeStrip | str,
    *,
    slot_slip_radial: float,
) -> _CalibrationGaugeStrip:
    if isinstance(item, str):
        key = item.strip().lower()
        cls = _GAUGE_REGISTRY.get(key)
        if cls is None:
            valid = ", ".join(sorted(_GAUGE_REGISTRY))
            raise ValueError(
                f"Unknown gauge key {item!r}; expected one of: {valid}"
            )
        if cls is TechnicAxleFitGauge:
            return TechnicAxleFitGauge(slot_slip_radial=slot_slip_radial)
        return cls()
    if isinstance(item, _CalibrationGaugeStrip):
        return item
    raise TypeError(
        f"Gauge items must be gauge instances (e.g. M3FitGauge, "
        f"TechnicAxleFitGauge) or string keys, got {type(item).__name__}"
    )


class ProfileCalibrationGauge:
    """Fused assembly of individual calibration gauges on one ``Z = 0`` block.

    Origin ``(0, 0, 0)``: XY centroid sits at ``(0, 0)`` and the bottom face
    lies flat on the ``Z = 0`` print bed, extruding upward to ``Z = depth``.
    All holes, counterbores, and cross-slots run parallel to Z with bold labels
    engraved on the ``+Z`` top face.

    Pass explicit gauge instances (or string shorthands ``"m3"``,
    ``"lego_axle"`` / ``"technic_axle"``) via *gauges* to fuse any combination
    into one monolithic print, e.g.::

        # Default M3-only gauge
        ProfileCalibrationGauge()

        # Fused M3 + Lego Technic cross-axle gauge (instances or shorthands)
        ProfileCalibrationGauge(gauges=[M3FitGauge(), TechnicAxleFitGauge()])
        ProfileCalibrationGauge(gauges=("m3", "lego_axle"))
        ProfileCalibrationGauge(include_slot=True)
    """

    def __init__(
        self,
        gauges: Sequence[M3FitGauge | TechnicAxleFitGauge | str] | str | None = None,
        include_slot: bool = False,
        slot_slip_radial: float = DEFAULT_SLOT_SLIP_RADIAL,
        depth: float | None = None,
        engrave_depth: float = 0.6,
        labels: bool = True,
        label_fontsize: float = 4.2,
        label_kind: str = "bold",
    ) -> None:
        if gauges is not None and include_slot:
            raise ValueError(
                "Pass either explicit gauges=[...] or include_slot=True, not both"
            )

        if gauges is None:
            resolved: list[_CalibrationGaugeStrip] = [M3FitGauge()]
            if include_slot:
                resolved.append(
                    TechnicAxleFitGauge(slot_slip_radial=slot_slip_radial)
                )
        else:
            raw_items: Sequence[_CalibrationGaugeStrip | str]
            if isinstance(gauges, str):
                raw_items = [s for s in gauges.split(",") if s.strip()]
            else:
                raw_items = list(gauges)
            if not raw_items:
                raise ValueError("gauges must contain at least one gauge")
            resolved = [
                _resolve_gauge_item(item, slot_slip_radial=slot_slip_radial)
                for item in raw_items
            ]

        self.gauges: tuple[_CalibrationGaugeStrip, ...] = tuple(resolved)
        self.depth: float = (
            float(depth)
            if depth is not None
            else max(g.depth for g in self.gauges)
        )
        required_min_depth = max(g.min_depth for g in self.gauges)
        if self.depth <= required_min_depth:
            raise ValueError(
                f"depth ({self.depth} mm) must exceed {required_min_depth:.2f} mm "
                f"for the selected gauges"
            )

        self.engrave_depth: float = float(engrave_depth)
        self.labels: bool = bool(labels)
        self.label_fontsize: float = float(label_fontsize)
        self.label_kind: str = str(label_kind)
        _validate_label_style(
            self.engrave_depth, self.depth, self.label_fontsize, self.label_kind
        )

        self._bands: list[_CalibrationBand] = []
        for gauge in self.gauges:
            self._bands.extend(gauge.calibration_bands())

        self.width, self.length = _envelope_for_bands(self._bands)
        self._solid: Solid | None = None

    @classmethod
    def fine_stage(
        cls,
        radial_centers: Sequence[float] = (),
        axial_center: float | None = None,
        slot_center: float | None = None,
        step: float = 0.05,
        axial_step: float = 0.20,
        half_span: int = 2,
        include_slot: bool = False,
        slot_slip_radial: float = DEFAULT_SLOT_SLIP_RADIAL,
        depth: float | None = None,
        **kwargs,
    ) -> ProfileCalibrationGauge:
        """Build a Stage 2 zoom-in / window-shift fused calibration gauge."""
        child_depth_kw = {"depth": depth} if depth is not None else {}
        items: list[M3FitGauge | TechnicAxleFitGauge] = [
            M3FitGauge.fine_stage(
                radial_centers=radial_centers,
                axial_center=axial_center,
                step=step,
                axial_step=axial_step,
                half_span=half_span,
                **child_depth_kw,
            )
        ]
        if include_slot or slot_center is not None:
            if slot_center is not None:
                items.append(
                    TechnicAxleFitGauge.fine_stage(
                        slot_center=slot_center,
                        step=step,
                        half_span=half_span,
                        slot_slip_radial=slot_slip_radial,
                        **child_depth_kw,
                    )
                )
            else:
                items.append(
                    TechnicAxleFitGauge(
                        slot_slip_radial=slot_slip_radial,
                        **child_depth_kw,
                    )
                )
        return cls(gauges=items, depth=depth, **kwargs)

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Compare standalone M3 / Technic axle gauges alongside the fused kit."""
        shared_keys = ("engrave_depth", "labels", "label_fontsize", "label_kind")
        shared = {k: kwargs[k] for k in shared_keys if k in kwargs}
        depth_kw = {"depth": kwargs["depth"]} if kwargs.get("depth") is not None else {}
        slot_kw = (
            {"slot_slip_radial": kwargs["slot_slip_radial"]}
            if "slot_slip_radial" in kwargs
            else {}
        )
        m3 = M3FitGauge(**shared, **depth_kw)
        axle = TechnicAxleFitGauge(**shared, **depth_kw, **slot_kw)
        fused = cls(gauges=(m3, axle), **shared, **depth_kw)
        gap = 12.0
        left_x = -(fused.width / 2.0 + gap + m3.width / 2.0)
        right_x = fused.width / 2.0 + gap + axle.width / 2.0
        return [
            (m3.solid.translate((left_x, 0.0, 0.0)), "M3FitGauge", "steelblue"),
            (fused.solid, "Fused (M3 + Lego Axle)", "darkorange"),
            (
                axle.solid.translate((right_x, 0.0, 0.0)),
                "TechnicAxleFitGauge",
                "seagreen",
            ),
        ]

    @property
    def solid(self) -> Solid:
        """Return the fused monolithic calibration block as a Solid."""
        if self._solid is None:
            require_build123d("ProfileCalibrationGauge")
            _, _, self._solid = _build_fused_block(
                self._bands,
                depth=self.depth,
                engrave_depth=self.engrave_depth,
                labels=self.labels,
                label_fontsize=self.label_fontsize,
                label_kind=self.label_kind,
            )
        return self._solid
