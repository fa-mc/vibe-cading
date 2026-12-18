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

"""Unified printable calibration gauge for ``ToleranceProfile`` radial knobs.

Calibrates ``press.radial``, ``slip.radial``, and ``free.radial`` (with a
layer-aligned M3 socket-head axial flush-seating verification row) using a
single M3 socket-head cap screw in one compact print (default ``0.05 mm``
diameter step = ``0.025 mm`` radial step across two 8-hole rows, covering
tight compliant filaments like TPU 72D through loose PLA/PETG).

An optional ``include_slot=True`` flag appends a Lego Technic ``+`` cross-slot
row (cut with :class:`~vibe_cading.lego.cutters.technic_axle_hole.TechnicAxleHole`)
for calibrating ``slip.slot`` on the same block. An optional Stage 2 zoom-in
or window shift is built via :meth:`ProfileCalibrationGauge.fine_stage`.
"""

from __future__ import annotations

from typing import Sequence

import cadquery as cq

from vibe_cading.cq_utils import engraved_labels
from vibe_cading.geometry import Solid
from vibe_cading.lego.constants import AXLE_HOLE_TIP_TO_TIP
from vibe_cading.lego.cutters.technic_axle_hole import TechnicAxleHole
from vibe_cading.mechanical.screws.constants import METRIC_SIZES
from vibe_cading.print_settings import FitGrade, ToleranceProfile

# ── Nominal M3 SHCS dimensions (sourced from screws/constants.py) ────────────
M3_MAJOR_DIA: float = float(METRIC_SIZES["M3"]["major"])              # 3.0 mm
M3_CLEARANCE_DIA: float = float(METRIC_SIZES["M3"]["clearance"])      # 3.2 mm
M3_SHCS_HEAD_DIA: float = float(METRIC_SIZES["M3"]["socket_head_dia"])  # 5.5 mm
M3_SHCS_HEAD_H: float = float(METRIC_SIZES["M3"]["socket_head_h"])    # 3.0 mm

# Generous radial clearance on the axial counterbore row so head and shank
# walls never bind radially and confound the axial flush-seating measurement.
_AXIAL_HEAD_CLEARANCE: float = 0.60   # head bore = 5.5 + 0.60 = 6.10 mm
_AXIAL_SHAFT_CLEARANCE: float = 0.60  # shaft bore = 3.2 + 0.60 = 3.80 mm

# Stage 1 defaults (16 holes @ 0.05 mm Ø = 0.025 mm radial step, split across
# two 8-hole rows: tight 2.80..3.15 for press/slip, loose 3.20..3.55 for free).
DEFAULT_RADIAL_DIAMETERS: tuple[float, ...] = (
    2.80, 2.85, 2.90, 2.95, 3.00, 3.05, 3.10, 3.15,
    3.20, 3.25, 3.30, 3.35, 3.40, 3.45, 3.50, 3.55,
)
# Layer-aligned (0.20 mm grid) M3 socket-head flush verification offsets.
DEFAULT_AXIAL_OFFSETS: tuple[float, ...] = (0.00, 0.20, 0.40, 0.60)
DEFAULT_SLOT_OFFSETS: tuple[float, ...] = (0.00, 0.05, 0.10, 0.15, 0.20)
# Universal baseline slip.radial (mm) used for the optional S+ cross-slot row
# so a single exported gauge is 100% profile-independent across all printers
# and filaments (override explicitly in Stage 2 if re-verifying at a new radial).
DEFAULT_SLOT_SLIP_RADIAL: float = 0.05

_OVERCUT: float = 1.0  # waste-side boolean overcut (mm)
_CORNER_CHAMFER: float = 1.0  # vertical corner chamfer for handling (mm)
_MAX_COLS_PER_RADIAL_ROW: int = 8
_LABEL_FONTSIZE_3DP_CAP: float = 3.2


