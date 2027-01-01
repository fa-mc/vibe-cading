# SPDX-License-Identifier: Apache-2.0

"""Parametric Gridfinity modular storage bin (native ``build123d``).

Implements :class:`~vibe_cading.protocols.PartProtocol` (``.solid -> Solid``)
following the Zack Freedman 42 mm Gridfinity grid specification with multi-cell
stepped 45-degree base feet, tolerance-profile-driven 6×2 mm magnet pockets
(:class:`~vibe_cading.mechanical.magnets.DiscMagnet`), optional 45-degree
printable stacking lip, internal compartment dividers, front curved finger
scoop, and 45-degree printable top label shelf.

Coordinate system
-----------------
* Centered in X and Y around ``(0, 0)``: exterior footprint spans
  ``(42.0 * units_x - 0.5) × (42.0 * units_y - 0.5)`` mm with ``R = 3.75`` mm
  outer corner radii.
* ``Z = 0``: flat bottom contact plane of the stepped 42×42 mm base feet
  (print-bed plane).
* ``Z = 7.0 * height_units``: nominal bin body height (stacking seat plane).
* ``-Y``: front wall (carrying the curved interior finger scoop).
* ``+Y``: rear wall (carrying the 45-degree top label shelf, facing forward
  toward the user and clear of the finger scoop).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from vibe_cading._b123d_utils import require_build123d, rounded_box_b123d
from vibe_cading.design.intent import (
    BBoxSelector,
    CylinderSelector,
    FeatureConstraint,
    FeatureIntent,
    GeometryRef,
    LayerHeightRange,
    LoadCase,
    ManufacturingIntent,
    MaterialRecommendation,
    OrientationCandidate,
    OrientationIntent,
    PartIdentity,
    PlaneFaceSelector,
    Provenance,
    ServiceEnvironment,
    StructuralIntent,
)
from vibe_cading.geometry import Solid
from vibe_cading.mechanical._intent_helpers import (
    bbox_tuple,
    fdm_slicing_hints,
    functional_material_intent,
    r6,
    tolerance_contract_from_profile,
)
from vibe_cading.print_settings import ProfileSpec, ToleranceProfile, resolve_profile
from vibe_cading.protocols import AssemblyPiece

if TYPE_CHECKING:
    pass

_API_RELATIONS = {
    "GridfinityBin": {
        "related_classes": ["DiscMagnet"],
        "mating_plane": (
            "Centered in XY on 42 mm Gridfinity grid; base foot bed plane at Z=0; "
            "upper stacking seat plane at Z=7.0*height_units"
        ),
    },
}

# Authentic Gridfinity nominal constants (mm).
GRID_PITCH: float = 42.0
GRID_CLEARANCE: float = 0.5         # 0.25 mm clearance per side on 42 mm baseplate
CELL_NOMINAL_SIZE: float = GRID_PITCH - GRID_CLEARANCE  # 41.5 mm
OUTER_CORNER_R: float = 3.75
HEIGHT_UNIT: float = 7.0

# Stepped 45-degree base foot profile (per 42x42 mm cell, Z in [0.0, 4.75] mm).
_FOOT_LOWER_CHAMFER_H: float = 0.80     # Z: 0.00 -> 0.80 (45 deg)
_FOOT_VERTICAL_H: float = 1.80          # Z: 0.80 -> 2.60 (vertical)
_FOOT_UPPER_CHAMFER_H: float = 2.15     # Z: 2.60 -> 4.75 (45 deg)
_FOOT_TOTAL_H: float = _FOOT_LOWER_CHAMFER_H + _FOOT_VERTICAL_H + _FOOT_UPPER_CHAMFER_H  # 4.75 mm
_FOOT_BOTTOM_INSET: float = _FOOT_LOWER_CHAMFER_H + _FOOT_UPPER_CHAMFER_H  # 2.95 mm
_FOOT_MID_INSET: float = _FOOT_UPPER_CHAMFER_H  # 2.15 mm

# Magnet pocket spacing per 42x42 mm cell (26 mm center-to-center -> +/-13 mm).
_MAGNET_HALF_PITCH: float = 13.0

# Bin structural & interior constants.
_WALL_THICKNESS: float = 1.80           # 4 x 0.45 mm extrusion widths (true 45-deg 1U lip ramp for all profiles)
_FLOOR_Z: float = 5.80                  # 1.05 mm (> 0.90 mm SC1) above foot bridge, >= 3.55 mm above magnets
_DIVIDER_THICKNESS: float = 1.20
_MIN_COMPARTMENT_SPAN: float = 4.0      # Minimum usable compartment width (mm)
_LIP_TOP_FLAT: float = 0.90             # 2 x 0.45 mm extrusion lines (no feather edge)
_LABEL_TAB_NOMINAL_DEPTH: float = 12.0  # Standard 12 mm label tape width
_LABEL_TAB_TIP_H: float = 0.80          # Blunt front edge (no feather edge)
_SCOOP_NOMINAL_RADIUS: float = 10.0
_BOOLEAN_OVERLAP: float = 0.25


def _validate_int_param(value: object, name: str, *, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer >= {minimum} (got {value!r})")
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum} (got {value})")
    return value


class GridfinityBin:
    """Parametric monolithic Gridfinity 42 mm modular storage bin.

    Parameters
    ----------
    units_x:
        Bin width in 42 mm Gridfinity grid units (``>= 1``; default ``2``).
    units_y:
        Bin depth in 42 mm Gridfinity grid units (``>= 1``; default ``1``).
    height_units:
        Bin body height in 7 mm Gridfinity height units (``>= 1``; default ``3``).
    dividers_x:
        Number of internal divider walls splitting the X span into
        ``dividers_x + 1`` compartments (``>= 0``; default ``0``).
    dividers_y:
        Number of internal divider walls splitting the Y span into
        ``dividers_y + 1`` compartments (``>= 0``; default ``0``).
    stacking_lip:
        When ``True`` (default), add a 45-degree printable Gridfinity stacking
        lip sized with ``profile.free.radial`` clearance so upper bins nest
        cleanly with zero overlap.
    magnet_holes:
        When ``True`` (default), cut 4 corner 6×2 mm disc magnet pockets per
        42×42 mm base cell using :meth:`DiscMagnet.d6x2().to_cutter`.
    finger_scoop:
        When ``True`` (default), add a curved inner finger scoop along the front
        (``-Y``) floor edge of each Y compartment for small-part retrieval.
        Gracefully omitted on shallow ``height_units=1`` bins where cavity
        height cannot accommodate a functional radius.
    label_tab:
        When ``True`` (default), add a 45-degree printable top angled label
        shelf along the rear (``+Y``) inner wall facing forward toward the user.
        Gracefully omitted on shallow ``height_units=1`` bins.
    profile:
        Tolerance profile (``ToleranceProfile | str | None``). ``None`` resolves
        via :func:`~vibe_cading.print_settings.resolve_profile`.

    Notes
    -----
    On multi-cell bins with both ``units_x >= 2`` and ``units_y >= 2``, the
    authentic 41.5 mm Gridfinity base feet leave a 0.50 mm ``+``-shaped seam at
    ``Z = 4.75`` mm touching all four outer walls; conservative single-direction
    bridge checkers (``dfam_check.check_bridges``) may flag this intersecting
    seam as ``free_edge_blocks_strands`` even though every local gap is tiny
    and prints cleanly without supports.
    """

    def __init__(
        self,
        units_x: int = 2,
        units_y: int = 1,
        height_units: int = 3,
        dividers_x: int = 0,
        dividers_y: int = 0,
        stacking_lip: bool = True,
        magnet_holes: bool = True,
        finger_scoop: bool = True,
        label_tab: bool = True,
        profile: ProfileSpec = None,
    ) -> None:
        self.units_x: int = _validate_int_param(units_x, "units_x", minimum=1)
        self.units_y: int = _validate_int_param(units_y, "units_y", minimum=1)
        self.height_units: int = _validate_int_param(height_units, "height_units", minimum=1)
        self.dividers_x: int = _validate_int_param(dividers_x, "dividers_x", minimum=0)
        self.dividers_y: int = _validate_int_param(dividers_y, "dividers_y", minimum=0)

        for flag_name, flag_val in (
            ("stacking_lip", stacking_lip),
            ("magnet_holes", magnet_holes),
            ("finger_scoop", finger_scoop),
            ("label_tab", label_tab),
        ):
            if not isinstance(flag_val, bool):
                raise ValueError(f"{flag_name} must be a bool (got {flag_val!r})")

        self.stacking_lip: bool = stacking_lip
        self.magnet_holes: bool = magnet_holes
        self.finger_scoop: bool = finger_scoop
        self.label_tab: bool = label_tab
        self._profile: ProfileSpec = profile
        self._resolved_profile: ToleranceProfile = resolve_profile(profile)

        # Derived Gridfinity dimensions (pure math, zero kernel imports).
        self.outer_x: float = GRID_PITCH * self.units_x - GRID_CLEARANCE
        self.outer_y: float = GRID_PITCH * self.units_y - GRID_CLEARANCE
        self.body_height: float = HEIGHT_UNIT * self.height_units
        self.wall_thickness: float = _WALL_THICKNESS
        self.floor_z: float = _FLOOR_Z
        self.inner_x: float = self.outer_x - 2.0 * self.wall_thickness
        self.inner_y: float = self.outer_y - 2.0 * self.wall_thickness
        self.inner_r: float = max(0.5, OUTER_CORNER_R - self.wall_thickness)

        # Validate compartment spacing against divider count.
        self._compartment_x: float = (
            self.inner_x - self.dividers_x * _DIVIDER_THICKNESS
        ) / (self.dividers_x + 1)
        self._compartment_y: float = (
            self.inner_y - self.dividers_y * _DIVIDER_THICKNESS
        ) / (self.dividers_y + 1)
        if self._compartment_x < _MIN_COMPARTMENT_SPAN:
            raise ValueError(
                f"dividers_x={self.dividers_x} leaves only {self._compartment_x:.2f} mm per "
                f"X compartment in a {self.units_x}U bin (minimum {_MIN_COMPARTMENT_SPAN} mm)"
            )
        if self._compartment_y < _MIN_COMPARTMENT_SPAN:
            raise ValueError(
                f"dividers_y={self.dividers_y} leaves only {self._compartment_y:.2f} mm per "
                f"Y compartment in a {self.units_y}U bin (minimum {_MIN_COMPARTMENT_SPAN} mm)"
            )

        # Stacking lip dimensions derived from ToleranceProfile so upper bins
        # seat at Z = body_height (and gravity-seat down to body_height - clr_lip)
        # with exact uniform radial clearance.
        clr_lip = min(0.45, max(0.0, self._resolved_profile.free.radial))
        self._clr_lip: float = clr_lip
        self._lip_d_top: float = _LIP_TOP_FLAT
        self._lip_d_vert: float = _FOOT_MID_INSET - clr_lip
        self._lip_d_bot: float = _FOOT_BOTTOM_INSET - clr_lip
        self._lip_height: float = (
            _FOOT_LOWER_CHAMFER_H
            + _FOOT_VERTICAL_H
            + max(0.0, self._lip_d_vert - self._lip_d_top)
        )
        self.total_height: float = (
            self.body_height + self._lip_height if self.stacking_lip else self.body_height
        )

        self._solid: Solid | None = None

    @property
    def tolerance(self) -> ToleranceProfile:
        """Resolved :class:`ToleranceProfile` for this bin instance."""
        return self._resolved_profile

    @property
    def solid(self) -> Solid:
        """Lazy-built monolithic Gridfinity bin :class:`Solid`."""
        if self._solid is None:
            self._solid = self._build()
        return self._solid

    def _cell_centers(self) -> list[tuple[float, float]]:
        xs = [(i - (self.units_x - 1) / 2.0) * GRID_PITCH for i in range(self.units_x)]
        ys = [(j - (self.units_y - 1) / 2.0) * GRID_PITCH for j in range(self.units_y)]
        return [(cx, cy) for cx in xs for cy in ys]

    def _build_single_foot(self) -> Solid:
        """Build one 42x42 mm stepped 45-degree Gridfinity base foot at (0, 0, 0..4.75)."""
        bd = require_build123d("GridfinityBin")

        w0 = CELL_NOMINAL_SIZE - 2.0 * _FOOT_BOTTOM_INSET   # 35.6 mm
        r0 = OUTER_CORNER_R - _FOOT_BOTTOM_INSET            # 0.80 mm
        w1 = CELL_NOMINAL_SIZE - 2.0 * _FOOT_MID_INSET      # 37.2 mm
        r1 = OUTER_CORNER_R - _FOOT_MID_INSET               # 1.60 mm
        w2 = CELL_NOMINAL_SIZE                              # 41.5 mm
        r2 = OUTER_CORNER_R                                 # 3.75 mm

        z0 = 0.0
        z1 = _FOOT_LOWER_CHAMFER_H                          # 0.80
        z2 = z1 + _FOOT_VERTICAL_H                          # 2.60
        z3 = _FOOT_TOTAL_H                                  # 4.75

        with bd.BuildPart() as lo_bp:
            with bd.BuildSketch(bd.Plane.XY.offset(z0)):
                bd.RectangleRounded(w0, w0, r0)
            with bd.BuildSketch(bd.Plane.XY.offset(z1)):
                bd.RectangleRounded(w1, w1, r1)
            bd.loft(ruled=True)

        with bd.BuildPart() as mid_bp:
            with bd.BuildSketch(bd.Plane.XY.offset(z1)):
                bd.RectangleRounded(w1, w1, r1)
            bd.extrude(amount=_FOOT_VERTICAL_H)

        with bd.BuildPart() as hi_bp:
            with bd.BuildSketch(bd.Plane.XY.offset(z2)):
                bd.RectangleRounded(w1, w1, r1)
            with bd.BuildSketch(bd.Plane.XY.offset(z3)):
                bd.RectangleRounded(w2, w2, r2)
            bd.loft(ruled=True)

        foot = Solid.from_native(lo_bp).union(Solid.from_native(mid_bp)).union(
            Solid.from_native(hi_bp)
        )
        return foot

    def _build_cavity_cutter(self) -> Solid:
        """Build the interior bin cavity cutter (including 45-degree stacking lip cavity)."""
        bd = require_build123d("GridfinityBin")

        if not self.stacking_lip:
            return rounded_box_b123d(
                self.inner_x,
                self.inner_y,
                self.body_height - self.floor_z + 2.0,
                self.inner_r,
                center=(0.0, 0.0, self.floor_z),
            )

        # Profile stations along Z from floor up through top of stacking lip:
        #   floor_z -> z_ramp_lo: straight inner wall (inset = wall_thickness)
        #   z_ramp_lo -> body_height: 45-deg support bevel inward to d_bot
        #   body_height -> body_height + 0.80: 45-deg lower lip bevel outward to d_vert
        #   +0.80 -> +2.60: vertical stacking guide at d_vert
        #   +2.60 -> total_height: 45-deg upper lip bevel outward to d_top
        ramp_h = max(0.0, self._lip_d_bot - self.wall_thickness)
        z_ramp_lo = max(self.floor_z + 0.05, self.body_height - ramp_h)
        z_lip0 = self.body_height
        z_lip1 = z_lip0 + _FOOT_LOWER_CHAMFER_H
        z_lip2 = z_lip1 + _FOOT_VERTICAL_H
        z_lip3 = self.total_height

        def _dims_at_inset(d: float) -> tuple[float, float, float]:
            sx = self.outer_x - 2.0 * d
            sy = self.outer_y - 2.0 * d
            sr = max(0.4, OUTER_CORNER_R - d)
            return sx, sy, sr

        def _loft_section(za: float, da: float, zb: float, db: float) -> Solid:
            sxa, sya, sra = _dims_at_inset(da)
            sxb, syb, srb = _dims_at_inset(db)
            with bd.BuildPart() as bp:
                with bd.BuildSketch(bd.Plane.XY.offset(za)):
                    bd.RectangleRounded(sxa, sya, sra)
                with bd.BuildSketch(bd.Plane.XY.offset(zb)):
                    bd.RectangleRounded(sxb, syb, srb)
                bd.loft(ruled=True)
            return Solid.from_native(bp)

        parts: list[Solid] = []
        # 1. Main lower straight cavity up to z_ramp_lo.
        parts.append(
            rounded_box_b123d(
                self.inner_x,
                self.inner_y,
                z_ramp_lo - self.floor_z,
                self.inner_r,
                center=(0.0, 0.0, self.floor_z),
            )
        )
        # 2. 45-degree underside support bevel (inner wall -> d_bot at body_height).
        parts.append(_loft_section(z_ramp_lo, self.wall_thickness, z_lip0, self._lip_d_bot))
        # 3. 45-degree lower lip bevel (d_bot -> d_vert).
        parts.append(_loft_section(z_lip0, self._lip_d_bot, z_lip1, self._lip_d_vert))
        # 4. Vertical lip guide wall (d_vert).
        sxv, syv, srv = _dims_at_inset(self._lip_d_vert)
        parts.append(
            rounded_box_b123d(sxv, syv, _FOOT_VERTICAL_H, srv, center=(0.0, 0.0, z_lip1))
        )
        # 5. 45-degree upper lip bevel (d_vert -> d_top), plus top overcut past total_height.
        if z_lip3 > z_lip2 + 1e-6:
            parts.append(_loft_section(z_lip2, self._lip_d_vert, z_lip3, self._lip_d_top))
        sxt, syt, srt = _dims_at_inset(self._lip_d_top)
        parts.append(rounded_box_b123d(sxt, syt, 2.0, srt, center=(0.0, 0.0, z_lip3)))

        cav = parts[0]
        for seg in parts[1:]:
            cav = cav.union(seg)
        return cav

    def _build_dividers(self, inner_clip: Solid) -> Solid | None:
        if self.dividers_x == 0 and self.dividers_y == 0:
            return None
        bd = require_build123d("GridfinityBin")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

        # Keep divider tops cleanly below gravity-seated upper bins (body_height - clr_lip).
        base_drop = 0.4 if self.height_units >= 2 else 0.2
        seat_drop = max(base_drop, self._clr_lip + 0.15) if self.stacking_lip else base_drop
        div_top_z = self.body_height - seat_drop
        div_z0 = self.floor_z - _BOOLEAN_OVERLAP
        div_h = div_top_z - div_z0
        if div_h <= 0.3:
            return None

        divs: list[Solid] = []
        for i in range(self.dividers_x):
            x_pos = (
                -self.inner_x / 2.0
                + (i + 1) * self._compartment_x
                + (i + 0.5) * _DIVIDER_THICKNESS
            )
            divs.append(
                Solid.from_native(
                    bd.Pos(x_pos, 0.0, div_z0)
                    * bd.Box(
                        _DIVIDER_THICKNESS,
                        self.inner_y + 2.0 * _BOOLEAN_OVERLAP,
                        div_h,
                        align=align_min,
                    )
                )
            )
        for j in range(self.dividers_y):
            y_pos = (
                -self.inner_y / 2.0
                + (j + 1) * self._compartment_y
                + (j + 0.5) * _DIVIDER_THICKNESS
            )
            divs.append(
                Solid.from_native(
                    bd.Pos(0.0, y_pos, div_z0)
                    * bd.Box(
                        self.inner_x + 2.0 * _BOOLEAN_OVERLAP,
                        _DIVIDER_THICKNESS,
                        div_h,
                        align=align_min,
                    )
                )
            )

        combined = divs[0]
        for d in divs[1:]:
            combined = combined.union(d)
        return combined.intersect(inner_clip)

    def _build_finger_scoops(self, inner_clip: Solid) -> Solid | None:
        if not self.finger_scoop:
            return None
        bd = require_build123d("GridfinityBin")

        z_top_avail = self.body_height - (
            max(0.4, self._lip_d_bot - self.wall_thickness) if self.stacking_lip else 0.4
        )
        cavity_h = z_top_avail - self.floor_z
        r_scoop = min(
            _SCOOP_NOMINAL_RADIUS,
            max(0.0, cavity_h - 1.5),
            self.inner_y * 0.35,
            self._compartment_y * 0.40,
        )
        if r_scoop < 1.5:
            return None

        # Concave quarter-cylinder scoop along the -Y floor corner of each Y compartment.
        # Built in Plane.YZ (local X=+Y, local Y=+Z, normal=+X) and extruded along X.
        x_span = self.inner_x + 2.0 * _BOOLEAN_OVERLAP
        scoops: list[Solid] = []
        for j in range(self.dividers_y + 1):
            y_wall = -self.inner_y / 2.0 + j * (self._compartment_y + _DIVIDER_THICKNESS)
            y0 = y_wall - _BOOLEAN_OVERLAP
            z0 = self.floor_z - _BOOLEAN_OVERLAP
            yc = y_wall + r_scoop
            zc = self.floor_z + r_scoop

            with bd.BuildPart() as bp:
                with bd.BuildSketch(bd.Plane.YZ):
                    with bd.Locations((y0 + (r_scoop + _BOOLEAN_OVERLAP) / 2.0, z0 + (r_scoop + _BOOLEAN_OVERLAP) / 2.0)):
                        bd.Rectangle(r_scoop + _BOOLEAN_OVERLAP, r_scoop + _BOOLEAN_OVERLAP)
                    with bd.Locations((yc, zc)):
                        bd.Circle(r_scoop, mode=bd.Mode.SUBTRACT)
                bd.extrude(amount=x_span / 2.0, both=True)
            scoops.append(Solid.from_native(bp))

        combined = scoops[0]
        for sc in scoops[1:]:
            combined = combined.union(sc)
        return combined.intersect(inner_clip)

    def _build_label_tab(self, inner_clip: Solid) -> Solid | None:
        if not self.label_tab:
            return None
        bd = require_build123d("GridfinityBin")

        # Keep label shelf top below gravity-seated upper bins (body_height - clr_lip)
        # while staying on the 0.20 mm layer grid for standard profiles (0.6 mm drop).
        seat_drop = max(0.6, self._clr_lip + 0.15) if self.stacking_lip else 0.6
        z_top = self.body_height - seat_drop
        cavity_h = z_top - self.floor_z
        tab_depth = min(
            _LABEL_TAB_NOMINAL_DEPTH,
            max(0.0, cavity_h - _LABEL_TAB_TIP_H - 1.0),
            self.inner_y * 0.35,
            self._compartment_y * 0.45,
        )
        if tab_depth < 2.0:
            return None

        # 45-degree self-supporting underside sloping down from front tip to +Y rear wall.
        y_wall = self.inner_y / 2.0
        y_back = y_wall + _BOOLEAN_OVERLAP
        y_tip = y_wall - tab_depth
        z_tip_bot = z_top - _LABEL_TAB_TIP_H
        z_wall_bot = z_tip_bot - (y_back - y_tip)

        # Plane.YZ has local X=+Y, local Y=+Z, normal=+X.
        pts_yz = [
            (y_tip, z_top),
            (y_back, z_top),
            (y_back, z_wall_bot),
            (y_tip, z_tip_bot),
        ]
        x_span = self.inner_x + 2.0 * _BOOLEAN_OVERLAP
        with bd.BuildPart() as bp:
            with bd.BuildSketch(bd.Plane.YZ):
                bd.Polygon(*pts_yz, align=None)
            bd.extrude(amount=x_span / 2.0, both=True)

        return Solid.from_native(bp).intersect(inner_clip)

    def _cut_magnet_holes(self, body: Solid) -> Solid:
        from vibe_cading.mechanical.magnets import DiscMagnet

        bd = require_build123d("GridfinityBin")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        mag = DiscMagnet.d6x2()
        raw_pocket = mag.to_cutter(profile=self._resolved_profile)
        # Add 0.10 mm downward entry overcut past Z=0 so the bottom face breaks cleanly
        # while keeping the blind ceiling strictly at Z = 2.0 + profile.slip.axial.
        r_mag = (mag.diameter / 2.0) + self._resolved_profile.slip.radial
        entry_cap = Solid.from_native(
            bd.Pos(0.0, 0.0, -0.10) * bd.Cylinder(radius=r_mag, height=0.15, align=align_min)
        )
        pocket = raw_pocket.union(entry_cap)

        cutters: list[Solid] = []
        for cx, cy in self._cell_centers():
            for sx in (-1.0, 1.0):
                for sy in (-1.0, 1.0):
                    cutters.append(
                        pocket.translate(
                            (cx + sx * _MAGNET_HALF_PITCH, cy + sy * _MAGNET_HALF_PITCH, 0.0)
                        )
                    )

        all_pockets = Solid.compound(cutters)
        return body.cut(all_pockets)

    def _build(self) -> Solid:
        # 1. Build multi-cell stepped 45-degree base feet (Z in [0.0, 4.75]).
        foot_proto = self._build_single_foot()
        feet_list = [foot_proto.translate((cx, cy, 0.0)) for cx, cy in self._cell_centers()]
        body = feet_list[0]
        for foot in feet_list[1:]:
            body = body.union(foot)

        # 2. Union unified main bin body from Z = 4.75 up to total_height.
        upper_outer = rounded_box_b123d(
            self.outer_x,
            self.outer_y,
            self.total_height - _FOOT_TOTAL_H,
            OUTER_CORNER_R,
            center=(0.0, 0.0, _FOOT_TOTAL_H),
        )
        body = body.union(upper_outer)

        # 3. Cut interior cavity (with 45-degree stacking lip profile when enabled).
        body = body.cut(self._build_cavity_cutter())

        # Clipping envelope for internal additions (dividers, finger scoop, label tab):
        # overlaps inner walls by _BOOLEAN_OVERLAP while staying strictly inside outer walls.
        inner_clip = rounded_box_b123d(
            self.inner_x + 2.0 * _BOOLEAN_OVERLAP,
            self.inner_y + 2.0 * _BOOLEAN_OVERLAP,
            self.body_height - self.floor_z + 2.0 * _BOOLEAN_OVERLAP,
            self.inner_r + _BOOLEAN_OVERLAP,
            center=(0.0, 0.0, self.floor_z - _BOOLEAN_OVERLAP),
        )

        # 4. Internal compartment dividers.
        dividers = self._build_dividers(inner_clip)
        if dividers is not None:
            body = body.union(dividers)

        # 5. Front (-Y) curved finger scoops.
        scoops = self._build_finger_scoops(inner_clip)
        if scoops is not None:
            body = body.union(scoops)

        # 6. Rear (+Y) 45-degree printable top label shelf.
        tab = self._build_label_tab(inner_clip)
        if tab is not None:
            body = body.union(tab)

        # 7. Base cell 6x2 mm magnet pockets.
        if self.magnet_holes:
            body = self._cut_magnet_holes(body)

        assert body.solid_count == 1, (
            f"GridfinityBin expected 1 solid, got {body.solid_count}"
        )
        return body

    def manufacturing_intent(self) -> ManufacturingIntent:
        """Return validated ``ManufacturingIntent`` v1.0 for this Gridfinity bin."""
        prof = self.tolerance
        bb = self.solid.bounding_box()
        bb_min, bb_max = bbox_tuple(bb)

        features: list[FeatureIntent] = [
            FeatureIntent(
                id="gridfinity_base_feet",
                label="Stepped 45-degree Gridfinity 42 mm base feet",
                kind="mating_plane",
                fit_grade="free",
                selector=BBoxSelector(
                    min_mm=(r6(-self.outer_x / 2.0), r6(-self.outer_y / 2.0), 0.0),
                    max_mm=(r6(self.outer_x / 2.0), r6(self.outer_y / 2.0), r6(_FOOT_TOTAL_H)),
                ),
                constraints=(
                    FeatureConstraint(
                        rule="no_supports",
                        strength="must",
                        reason="45-degree stepped Gridfinity base bevels print 100% support-free off Z=0.",
                    ),
                    FeatureConstraint(
                        rule="precise_wall",
                        strength="must",
                        reason="Accurate 41.5 mm foot geometry ensures clean drop-in fit on standard 42 mm baseplates.",
                    ),
                    FeatureConstraint(
                        rule="no_seam",
                        strength="prefer",
                        reason="Avoid Z-seam ridges on mating baseplate foot bevels.",
                    ),
                ),
            ),
        ]

        if self.stacking_lip:
            features.append(
                FeatureIntent(
                    id="gridfinity_stacking_lip",
                    label="45-degree Gridfinity upper stacking lip",
                    kind="mating_plane",
                    fit_grade="free",
                    selector=BBoxSelector(
                        min_mm=(
                            r6(-self.outer_x / 2.0),
                            r6(-self.outer_y / 2.0),
                            r6(self.body_height),
                        ),
                        max_mm=(
                            r6(self.outer_x / 2.0),
                            r6(self.outer_y / 2.0),
                            r6(self.total_height),
                        ),
                    ),
                    constraints=(
                        FeatureConstraint(
                            rule="no_supports",
                            strength="must",
                            reason="45-degree internal stacking lip bevels print support-free.",
                        ),
                        FeatureConstraint(
                            rule="precise_wall",
                            strength="must",
                            reason="Profile-cleared lip profile nests stacked Gridfinity bins without binding.",
                        ),
                        FeatureConstraint(
                            rule="no_seam",
                            strength="prefer",
                            reason="Avoid Z-seam blobs along the upper stacking seat.",
                        ),
                    ),
                )
            )

        if self.magnet_holes:
            r_mag = 3.0 + float(prof.slip.radial)
            d_mag = 2.0 + float(prof.slip.axial)
            for cell_idx, (cx, cy) in enumerate(self._cell_centers(), start=1):
                m_idx = 0
                for sx in (-1.0, 1.0):
                    for sy in (-1.0, 1.0):
                        m_idx += 1
                        features.append(
                            FeatureIntent(
                                id=f"magnet_pocket_c{cell_idx}_{m_idx}",
                                label=f"6x2 mm base magnet pocket (cell {cell_idx} #{m_idx})",
                                kind="mating_bore",
                                fit_grade="slip",
                                selector=CylinderSelector(
                                    origin_mm=(
                                        r6(cx + sx * _MAGNET_HALF_PITCH),
                                        r6(cy + sy * _MAGNET_HALF_PITCH),
                                        0.0,
                                    ),
                                    axis=(0.0, 0.0, 1.0),
                                    radius_mm=r6(r_mag),
                                    length_mm=r6(d_mag),
                                ),
                                constraints=(
                                    FeatureConstraint(
                                        rule="no_supports",
                                        strength="must",
                                        reason="Small 6 mm circular magnet pocket roofs bridge cleanly without supports.",
                                    ),
                                    FeatureConstraint(
                                        rule="precise_wall",
                                        strength="must",
                                        reason="Preserves slip-fit radial clearance for 6x2 mm disc magnets.",
                                    ),
                                ),
                            )
                        )

        return ManufacturingIntent(
            part=PartIdentity(
                name=f"gridfinity_bin_{self.units_x}x{self.units_y}x{self.height_units}u",
                title=f"Gridfinity Bin ({self.units_x}x{self.units_y}x{self.height_units}U)",
                summary=(
                    f"Monolithic {self.units_x}x{self.units_y}x{self.height_units}U "
                    "Gridfinity 42 mm modular storage bin."
                ),
                tags=(
                    "gridfinity",
                    "storage",
                    "bin",
                    f"{self.units_x}x{self.units_y}u",
                ),
            ),
            geometry_ref=GeometryRef(
                bbox_min_mm=bb_min,
                bbox_max_mm=bb_max,
                body_count=1,
            ),
            tolerances=tolerance_contract_from_profile(
                prof,
                layer_height_mm=0.20,
                # Stepped outer base feet have 45-deg mating bevels on Z=0, but
                # 6x2 mm magnet pockets open sharply at Z=0 without entry relief.
                elephant_foot_relief_modeled=(not self.magnet_holes),
            ),
            environment=ServiceEnvironment(
                service_temp_continuous_c=25.0,
                service_temp_peak_c=35.0,
                load_type="static",
                uv_outdoor=False,
                moisture_exposure="indoor_dry",
                chemical_exposure=("none",),
                flex_required=False,
            ),
            material=functional_material_intent(
                recommended=(
                    MaterialRecommendation(
                        family="PLA",
                        strength="prefer",
                        reason="Crisp dimensional accuracy on the 42 mm Gridfinity grid with minimal warping.",
                        rule_ref="material-selection:MAT3",
                    ),
                    MaterialRecommendation(
                        family="PLA+",
                        strength="prefer",
                        reason="Higher impact toughness for dropped tool/hardware bins.",
                        rule_ref="material-selection:MAT3",
                    ),
                    MaterialRecommendation(
                        family="PETG",
                        strength="prefer",
                        reason="Workshop durability and oil/grease chemical resistance.",
                        rule_ref="material-selection:MAT3,MAT4",
                    ),
                ),
                drying_recommended=False,
            ),
            orientation=OrientationIntent(
                candidates=(
                    OrientationCandidate(
                        up_axis=(0.0, 0.0, 1.0),
                        bed_face=PlaneFaceSelector(
                            point_mm=(0.0, 0.0, 0.0),
                            normal=(0.0, 0.0, -1.0),
                            tolerance_mm=0.1,
                        ),
                        strength="must",
                        reason=(
                            "Print upright on Z=0 stepped 45-degree Gridfinity base feet so "
                            "feet, stacking lip, label shelf, and magnet pockets print support-free."
                        ),
                        rule_ref="dfam-fdm:O1",
                    ),
                ),
                allow_auto_reorient=False,
                adhesion_hint="skirt",
            ),
            structural=StructuralIntent(
                safety_factor=2.0,
                min_wall_thickness_mm=1.35,
                min_wall_loops=3,
                min_top_bottom_thickness_mm=0.8,
                min_infill_pct=15.0,
                preferred_infill_patterns=("gyroid", "grid", "lightning"),
                load_cases=(
                    LoadCase(
                        label="gridfinity_vertical_stacking",
                        kind="compression",
                        axis=(0.0, 0.0, 1.0),
                        duty="static",
                        reason="Supports stacked upper Gridfinity bins and stored hardware weight.",
                        rule_ref="structural-integrity:ST1",
                    ),
                ),
            ),
            features=tuple(features),
            slicing_hints=fdm_slicing_hints(
                layer_height_mm=LayerHeightRange(min_mm=0.16, target_mm=0.20, max_mm=0.28),
                support_reason=(
                    "100% support-free upright on Z=0: 45-degree stepped base feet, "
                    "45-degree stacking lip, 45-degree rear label shelf, and bridged 6x2 mm magnet pockets"
                    + (
                        " (multi-row Z=4.75 mm inter-foot valleys are narrow bridged "
                        "channels that trigger dfam_check C2's conservative "
                        "free_edge_blocks_strands heuristic, recorded as a known C2 "
                        "exception because they print cleanly without supports)."
                        if self.units_x > 1 and self.units_y > 1
                        else "."
                    )
                ),
                seam_policy="rear",
                scarf_seam="forbid",
                wall_order="inner_outer",
            ),
            provenance=Provenance(
                generator="vibe-cading",
                model_fqn="vibe_cading.mechanical.enclosures.gridfinity_bin.GridfinityBin",
            ),
        )

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Return a viewer-ready demo of the Gridfinity bin."""
        if kwargs:
            return [(cls(**kwargs).solid, "GridfinityBin", "teal")]
        bin_2x1 = cls(units_x=2, units_y=1, height_units=3, dividers_x=1)
        return [(bin_2x1.solid, "GridfinityBin_2x1x3U", "teal")]
