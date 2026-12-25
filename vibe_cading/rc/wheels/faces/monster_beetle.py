# SPDX-License-Identifier: Apache-2.0

"""Classic Tamiya Monster Beetle–inspired wheel face (basher) & faceplate (modular).

Provides two classes sharing the authentic dual-ring cutout silhouette:

* :class:`MonsterBeetleFace` (implements :class:`WheelFace`): monolithic web
  fused into 1-piece basher :class:`~vibe_cading.rc.wheels.rim.WheelRim`.
* :class:`MonsterBeetleFaceplate` (implements :class:`WheelFaceplate`):
  standalone flat-backed swappable faceplate for 3-piece modular scale
  :class:`~vibe_cading.rc.wheels.core.WheelCore`, with toggleable
  ``center_hole`` (open wrench bore or support-free 45°-vaulted closed cap).
"""

from __future__ import annotations

import math
from typing import Any, Literal

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.print_settings import ProfileSpec, resolve_profile
from vibe_cading.rc.wheels.faces._common import (
    apply_center_feature,
    cut_faceplate_bolts,
    validate_faceplate_thickness,
    validate_open_bore_recessed_bolts,
)
from vibe_cading.rc.wheels.hub_interfaces import (
    HubInterface,
    cut_bolt_clearance_circle,
    cut_bolt_counterbore_circle,
    resolve_hub_interface,
)
from vibe_cading.rc.wheels.specs import (
    DEFAULT_FACEPLATE_THICKNESS,
    WheelSpec,
    resolve_wheel_spec,
    validate_spec_with_hub,
)

# Overcut for through-cutouts in the structural web / faceplate disc.
_WEB_CUTOUT_OVERCUT: float = 2.0
_FACEPLATE_CUTOUT_OVERCUT: float = 1.0
# Minimum solid clamping flange (mm) below counterbore seat above rear hub pocket.
_MIN_CLAMPING_FLANGE: float = 1.5

_API_RELATIONS = {
    "MonsterBeetleFace": {
        "related_classes": ["WheelRim", "MonsterBeetleFaceplate"],
        "mating_plane": "Z=0 Rim-Hub mating plane (monolithic face web fused into WheelRim)",
    },
    "MonsterBeetleFaceplate": {
        "mating_plane": "Z=0 flat back face seating on WheelCore at Z=+spec.web_thickness",
    },
}