class ProfileCalibrationGauge:
    """All-in-one printable gauge for calibrating a ``ToleranceProfile``.

    Origin ``(0, 0, 0)``: the block is plan-centred — its XY centroid sits at
    ``(0, 0)`` — and its bottom face lies flat on the ``Z = 0`` print bed; the
    block extrudes upward to ``Z = depth``. All hole, counterbore, and optional
    cross-slot axes are parallel to Z, with labels engraved on the ``+Z`` top
    face.

    Calibration procedure (M3 socket-head cap screw)
    ------------------------------------------------
    1. Print flat (engraved labels facing up, holes vertical) in the target
       filament with your normal slicer settings.
    2. **Radial holes (top 1–2 rows):** Insert an M3 screw shank from the
       labelled top face (avoiding first-layer elephant's foot; use the smooth
       unthreaded shoulder if available, or measure the screw OD with calipers
       and pass ``--shank-diameter`` to ``calibrate.py profile``, as rolled 6g
       M3 threads measure 2.874–2.980 mm OD and can bias ``press``/``slip``
       readings tighter):
       - **Press fit** (firm thumb push, zero wobble):
         ``press.radial = (D_press - 3.00) / 2``
       - **Slip fit** (smooth slide, zero radial play):
         ``slip.radial = (D_slip - 3.00) / 2``
       - **Free fit** (drops/slides freely, zero thread drag):
         ``free.radial = (D_free - 3.20) / 2``
    3. **Axial counterbore check (``Z+`` row, 0.20 mm layer-aligned):** Drop the
       M3 socket-head screw into each pocket from the top face to verify flush
       seating at the shipped ``0.20 mm`` allowance (or check whether binding
       requires a larger ``axial`` value via ``calibrate.py profile --axial``).
       Because ISO 4762 M3 heads can measure 2.86–3.00 mm and top-entry floors
       do not show downward-pocket ceiling sag, keep the shipped ``0.20 mm``
       axial allowance unless you observe binding.
    4. **Optional slot row (``include_slot=True``, ``S+`` row):** Insert a Lego
       Technic cross axle from the top face. The smallest ``S+`` offset that
       slides cleanly without excessive rotational slop gives ``slip.slot``
       relative to ``slot_slip_radial``. If ``slip.radial`` also changed in the
       same pass, ``calibrate.py profile`` compensates ``slip.slot`` to preserve
       the approved arm width and warns that ``TIP_TO_TIP`` shifts (for critical
       Lego Technic fits, re-verify with a gauge built at the new
       ``slot_slip_radial``).
    5. Pass the readings to ``vibe_cading/tools/calibrate.py profile``.

    Parameters
    ----------
    radial_diameters:
        Swept M3 through-hole diameters (mm). Sequences longer than
        ``max_radial_cols`` (default 8) split cleanly into balanced rows of at
        most ``max_radial_cols`` holes.
    axial_offsets:
        Swept M3 socket-head counterbore depth allowances (mm) added to the
        nominal 3.0 mm SHCS head height.
    include_slot:
        When ``True``, append a Lego Technic ``+`` cross-slot sweep row for
        ``slip.slot``. Defaults to ``False`` so the standard repo gauge needs
        only an M3 screw. Both ``False`` and ``True`` are 100% profile-
        independent (never read ``PRINT_PROFILE``).
    slot_offsets:
        Swept ``slip.slot`` allowances (mm) used when ``include_slot=True``.
    slot_slip_radial:
        Fixed ``slip.radial`` (mm) used to size the cross-slot tip-to-tip and
        arm base width when ``include_slot=True``. Defaults to
        ``DEFAULT_SLOT_SLIP_RADIAL`` (``0.05 mm``) so a single printed gauge is
        universal across all printers and filaments; override explicitly for a
        Stage 2 verification gauge. Ignored when ``include_slot=False``.
    depth:
        Block thickness along Z (mm). Default ``8.0`` mm.
    radial_pitch:
        Centre-to-centre X spacing between adjacent radial holes (mm).
    axial_pitch:
        Centre-to-centre X spacing between adjacent axial counterbores (mm).
    slot_pitch:
        Centre-to-centre X spacing between adjacent cross-slots (mm).
    max_radial_cols:
        Maximum holes per radial row before splitting into two rows (default 8).
    engrave_depth:
        Top-face label engraving depth (mm). Default ``0.6`` mm.
    labels:
        When ``True`` (default), engraves numeric labels on the top face.
        Set ``False`` for host-independent visual-contract rendering.
    label_fontsize:
        Engraved label height (mm). Default ``4.2`` mm for crisp FDM strokes.
        Automatically capped at ``3.2`` mm when any row needs 3-dp labels
        (5 chars, e.g. ``"2.775"``) so adjacent markings stay separated.
    label_kind:
        Font style passed to :func:`vibe_cading.cq_utils.engraved_labels`
        (``"regular"``, ``"bold"``, or ``"italic"``). Default ``"bold"`` for
        reliable FDM printability on 0.4 mm nozzles.
    """

    def __init__(
        self,
        radial_diameters: Sequence[float] = DEFAULT_RADIAL_DIAMETERS,
        axial_offsets: Sequence[float] = DEFAULT_AXIAL_OFFSETS,
        include_slot: bool = False,
        slot_offsets: Sequence[float] = DEFAULT_SLOT_OFFSETS,
        slot_slip_radial: float = DEFAULT_SLOT_SLIP_RADIAL,
        depth: float = 8.0,
        radial_pitch: float = 12.0,
        axial_pitch: float = 13.0,
        slot_pitch: float = 12.0,
        max_radial_cols: int = _MAX_COLS_PER_RADIAL_ROW,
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
        self.include_slot: bool = bool(include_slot)
        self.slot_offsets: tuple[float, ...] = tuple(
            float(s) for s in slot_offsets
        )
        self.depth: float = float(depth)
        self.radial_pitch: float = float(radial_pitch)
        self.axial_pitch: float = float(axial_pitch)
        self.slot_pitch: float = float(slot_pitch)
        self.max_radial_cols: int = int(max_radial_cols)
        self.engrave_depth: float = float(engrave_depth)
        self.labels: bool = bool(labels)
        self.label_fontsize: float = float(label_fontsize)
        self.label_kind: str = str(label_kind)

        if self.label_fontsize <= 0.0:
            raise ValueError("label_fontsize must be positive")
        if self.label_kind not in ("regular", "bold", "italic"):
            raise ValueError(
                f"label_kind must be 'regular', 'bold', or 'italic' "
                f"(got {self.label_kind!r})"
            )

        if any(d <= 0.0 for d in self.radial_diameters):
            raise ValueError("All radial_diameters must be positive")
        if any(a < 0.0 for a in self.axial_offsets):
            raise ValueError("All axial_offsets must be non-negative")
        if self.include_slot:
            if not self.slot_offsets:
                raise ValueError(
                    "slot_offsets must be non-empty when include_slot=True"
                )
            if any(s < 0.0 for s in self.slot_offsets):
                raise ValueError("All slot_offsets must be non-negative")

        max_recess = M3_SHCS_HEAD_H + max(self.axial_offsets)
        if self.depth <= max_recess + 1.0:
            raise ValueError(
                f"depth ({self.depth} mm) must exceed deepest counterbore "
                f"({max_recess:.2f} mm) by more than 1.0 mm"
            )
        if self.engrave_depth <= 0.0 or self.engrave_depth >= self.depth:
            raise ValueError("engrave_depth must be between 0 and depth")

        # Strictly profile-independent for both include_slot=False and True.
        self.slot_slip_radial: float | None = (
            float(slot_slip_radial) if self.include_slot else None
        )

        # Split radial sweep into balanced rows of at most max_radial_cols.
        self._radial_rows: tuple[tuple[float, ...], ...] = self._split_rows(
            self.radial_diameters, self.max_radial_cols
        )

        # Compute derived layout geometry.
        self._head_bore_dia: float = M3_SHCS_HEAD_DIA + _AXIAL_HEAD_CLEARANCE
        self._shaft_bore_dia: float = M3_CLEARANCE_DIA + _AXIAL_SHAFT_CLEARANCE
        self._margin_x: float = 7.0

        min_wall = 1.0  # minimum ligament between adjacent holes/pockets (mm)
        if len(self.radial_diameters) > 1 and (
            self.radial_pitch <= max(self.radial_diameters) + min_wall
        ):
            raise ValueError(
                f"radial_pitch ({self.radial_pitch} mm) must exceed max "
                f"radial diameter ({max(self.radial_diameters)} mm) + {min_wall} mm"
            )
        if len(self.axial_offsets) > 1 and (
            self.axial_pitch <= self._head_bore_dia + min_wall
        ):
            raise ValueError(
                f"axial_pitch ({self.axial_pitch} mm) must exceed axial head "
                f"bore ({self._head_bore_dia} mm) + {min_wall} mm"
            )
        if self.include_slot and len(self.slot_offsets) > 1:
            assert self.slot_slip_radial is not None
            slot_env = AXLE_HOLE_TIP_TO_TIP + 2.0 * self.slot_slip_radial
            if self.slot_pitch <= slot_env + min_wall:
                raise ValueError(
                    f"slot_pitch ({self.slot_pitch} mm) must exceed slot "
                    f"envelope ({slot_env:.2f} mm) + {min_wall} mm"
                )

        self._compute_layout()

        self._solid: Solid = self._build()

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

    def _compute_layout(self) -> None:
        """Compute block XY envelope and row/label Y coordinates."""
        max_r_cols = max(len(r) for r in self._radial_rows)
        row_r_w = (
            (max_r_cols - 1) * self.radial_pitch
            + max(self.radial_diameters)
            + 2.0 * self._margin_x
        )
        row_a_w = (
            len(self.axial_offsets) * self.axial_pitch
            + self._head_bore_dia
            + 2.0 * self._margin_x
        )
        row_s_w = 0.0
        if self.include_slot:
            assert self.slot_slip_radial is not None
            tip_to_tip = AXLE_HOLE_TIP_TO_TIP + 2.0 * self.slot_slip_radial
            row_s_w = (
                len(self.slot_offsets) * self.slot_pitch
                + tip_to_tip
                + 2.0 * self._margin_x
            )
        self.width: float = max(row_r_w, row_a_w, row_s_w)

        # Left row-header slot lets Z+ / S+ sit once on the left so per-hole
        # markings stay compact (4 chars) and bold without crowding.
        axial_all_xs = self._row_x_coords(
            len(self.axial_offsets) + 1, self.axial_pitch
        )
        self._axial_hdr_x: float = axial_all_xs[0]
        self._axial_xs: list[float] = axial_all_xs[1:]

        self._slot_hdr_x: float = 0.0
        self._slot_xs: list[float] = []
        if self.include_slot:
            slot_all_xs = self._row_x_coords(
                len(self.slot_offsets) + 1, self.slot_pitch
            )
            self._slot_hdr_x = slot_all_xs[0]
            self._slot_xs = slot_all_xs[1:]

        # Row bands stacked cleanly from +Y (top) to -Y (bottom).
        # Each band specifies (band_height, feature_offset_from_band_centre,
        # label_offset_from_band_centre).
        band_specs: list[tuple[str, float, float, float]] = []
        for idx in range(len(self._radial_rows)):
            # Radial row: holes at -2.8, bold label above holes at +3.2.
            band_specs.append((f"radial_{idx}", 15.0, -2.8, 3.2))
        # Axial row: pockets at +2.2, bold label below pockets at -5.2.
        band_specs.append(("axial", 18.0, 2.2, -5.2))
        if self.include_slot:
            # Cross-slot row: slots at +2.2, bold label below slots at -4.8.
            band_specs.append(("slot", 17.0, 2.2, -4.8))

        margin_y = 3.0
        total_bands_h = sum(b[1] for b in band_specs)
        self.length: float = total_bands_h + 2.0 * margin_y

        # Place bands top (+Y) to bottom (-Y), centred at Y = 0.
        cursor_y = self.length / 2.0 - margin_y
        self._radial_row_y: list[float] = []
        self._radial_lbl_y: list[float] = []
        self._axial_row_y: float = 0.0
        self._axial_lbl_y: float = 0.0
        self._slot_row_y: float = 0.0
        self._slot_lbl_y: float = 0.0

        for kind, bh, feat_dy, lbl_dy in band_specs:
            band_cy = cursor_y - bh / 2.0
            if kind.startswith("radial_"):
                self._radial_row_y.append(band_cy + feat_dy)
                self._radial_lbl_y.append(band_cy + lbl_dy)
            elif kind == "axial":
                self._axial_row_y = band_cy + feat_dy
                self._axial_lbl_y = band_cy + lbl_dy
            elif kind == "slot":
                self._slot_row_y = band_cy + feat_dy
                self._slot_lbl_y = band_cy + lbl_dy
            cursor_y -= bh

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
        **kwargs,
    ) -> ProfileCalibrationGauge:
        """Build an optional Stage 2 zoom-in / window-shift gauge.

        Generates deduplicated, sorted sweeps of ``center + k * step`` for
        ``k in [-half_span, +half_span]`` around each Stage 1 reading. Use
        ``step=0.05`` (default) to shift past a Stage 1 boundary, or
        ``step=0.025`` for high-resolution nozzles / resin / CNC. Axial sweeps
        default to ``axial_step=0.20`` (standard FDM layer height) so floors
        stay layer-aligned.
        """
        if step <= 0.0:
            raise ValueError("step must be positive")
        if axial_step <= 0.0:
            raise ValueError("axial_step must be positive")
        if half_span < 0:
            raise ValueError("half_span must be non-negative")

        def _sweep(
            centers: Sequence[float], step_val: float, min_val: float
        ) -> tuple[float, ...]:
            vals: set[float] = set()
            for c in centers:
                for k in range(-half_span, half_span + 1):
                    v = round(float(c) + k * float(step_val), 4)
                    if v >= min_val:
                        vals.add(v)
            return tuple(sorted(vals))

        radial_vals = (
            _sweep(radial_centers, step, min_val=1.0)
            if radial_centers
            else DEFAULT_RADIAL_DIAMETERS
        )
        axial_vals = (
            _sweep((axial_center,), axial_step, min_val=0.0)
            if axial_center is not None
            else DEFAULT_AXIAL_OFFSETS
        )
        effective_include_slot = include_slot or (slot_center is not None)
        slot_vals = (
            _sweep((slot_center,), step, min_val=0.0)
            if slot_center is not None
            else DEFAULT_SLOT_OFFSETS
        )
        return cls(
            radial_diameters=radial_vals,
            axial_offsets=axial_vals,
            include_slot=effective_include_slot,
            slot_offsets=slot_vals,
            slot_slip_radial=slot_slip_radial,
            **kwargs,
        )

    @property
    def solid(self) -> Solid:
        """Return the monolithic calibration block as a backend-neutral Solid."""
        return self._solid

    def _row_x_coords(self, count: int, pitch: float) -> list[float]:
        """Plan-centred X coordinates for *count* evenly spaced features."""
        start_x = -((count - 1) / 2.0) * pitch
        return [start_x + i * pitch for i in range(count)]

    @staticmethod
    def _format_sweep_value(value: float, use_three_dp: bool) -> str:
        """Format a numeric label at 2 dp (or 3 dp for sub-0.01 mm steps)."""
        return f"{value:.3f}" if use_three_dp else f"{value:.2f}"

    def _build(self) -> Solid:
        base = (
            cq.Workplane("XY")
            .rect(self.width, self.length)
            .extrude(self.depth)
            .edges("|Z")
            .chamfer(_CORNER_CHAMFER)
        )

        cutters: list[cq.Workplane] = []
        label_specs: list[tuple[str, tuple[float, float, float]]] = []
        label_z = self.depth - self.engrave_depth / 2.0

        radial_3dp = any(
            abs(round(d, 2) - round(d, 4)) > 1e-6 for d in self.radial_diameters
        )
        axial_3dp = any(
            abs(round(a, 2) - round(a, 4)) > 1e-6 for a in self.axial_offsets
        )
        slot_3dp = any(
            abs(round(s, 2) - round(s, 4)) > 1e-6 for s in self.slot_offsets
        )

        # ── Row(s) 1: M3 radial through-holes ────────────────────────────────
        for row_idx, row_dias in enumerate(self._radial_rows):
            y_hole = self._radial_row_y[row_idx]
            y_lbl = self._radial_lbl_y[row_idx]
            for x, dia in zip(
                self._row_x_coords(len(row_dias), self.radial_pitch), row_dias
            ):
                cutters.append(
                    cq.Workplane("XY", origin=(x, y_hole, -_OVERCUT))
                    .circle(dia / 2.0)
                    .extrude(self.depth + 2.0 * _OVERCUT)
                )
                label_specs.append(
                    (self._format_sweep_value(dia, radial_3dp), (x, y_lbl, label_z))
                )

        # ── Row 2: M3 socket-head counterbore depth sweep (axial) ────────────
        label_specs.append(
            ("Z+", (self._axial_hdr_x, self._axial_row_y, label_z))
        )
        for x, ax in zip(self._axial_xs, self.axial_offsets):
            # Generous through-shank clearance bore
            cutters.append(
                cq.Workplane("XY", origin=(x, self._axial_row_y, -_OVERCUT))
                .circle(self._shaft_bore_dia / 2.0)
                .extrude(self.depth + 2.0 * _OVERCUT)
            )
            # Top-entry counterbore anchored at exact floor Z = depth - recess,
            # overcut only upward into +Z waste air.
            recess_depth = M3_SHCS_HEAD_H + ax
            floor_z = self.depth - recess_depth
            cutters.append(
                cq.Workplane("XY", origin=(x, self._axial_row_y, floor_z))
                .circle(self._head_bore_dia / 2.0)
                .extrude(recess_depth + _OVERCUT)
            )
            label_specs.append(
                (self._format_sweep_value(ax, axial_3dp), (x, self._axial_lbl_y, label_z))
            )

        # ── Row 3 (opt-in): Lego Technic '+' cross-slot sweep (slip.slot) ────
        if self.include_slot:
            assert self.slot_slip_radial is not None
            label_specs.append(
                ("S+", (self._slot_hdr_x, self._slot_row_y, label_z))
            )
            for x, sl in zip(self._slot_xs, self.slot_offsets):
                slot_prof = ToleranceProfile(
                    name=f"slot_sweep_{sl:.4f}",
                    free=FitGrade(radial=0.0, axial=0.0, slot=0.0),
                    slip=FitGrade(
                        radial=self.slot_slip_radial, axial=0.0, slot=sl
                    ),
                    press=FitGrade(radial=0.0, axial=0.0, slot=0.0),
                )
                cross = (
                    TechnicAxleHole(
                        depth=self.depth + 2.0 * _OVERCUT,
                        fit="slip",
                        profile=slot_prof,
                    )
                    .to_cutter()
                    .translate((x, self._slot_row_y, -_OVERCUT))
                    .to_cadquery()
                )
                cutters.append(cross)
                label_specs.append(
                    (self._format_sweep_value(sl, slot_3dp), (x, self._slot_lbl_y, label_z))
                )

        # Single combined boolean cut for all holes/pockets/slots.
        compound_cutter = cutters[0]
        for cutter in cutters[1:]:
            compound_cutter = compound_cutter.union(cutter)
        base = base.cut(compound_cutter)

        any_3dp = radial_3dp or axial_3dp or slot_3dp
        effective_fontsize = (
            min(self.label_fontsize, _LABEL_FONTSIZE_3DP_CAP)
            if any_3dp
            else self.label_fontsize
        )
        engraving = engraved_labels(
            label_specs,
            fontsize=effective_fontsize,
            depth=self.engrave_depth,
            labels=self.labels,
            kind=self.label_kind,
        )
        if engraving is not None:
            base = base.cut(engraving)

        result = Solid.from_native(base)
        assert result.solid_count == 1, (
            f"Expected single solid, got {result.solid_count}"
        )
        return result