class MonsterBeetleFace:
    """Authentic Monster Beetle 6-half-circle + 6-round-hole monolithic wheel face.

    Origin ``(0, 0, 0)`` lies on the rotation axis at the Rim–Hub mating
    plane. Calls :meth:`build_web_solid` to supply the structural face web
    fused monolithically into :class:`WheelRim` (recommended for bashers).

    Parameters
    ----------
    preset : str
        Named category preset from :data:`WHEEL_PRESETS` (default ``"2.2_mt"``).
    hub_interface : str | HubInterface
        Hub mounting standard (``"basher_6bolt"``, ``"basher_5bolt"``,
        ``"slw"``, or custom :class:`HubInterface`).
    hole_count : int | None
        Number of cutouts per ring (``None`` defaults to
        ``hub_interface.bolt_count``: 6 on 6-lug, 5 on 5-lug; pass ``0`` for a
        solid dish).
    outer_hole_diameter : float | None
        Diameter of the outer semicircular rim-wall cutouts in mm. ``None``
        scales proportionally (10.60 mm on ``2.2_mt``); pass ``0.0`` to omit.
    inner_hole_diameter : float | None
        Diameter of the inner staggered full round cutouts in mm. ``None``
        scales proportionally (6.40 mm on ``2.2_mt`` at ``R = 15.80 mm``); pass
        ``0.0`` to omit.
    collar_height : float
        Height of an optional raised central lug-bolt collar above the dish
        floor in mm (default ``0.0`` for flush M3/nut seating matching the
        genuine flat Tamiya Monster Beetle dish).
    recess_bolts : bool
        If ``True``, cut cylindrical head counterbores around the front lug
        bolts (requires thicker web); default ``False`` drills clean
        through-clearance bores so proud scale heads clamp on the flat face.
    spec : WheelSpec | None
        Optional explicit :class:`WheelSpec`.
    profile : ProfileSpec
        Tolerance profile name or instance.
    **spec_overrides
        Optional individual :class:`WheelSpec` field overrides.
    """

    def __init__(
        self,
        preset: Literal[
            "2.2_mt",
            "2.2_buggy_rear",
            "2.2_crawler",
            "1.9_crawler",
            "2.8_mt",
            "2.2_3.0_sct",
        ] = "2.2_mt",
        hub_interface: str | HubInterface = "basher_6bolt",
        hole_count: int | None = None,
        outer_hole_diameter: float | None = None,
        inner_hole_diameter: float | None = None,
        collar_height: float = 0.0,
        recess_bolts: bool = False,
        spec: WheelSpec | None = None,
        profile: ProfileSpec = None,
        **spec_overrides: Any,
    ) -> None:
        if hole_count is not None and hole_count < 0:
            raise ValueError("hole_count must be >= 0")
        if outer_hole_diameter is not None and outer_hole_diameter < 0:
            raise ValueError("outer_hole_diameter must be >= 0")
        if inner_hole_diameter is not None and inner_hole_diameter < 0:
            raise ValueError("inner_hole_diameter must be >= 0")
        if collar_height < 0.0:
            raise ValueError("collar_height must be >= 0.0")

        self._spec = resolve_wheel_spec(
            preset=preset, spec=spec, overrides=spec_overrides
        )
        self._hub = resolve_hub_interface(hub_interface)
        validate_spec_with_hub(self._spec, self._hub)

        if self._spec.web_thickness + collar_height >= self._spec.front_projection - 0.5:
            raise ValueError(
                f"web_thickness + collar_height "
                f"({self._spec.web_thickness + collar_height:.2f} mm) must leave "
                f"at least 0.5 mm dish clearance below front_projection "
                f"({self._spec.front_projection:.2f} mm)"
            )

        self._prof = resolve_profile(profile)
        self.hole_count = (
            self._hub.bolt_count if hole_count is None else int(hole_count)
        )
        self.outer_hole_diameter = outer_hole_diameter
        self.inner_hole_diameter = inner_hole_diameter
        self.collar_height = float(collar_height)
        self.recess_bolts = bool(recess_bolts)
        if self.recess_bolts:
            validate_open_bore_recessed_bolts(self._hub, self._prof)
            _, head_depth = self._hub.bolt_head_dims(self._prof)
            cbore_floor_z = self._spec.web_thickness + collar_height - head_depth
            pocket_ceil_z = self._hub.interlock_depth + self._prof.slip.axial
            if cbore_floor_z - pocket_ceil_z < _MIN_CLAMPING_FLANGE:
                raise ValueError(
                    f"Front lug counterbore floor ({cbore_floor_z:.2f} mm) leaves "
                    f"only {cbore_floor_z - pocket_ceil_z:.2f} mm solid flange above "
                    f"hub interlock pocket ({pocket_ceil_z:.2f} mm; requires >= "
                    f"{_MIN_CLAMPING_FLANGE:.2f} mm)"
                )

        self._solid = self.build_web_solid(outer_overlap=0.0, rear_gusset=None)
        assert self._solid.solid_count == 1, (
            f"MonsterBeetleFace: expected single contiguous solid, got "
            f"{self._solid.solid_count} pieces"
        )

    @property
    def spec(self) -> WheelSpec:
        """Resolved :class:`WheelSpec` governing face envelope."""
        return self._spec

    @property
    def hub_interface(self) -> HubInterface:
        """Resolved :class:`HubInterface` for the bolt pattern."""
        return self._hub

    def build_web_solid(
        self,
        outer_overlap: float = 0.6,
        rear_gusset: Solid | None = None,
    ) -> Solid:
        """Build the monolithic face web spanning ``Z ∈ [0, web_thickness + collar_height]``."""
        s = self._spec
        tol = self._prof

        r_in = s.outer_inner_radius()
        r_disc = r_in + outer_overlap
        t = s.web_thickness
        h_col = self.collar_height

        r_center_bore = self._hub.center_bore_diameter / 2.0 + tol.free.radial
        r_bolt = self._hub.bolt_circle_diameter / 2.0
        head_dia, _ = self._hub.bolt_head_dims(tol)
        r_cbore = head_dia / 2.0
        bolt_outer_r = r_bolt + r_cbore
        r_collar_top = max(
            r_center_bore + 2.2,
            bolt_outer_r + 0.20,
        )
        r_collar_outer = r_collar_top + 0.35

        if h_col > 0.0:
            pts = [
                (r_center_bore, 0.0),
                (r_disc, 0.0),
                (r_disc, t),
                (r_collar_outer, t),
                (r_collar_top, t + h_col),
                (r_center_bore, t + h_col),
            ]
        else:
            pts = [
                (r_center_bore, 0.0),
                (r_disc, 0.0),
                (r_disc, t),
                (r_center_bore, t),
            ]

        bd = require_build123d("MonsterBeetleFace")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        web_wire = bd.Wire.make_polygon([(r, 0.0, z) for r, z in pts], close=True)
        part = Solid.from_native(
            bd.revolve(bd.Face(web_wire), axis=bd.Axis.Z, revolution_arc=360.0)
        )

        if rear_gusset is not None:
            part = part.union(rear_gusset)

        # Dual Monster Beetle cutout rings cut BEFORE barrel shell union so
        # outer half-circles terminate flush against the unbroken inner barrel wall.
        if self.hole_count > 0:
            pitch_deg = 360.0 / self.hole_count
            half_pitch = pitch_deg / 2.0
            ang_offset = self._hub.bolt_angle_offset_deg
            cut_z0 = -(s.rear_gusset_size + _WEB_CUTOUT_OVERCUT)
            cut_h = (t + h_col) - cut_z0 + _WEB_CUTOUT_OVERCUT
            bolt_positions = self._hub.bolt_positions()

            outer_dia_ref = min(
                (r_in - bolt_outer_r - 2.0) * 1.45,
                r_in * 0.438,
                13.8,
            )
            if self.outer_hole_diameter is None or self.outer_hole_diameter > 0:
                default_outer_dia = round(outer_dia_ref, 2)
                outer_dia = (
                    default_outer_dia
                    if self.outer_hole_diameter is None
                    else float(self.outer_hole_diameter)
                )
                # Center outer semicircles right on the inner barrel wall R_in
                # so the cutout arcs meet the wall flush with zero setback.
                outer_center_r = r_in
                outer_centers = [
                    (
                        outer_center_r * math.cos(math.radians(ang_offset + i * pitch_deg)),
                        outer_center_r * math.sin(math.radians(ang_offset + i * pitch_deg)),
                    )
                    for i in range(self.hole_count)
                ]
                inner_edge = outer_center_r - outer_dia / 2.0
                min_outer_to_bolt = min(
                    math.hypot(ox - bx, oy - by)
                    for ox, oy in outer_centers
                    for bx, by in bolt_positions
                )
                if inner_edge <= bolt_outer_r + 0.8 or (
                    min_outer_to_bolt - outer_dia / 2.0 < r_cbore + 0.8
                ) or (
                    h_col > 0.0 and inner_edge <= r_collar_outer + 0.4
                ):
                    raise ValueError(
                        f"outer_hole_diameter ({outer_dia} mm) clips lug bolt circle"
                    )
                for ox, oy in outer_centers:
                    part = part.cut(
                        Solid.from_native(
                            bd.Pos(ox, oy, cut_z0)
                            * bd.Cylinder(radius=outer_dia / 2.0, height=cut_h, align=align_min)
                        )
                    )

            if self.inner_hole_diameter is None or self.inner_hole_diameter > 0:
                inner_r_pitch = round(r_in * 0.653, 3)
                if h_col > 0.0:
                    inner_r_pitch = max(inner_r_pitch, r_collar_outer + 2.4)
                r_pocket_lobe = getattr(self._hub, "lobe_radius", 0.0) + tol.slip.radial
                r_bolt_keepout = max(r_cbore, r_pocket_lobe)
                inner_centers = [
                    (
                        inner_r_pitch * math.cos(math.radians(ang_offset - half_pitch + i * pitch_deg)),
                        inner_r_pitch * math.sin(math.radians(ang_offset - half_pitch + i * pitch_deg)),
                    )
                    for i in range(self.hole_count)
                ]
                dist_to_bolt = min(
                    math.hypot(ix - bx, iy - by)
                    for ix, iy in inner_centers
                    for bx, by in bolt_positions
                )
                max_from_bolt = max(1.0, (dist_to_bolt - r_bolt_keepout - 1.5) * 2.0)
                default_pocket_r = (
                    getattr(
                        self._hub,
                        "pilot_diameter",
                        self._hub.center_bore_diameter + 2.0,
                    )
                    / 2.0
                )
                r_valley_keepout = max(
                    r_center_bore + 1.5,
                    getattr(self._hub, "valley_radius", default_pocket_r)
                    + tol.slip.radial,
                )
                if h_col > 0.0:
                    r_valley_keepout = max(r_valley_keepout, r_collar_outer)
                max_from_valley = max(1.0, (inner_r_pitch - r_valley_keepout - 1.2) * 2.0)
                max_from_wall = max(1.0, (r_in - inner_r_pitch - 2.2) * 2.0)
                default_inner_dia = round(
                    min(
                        r_in * 0.2645,
                        max_from_bolt,
                        max_from_valley,
                        max_from_wall,
                        8.5,
                    ),
                    2,
                )
                inner_dia = (
                    default_inner_dia
                    if self.inner_hole_diameter is None
                    else float(self.inner_hole_diameter)
                )
                if dist_to_bolt - inner_dia / 2.0 < r_bolt_keepout + 0.5:
                    raise ValueError(
                        f"inner_hole_diameter ({inner_dia} mm) with hole_count={self.hole_count} "
                        f"clips bolt counterbore / clutch lobe"
                    )
                if inner_r_pitch - inner_dia / 2.0 < r_valley_keepout + 0.5:
                    raise ValueError(
                        f"inner_hole_diameter ({inner_dia} mm) clips center bore / collar"
                    )
                if inner_r_pitch + inner_dia / 2.0 > r_in - 1.2:
                    raise ValueError(
                        f"inner_hole_diameter ({inner_dia} mm) clips inner barrel wall"
                    )
                for ix, iy in inner_centers:
                    part = part.cut(
                        Solid.from_native(
                            bd.Pos(ix, iy, cut_z0)
                            * bd.Cylinder(radius=inner_dia / 2.0, height=cut_h, align=align_min)
                        )
                    )

        # Functional front-entry lug-bolt bores (proud heads by default, or counterbored)
        entry_z = t + h_col
        if self.recess_bolts:
            return cut_bolt_counterbore_circle(
                part, self._hub, entry_z=entry_z, shaft_depth=entry_z, profile=tol
            )
        return cut_bolt_clearance_circle(
            part, self._hub, depth=entry_z, profile=tol
        )

    @property
    def solid(self) -> Solid:
        """Standalone solid of the face disc (``Z = 0`` bottom datum)."""
        return self._solid


class MonsterBeetleFaceplate:
    """Swappable Monster Beetle dual-ring cutout decorative RC wheel faceplate.

    Origin ``(0, 0, 0)`` lies on the rotation axis at the flat back mating
    plane (native FDM print bed). Automatically adapts to 6-lug (6+6 holes)
    or 5-lug (5+5 holes) symmetry from ``hub_interface`` and seats flat onto
    :class:`~vibe_cading.rc.wheels.core.WheelCore`.

    Parameters
    ----------
    preset : str
        Named category preset from :data:`WHEEL_PRESETS` (default ``"2.2_mt"``).
    hub_interface : str | HubInterface
        Hub mounting standard (``"basher_6bolt"``, ``"basher_5bolt"``,
        ``"slw"``, or custom :class:`HubInterface`).
    center_hole : bool
        Keep the center wrench bore open for direct M4 locknut access
        (default ``True``); pass ``False`` for a closed scale center hubcap
        clearing the M4 locknut and stub axle.
    faceplate_thickness : float
        Nominal flat faceplate thickness in mm (default ``3.2``).
    hole_count : int | None
        Number of cutouts per ring (``None`` defaults to
        ``hub_interface.bolt_count``: 6 on 6-lug, 5 on 5-lug; ``0`` builds a
        solid dish).
    outer_hole_diameter : float | None
        Diameter of the outer semicircular rim-wall cutouts in mm. ``None``
        scales proportionally (10.60 mm on ``2.2_mt``); pass ``0.0`` to omit.
    inner_hole_diameter : float | None
        Diameter of the inner staggered full round cutouts in mm. ``None``
        scales proportionally (6.40 mm on ``2.2_mt`` ``fdm_standard``); pass
        ``0.0`` to omit.
    recess_bolts : bool
        If ``True``, counterbore front lug bolts (requires thicker
        ``faceplate_thickness``); default ``False`` uses proud scale heads.
    spec : WheelSpec | None
        Optional explicit :class:`WheelSpec`.
    profile : ProfileSpec
        Tolerance profile name or instance.
    **spec_overrides
        Optional individual :class:`WheelSpec` field overrides.
    """

    def __init__(
        self,
        preset: Literal[
            "2.2_mt",
            "2.2_buggy_rear",
            "2.2_crawler",
            "1.9_crawler",
            "2.8_mt",
            "2.2_3.0_sct",
        ] = "2.2_mt",
        hub_interface: str | HubInterface = "basher_6bolt",
        center_hole: bool = True,
        faceplate_thickness: float = DEFAULT_FACEPLATE_THICKNESS,
        hole_count: int | None = None,
        outer_hole_diameter: float | None = None,
        inner_hole_diameter: float | None = None,
        recess_bolts: bool = False,
        spec: WheelSpec | None = None,
        profile: ProfileSpec = None,
        **spec_overrides: Any,
    ) -> None:
        if hole_count is not None and hole_count < 0:
            raise ValueError("hole_count must be >= 0")
        if outer_hole_diameter is not None and outer_hole_diameter < 0:
            raise ValueError("outer_hole_diameter must be >= 0")
        if inner_hole_diameter is not None and inner_hole_diameter < 0:
            raise ValueError("inner_hole_diameter must be >= 0")

        self._spec = resolve_wheel_spec(
            preset=preset, spec=spec, overrides=spec_overrides
        )
        self._hub = resolve_hub_interface(hub_interface)
        validate_spec_with_hub(self._spec, self._hub)
        self._prof = resolve_profile(profile)
        self._faceplate_thickness = float(faceplate_thickness)
        self._center_hole = bool(center_hole)
        self.recess_bolts = bool(recess_bolts)

        validate_faceplate_thickness(
            spec=self._spec,
            hub_interface=self._hub,
            faceplate_thickness=self._faceplate_thickness,
            recess_bolts=self.recess_bolts,
            tol=self._prof,
        )

        self.hole_count = (
            self._hub.bolt_count if hole_count is None else int(hole_count)
        )
        self.outer_hole_diameter = outer_hole_diameter
        self.inner_hole_diameter = inner_hole_diameter

        self._solid = self._build()
        assert self._solid.solid_count == 1, (
            f"MonsterBeetleFaceplate: expected single contiguous solid, got "
            f"{self._solid.solid_count} pieces"
        )

    @property
    def spec(self) -> WheelSpec:
        """Resolved :class:`WheelSpec` governing faceplate envelope."""
        return self._spec

    @property
    def hub_interface(self) -> HubInterface:
        """Resolved :class:`HubInterface` for the bolt pattern."""
        return self._hub

    @property
    def faceplate_thickness(self) -> float:
        """Nominal flat faceplate thickness in mm."""
        return self._faceplate_thickness

    @property
    def center_hole(self) -> bool:
        """Whether the center wrench-access bore is open (``True``) or closed (``False``)."""
        return self._center_hole

    def _build(self) -> Solid:
        s = self._spec
        tol = self._prof
        t = self._faceplate_thickness

        r_in = s.outer_inner_radius()
        r_face_outer = r_in - tol.free.radial
        r_center_bore = self._hub.center_bore_diameter / 2.0 + tol.free.radial
        r_bolt = self._hub.bolt_circle_diameter / 2.0
        head_dia, _ = self._hub.bolt_head_dims(tol)
        r_cbore = head_dia / 2.0
        bolt_outer_r = r_bolt + r_cbore

        # Base solid faceplate disc spanning Z ∈ [0, faceplate_thickness]
        bd = require_build123d("MonsterBeetleFaceplate")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        part = Solid.from_native(
            bd.Cylinder(radius=r_face_outer, height=t, align=align_min)
        )

        # Dual Monster Beetle cutout rings
        if self.hole_count > 0:
            pitch_deg = 360.0 / self.hole_count
            half_pitch = pitch_deg / 2.0
            ang_offset = self._hub.bolt_angle_offset_deg
            cut_z0 = -_FACEPLATE_CUTOUT_OVERCUT
            cut_h = t + 2.0 * _FACEPLATE_CUTOUT_OVERCUT
            bolt_positions = self._hub.bolt_positions()

            outer_dia_ref = min(
                (r_in - bolt_outer_r - 2.0) * 1.45,
                r_in * 0.438,
                13.8,
            )
            if self.outer_hole_diameter is None or self.outer_hole_diameter > 0:
                default_outer_dia = round(outer_dia_ref, 2)
                outer_dia = (
                    default_outer_dia
                    if self.outer_hole_diameter is None
                    else float(self.outer_hole_diameter)
                )
                outer_center_r = r_in
                outer_centers = [
                    (
                        outer_center_r * math.cos(math.radians(ang_offset + i * pitch_deg)),
                        outer_center_r * math.sin(math.radians(ang_offset + i * pitch_deg)),
                    )
                    for i in range(self.hole_count)
                ]
                inner_edge = outer_center_r - outer_dia / 2.0
                min_outer_to_bolt = min(
                    math.hypot(ox - bx, oy - by)
                    for ox, oy in outer_centers
                    for bx, by in bolt_positions
                )
                if inner_edge <= bolt_outer_r + 0.8 or (
                    min_outer_to_bolt - outer_dia / 2.0 < r_cbore + 0.8
                ):
                    raise ValueError(
                        f"outer_hole_diameter ({outer_dia} mm) clips lug bolt circle"
                    )
                for ox, oy in outer_centers:
                    part = part.cut(
                        Solid.from_native(
                            bd.Pos(ox, oy, cut_z0)
                            * bd.Cylinder(radius=outer_dia / 2.0, height=cut_h, align=align_min)
                        )
                    )
                # Round the sharp perimeter tips where outer half-circles meet r_face_outer
                # (eliminates thin razor corners for FDM printability / DfAM C3).
                # Skip when the cutout barely touches r_face_outer (smooth vertical seam
                # edge would otherwise be selected) and clamp against inter-cutout chord gap.
                if outer_dia > 2.0 * tol.free.radial + 0.2:
                    chord_gap = (
                        2.0 * r_face_outer * math.sin(math.pi / self.hole_count) - outer_dia
                        if self.hole_count > 1
                        else outer_dia
                    )
                    r_tip_fillet = min(1.2, outer_dia * 0.15, 0.4 * chord_gap)
                    if r_tip_fillet >= 0.1:
                        b_solid = bd.Solid(part.to_ocp())
                        tip_edges = [
                            e
                            for e in b_solid.edges().filter_by(bd.Axis.Z)
                            if abs(math.hypot(e.center().X, e.center().Y) - r_face_outer) < 0.15
                        ]
                        if len(tip_edges) >= 2:
                            part = Solid.from_native(b_solid.fillet(r_tip_fillet, tip_edges))

            if self.inner_hole_diameter is None or self.inner_hole_diameter > 0:
                inner_r_pitch = round(r_in * 0.653, 3)
                r_pocket_lobe = getattr(self._hub, "lobe_radius", 0.0) + tol.slip.radial
                r_bolt_keepout = max(r_cbore, r_pocket_lobe)
                inner_centers = [
                    (
                        inner_r_pitch * math.cos(math.radians(ang_offset - half_pitch + i * pitch_deg)),
                        inner_r_pitch * math.sin(math.radians(ang_offset - half_pitch + i * pitch_deg)),
                    )
                    for i in range(self.hole_count)
                ]
                dist_to_bolt = min(
                    math.hypot(ix - bx, iy - by)
                    for ix, iy in inner_centers
                    for bx, by in bolt_positions
                )
                max_from_bolt = max(1.0, (dist_to_bolt - r_bolt_keepout - 1.5) * 2.0)
                default_pocket_r = (
                    getattr(
                        self._hub,
                        "pilot_diameter",
                        self._hub.center_bore_diameter + 2.0,
                    )
                    / 2.0
                )
                r_valley_keepout = max(
                    r_center_bore + 1.5,
                    getattr(self._hub, "valley_radius", default_pocket_r)
                    + tol.slip.radial,
                )
                max_from_valley = max(1.0, (inner_r_pitch - r_valley_keepout - 1.2) * 2.0)
                max_from_wall = max(1.0, (r_in - inner_r_pitch - 2.2) * 2.0)

                default_inner_dia = round(
                    min(
                        r_in * 0.2645,
                        max_from_bolt,
                        max_from_valley,
                        max_from_wall,
                        8.5,
                    ),
                    2,
                )
                inner_dia = (
                    default_inner_dia
                    if self.inner_hole_diameter is None
                    else float(self.inner_hole_diameter)
                )
                if dist_to_bolt - inner_dia / 2.0 < r_bolt_keepout + 1.0 - 1e-9:
                    raise ValueError(
                        f"inner_hole_diameter ({inner_dia} mm) with hole_count={self.hole_count} "
                        f"clips bolt counterbore / clutch lobe"
                    )
                if inner_r_pitch - inner_dia / 2.0 < r_valley_keepout + 0.5:
                    raise ValueError(
                        f"inner_hole_diameter ({inner_dia} mm) clips center bore / hub ring"
                    )
                if inner_r_pitch + inner_dia / 2.0 > r_in - 1.2:
                    raise ValueError(
                        f"inner_hole_diameter ({inner_dia} mm) clips outer faceplate edge"
                    )
                for ix, iy in inner_centers:
                    part = part.cut(
                        Solid.from_native(
                            bd.Pos(ix, iy, cut_z0)
                            * bd.Cylinder(radius=inner_dia / 2.0, height=cut_h, align=align_min)
                        )
                    )

        # Open center wrench bore (center_hole=True) or closed 45-deg vaulted dome
        part = apply_center_feature(
            part=part,
            spec=s,
            hub_interface=self._hub,
            faceplate_thickness=t,
            center_hole=self._center_hole,
            recess_bolts=self.recess_bolts,
            tol=tol,
        )

        # Front-entry N-bolt clearance or counterbored holes
        return cut_faceplate_bolts(
            part=part,
            hub_interface=self._hub,
            faceplate_thickness=t,
            recess_bolts=self.recess_bolts,
            tol=tol,
        )

    @property
    def solid(self) -> Solid:
        """Standalone single-solid faceplate geometry (``Z = 0`` flat print bed)."""
        return self._solid
